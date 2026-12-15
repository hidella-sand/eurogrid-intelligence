import json
from collections import Counter
from pathlib import Path

import duckdb
import pandas as pd


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    ROOT / "data/bronze/world_bank_population.json"
)

ELECTRICITY_FILE = (
    ROOT / "data/silver/electricity_clean.parquet"
)

SILVER_FILE = (
    ROOT / "data/silver/population_clean.parquet"
)

QUARANTINE_FILE = (
    ROOT / "data/quarantine/population_rejected.parquet"
)

REPORT_FILE = (
    ROOT / "reports/population_quality_report.json"
)

START_YEAR = 1985
END_YEAR = 2025


# 2. Load and normalise the original JSON
def load_source():

    with INPUT_FILE.open(encoding="utf-8") as file:
        payload = json.load(file)

    records = payload[1]

    if not records:
        raise ValueError("Empty population dataset")

    if len(records) != int(payload[0]["total"]):
        raise ValueError("Population record count mismatch")

    raw = pd.json_normalize(records)

    required_fields = {
        "countryiso3code",
        "country.value",
        "date",
        "value",
        "indicator.id",
    }

    missing_fields = required_fields - set(raw.columns)

    if missing_fields:
        raise ValueError(
            f"DQ-01: Missing fields: {missing_fields}"
        )

    raw = raw.rename(columns={
        "countryiso3code": "iso3_code",
        "country.value": "country_name",
        "date": "year",
        "value": "population",
        "indicator.id": "indicator_id",
    })

    raw = raw[
        [
            "iso3_code",
            "country_name",
            "year",
            "population",
            "indicator_id",
        ]
    ].copy()

    # Preserve text values before SQL type conversion
    for column in raw.columns:
        raw[column] = raw[column].astype("string")

    raw.insert(
        0,
        "source_row_id",
        range(1, len(raw) + 1)
    )

    # Preserve the original JSON record for quarantine
    raw["original_record_json"] = [
        json.dumps(record, ensure_ascii=False)
        for record in records
    ]

    return raw


# 3. Determine required country-year combinations
def create_scope(con):

    con.execute("""
        CREATE TEMP TABLE required_scope AS

        SELECT DISTINCT
            iso3_code,
            year

        FROM read_parquet(?)

    """, [str(ELECTRICITY_FILE)]).fetchall()


# 4. Standardise population attributes
def standardise_data(con):

    con.execute("""
        CREATE TEMP TABLE typed_population AS

        SELECT
            source_row_id,

            NULLIF(UPPER(TRIM(iso3_code)), '')
                AS iso3_code,

            NULLIF(TRIM(country_name), '')
                AS country_name,

            CASE
                WHEN REGEXP_FULL_MATCH(
                    TRIM(year), '[0-9]{4}'
                )
                THEN TRY_CAST(year AS INTEGER)
                ELSE NULL
            END AS year,

            TRY_CAST(population AS DOUBLE)
                AS population_value,

            indicator_id

        FROM raw_population

    """).fetchall()


# 5. Apply validation and scope rules
def classify_records(con):

    con.execute(f"""
        CREATE TEMP TABLE classified_population AS

        WITH key_checks AS (

            SELECT *,

                COUNT(*) OVER (
                    PARTITION BY iso3_code, year
                ) AS key_count

            FROM typed_population

        ),

        scoped AS (

            SELECT
                p.*,

                s.iso3_code IS NOT NULL AS in_scope

            FROM key_checks p

            LEFT JOIN required_scope s
                ON p.iso3_code = s.iso3_code
               AND p.year = s.year

        ),

        validation AS (

            SELECT *,

                CONCAT_WS(
                    ' | ',

                    CASE
                        WHEN iso3_code IS NULL
                        THEN 'DQ-02: Missing country code'
                    END,

                    CASE
                        WHEN year IS NULL
                          OR year NOT BETWEEN
                             {START_YEAR} AND {END_YEAR}
                        THEN 'DQ-03: Invalid reporting year'
                    END,

                    CASE
                        WHEN in_scope AND key_count > 1
                        THEN 'DQ-04: Duplicate business key'
                    END,

                    CASE
                        WHEN in_scope AND (
                            population_value IS NULL
                            OR NOT ISFINITE(population_value)
                            OR population_value <= 0
                            OR population_value
                                <> FLOOR(population_value)
                            OR TRY_CAST(
                                population_value AS BIGINT
                            ) IS NULL
                        )
                        THEN 'DQ-07: Invalid population'
                    END,

                    CASE
                        WHEN indicator_id IS DISTINCT FROM
                             'SP.POP.TOTL'
                        THEN 'DQ-05: Unexpected indicator'
                    END

                ) AS rejection_reason

            FROM scoped

        )

        SELECT *,

            CASE
                WHEN rejection_reason <> ''
                    THEN 'quarantined'

                WHEN NOT in_scope
                    THEN 'excluded'

                ELSE 'accepted'

            END AS status

        FROM validation

    """).fetchall()


# 6. Write Silver and quarantine outputs
def write_outputs(con):

    SILVER_FILE.parent.mkdir(
        parents=True, exist_ok=True
    )

    QUARANTINE_FILE.parent.mkdir(
        parents=True, exist_ok=True
    )

    con.sql("""
        SELECT
            source_row_id,
            iso3_code,
            country_name,
            year,
            CAST(population_value AS BIGINT)
                AS population

        FROM classified_population

        WHERE status = 'accepted'

        ORDER BY iso3_code, year

    """).write_parquet(
        str(SILVER_FILE),
        compression="zstd"
    )

    con.sql("""
        SELECT
            r.*,
            'world_bank_population' AS source_dataset,
            c.rejection_reason,
            CURRENT_TIMESTAMP AS processed_at

        FROM raw_population r

        JOIN classified_population c
            USING (source_row_id)

        WHERE c.status = 'quarantined'

    """).write_parquet(
        str(QUARANTINE_FILE),
        compression="zstd"
    )


# 7. Build the quality report
def build_quality_report(con, input_count):

    status_counts = dict(
        con.execute("""
            SELECT status, COUNT(*)

            FROM classified_population

            GROUP BY status

        """).fetchall()
    )

    accepted = status_counts.get("accepted", 0)
    excluded = status_counts.get("excluded", 0)
    quarantined = status_counts.get("quarantined", 0)

    if input_count != accepted + excluded + quarantined:
        raise RuntimeError(
            "DQ-10: Record reconciliation failed"
        )

    failures = Counter()

    reasons = con.execute("""
        SELECT rejection_reason

        FROM classified_population

        WHERE status = 'quarantined'

    """).fetchall()

    for (reason,) in reasons:
        failures.update(reason.split(" | "))

    expected_pairs = con.execute("""
        SELECT COUNT(*)
        FROM required_scope
    """).fetchall()[0][0]

    matched_pairs = con.execute("""
        SELECT COUNT(*)

        FROM required_scope s

        WHERE EXISTS (

            SELECT 1

            FROM classified_population p

            WHERE p.status = 'accepted'
              AND p.iso3_code = s.iso3_code
              AND p.year = s.year

        )

    """).fetchall()[0][0]

    countries = con.execute("""
        SELECT COUNT(DISTINCT iso3_code)

        FROM classified_population

        WHERE status = 'accepted'

    """).fetchall()[0][0]

    missing_pairs = con.execute("""
        SELECT s.iso3_code, s.year

        FROM required_scope s

        WHERE NOT EXISTS (

            SELECT 1

            FROM classified_population p

            WHERE p.status = 'accepted'
              AND p.iso3_code = s.iso3_code
              AND p.year = s.year

        )

        ORDER BY s.iso3_code, s.year

    """).fetchall()

    return {
        "dataset": "world_bank_population",
        "layer": "Silver",
        "input_records": input_count,
        "accepted_records": accepted,
        "excluded_records": excluded,
        "quarantined_records": quarantined,
        "acceptance_rate_pct": round(
            accepted / input_count * 100, 2
        ),
        "exclusion_reason": "Outside country-year scope",
        "validation_failures": dict(failures),
        "countries_and_economies": countries,
        "expected_country_year_pairs": expected_pairs,
        "matched_country_year_pairs": matched_pairs,
        "unmatched_country_year_pairs": (
            expected_pairs - matched_pairs
        ),
        "population_coverage_pct": (
            round(matched_pairs / expected_pairs * 100, 2)
            if expected_pairs else None
        ),
        "missing_country_year_pairs": [
            {"iso3_code": code, "year": year}
            for code, year in missing_pairs
        ],
        "reconciliation_status": "PASSED",
    }


# 8. Main transformation workflow
def main():

    print("=" * 65)
    print("EUROGRID - SILVER POPULATION PIPELINE")
    print("=" * 65)

    if not ELECTRICITY_FILE.is_file():
        raise FileNotFoundError(
            "Run clean_electricity.py first"
        )

    raw = load_source()

    print(f"\nInput records: {len(raw):,}")

    con = duckdb.connect(":memory:")

    try:

        con.register("raw_population", raw)

        print("Determining country-year scope...")
        create_scope(con)

        scope_count = con.execute("""
            SELECT COUNT(*) FROM required_scope
        """).fetchall()[0][0]

        if scope_count == 0:
            raise ValueError("Electricity scope is empty")

        print(f"Required country-year pairs: {scope_count:,}")

        print("Standardising population data...")
        standardise_data(con)

        print("Applying data quality rules...")
        classify_records(con)

        report = build_quality_report(con, len(raw))

        print("Writing Silver and quarantine files...")
        write_outputs(con)

        silver_count = con.execute(
            "SELECT COUNT(*) FROM read_parquet(?)",
            [str(SILVER_FILE)]
        ).fetchall()[0][0]

        quarantine_count = con.execute(
            "SELECT COUNT(*) FROM read_parquet(?)",
            [str(QUARANTINE_FILE)]
        ).fetchall()[0][0]

        if silver_count != report["accepted_records"]:
            raise RuntimeError("Silver output count mismatch")

        if quarantine_count != report["quarantined_records"]:
            raise RuntimeError("Quarantine count mismatch")

        report["output_verification"] = "PASSED"

        REPORT_FILE.parent.mkdir(
            parents=True, exist_ok=True
        )

        REPORT_FILE.write_text(
            json.dumps(report, indent=4),
            encoding="utf-8"
        )

        print("\n===== DATA QUALITY REPORT =====")
        print(json.dumps(report, indent=4))

        print(f"\nSilver output: {SILVER_FILE.name}")
        print(f"Quarantine output: {QUARANTINE_FILE.name}")
        print(f"Quality report: {REPORT_FILE.name}")

        print(
            "\nSILVER POPULATION PIPELINE "
            "COMPLETED SUCCESSFULLY"
        )

    finally:
        con.close()


if __name__ == "__main__":
    main()
