import json
from collections import Counter
from pathlib import Path

import duckdb
import pandas as pd


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    ROOT / "data/bronze/world_bank_countries.json"
)

ELECTRICITY_FILE = (
    ROOT / "data/silver/electricity_clean.parquet"
)

SILVER_FILE = (
    ROOT / "data/silver/countries_clean.parquet"
)

QUARANTINE_FILE = (
    ROOT / "data/quarantine/countries_rejected.parquet"
)

REPORT_FILE = (
    ROOT / "reports/countries_quality_report.json"
)


# 2. Standardised column names
COLUMN_MAPPING = {
    "id": "iso3_code",
    "iso2Code": "iso2_code",
    "name": "country_name",
    "region.value": "wb_region",
    "incomeLevel.value": "income_group",
    "capitalCity": "capital_city",
    "latitude": "capital_latitude",
    "longitude": "capital_longitude",
    "lendingType.value": "lending_type",
}


# 3. Load and normalise the original JSON
def load_source():

    with INPUT_FILE.open(encoding="utf-8") as file:
        payload = json.load(file)

    records = payload[1]

    if not records:
        raise ValueError("Empty country metadata dataset")

    if len(records) != int(payload[0]["total"]):
        raise ValueError("Country record count mismatch")

    raw = pd.json_normalize(records)

    missing_fields = (
        set(COLUMN_MAPPING) - set(raw.columns)
    )

    if missing_fields:
        raise ValueError(
            f"DQ-01: Missing fields: "
            f"{sorted(missing_fields)}"
        )

    raw = raw[list(COLUMN_MAPPING)].rename(
        columns=COLUMN_MAPPING
    )

    for column in raw.columns:
        raw[column] = raw[column].astype("string")

    raw.insert(
        0,
        "source_row_id",
        range(1, len(raw) + 1)
    )

    # Preserve the original JSON for rejected records
    raw["original_record_json"] = [
        json.dumps(record, ensure_ascii=False)
        for record in records
    ]

    return raw


# 4. Determine required country codes
def create_scope(con):

    con.execute("""
        CREATE TEMP TABLE required_countries AS

        SELECT DISTINCT iso3_code

        FROM read_parquet(?)

    """, [str(ELECTRICITY_FILE)]).fetchall()


# 5. Standardise country metadata
def standardise_data(con):

    con.execute("""
        CREATE TEMP TABLE typed_countries AS

        SELECT
            source_row_id,

            NULLIF(UPPER(TRIM(iso3_code)), '')
                AS iso3_code,

            NULLIF(UPPER(TRIM(iso2_code)), '')
                AS iso2_code,

            NULLIF(TRIM(country_name), '')
                AS country_name,

            NULLIF(TRIM(wb_region), '')
                AS wb_region,

            NULLIF(TRIM(income_group), '')
                AS income_group,

            NULLIF(TRIM(capital_city), '')
                AS capital_city,

            CASE
                WHEN ISFINITE(
                    TRY_CAST(capital_latitude AS DOUBLE)
                )
                AND TRY_CAST(
                    capital_latitude AS DOUBLE
                ) BETWEEN -90 AND 90

                THEN TRY_CAST(
                    capital_latitude AS DOUBLE
                )

                ELSE NULL

            END AS capital_latitude,

            CASE
                WHEN ISFINITE(
                    TRY_CAST(capital_longitude AS DOUBLE)
                )
                AND TRY_CAST(
                    capital_longitude AS DOUBLE
                ) BETWEEN -180 AND 180

                THEN TRY_CAST(
                    capital_longitude AS DOUBLE
                )

                ELSE NULL

            END AS capital_longitude,

            NULLIF(TRIM(lending_type), '')
                AS lending_type

        FROM raw_countries

    """).fetchall()


# 6. Apply validation and scope rules
def classify_records(con):

    con.execute("""
        CREATE TEMP TABLE classified_countries AS

        WITH key_checks AS (

            SELECT *,

                COUNT(*) OVER (
                    PARTITION BY iso3_code
                ) AS key_count

            FROM typed_countries

        ),

        scoped AS (

            SELECT
                c.*,

                s.iso3_code IS NOT NULL AS in_scope

            FROM key_checks c

            LEFT JOIN required_countries s
                ON c.iso3_code = s.iso3_code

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
                        WHEN in_scope
                          AND country_name IS NULL
                        THEN 'DQ-02: Missing country name'
                    END,

                    CASE
                        WHEN in_scope
                          AND key_count > 1
                        THEN 'DQ-04: Duplicate country code'
                    END,

                    CASE
                        WHEN in_scope
                          AND wb_region = 'Aggregates'
                        THEN 'DQ-08: Unexpected aggregate'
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


# 7. Write Parquet outputs
def write_outputs(con):

    SILVER_FILE.parent.mkdir(
        parents=True, exist_ok=True
    )

    QUARANTINE_FILE.parent.mkdir(
        parents=True, exist_ok=True
    )

    # Validated country metadata
    con.sql("""
        SELECT * EXCLUDE (
            key_count,
            in_scope,
            rejection_reason,
            status
        )

        FROM classified_countries

        WHERE status = 'accepted'

        ORDER BY iso3_code

    """).write_parquet(
        str(SILVER_FILE),
        compression="zstd"
    )

    # Preserve original rejected source records
    con.sql("""
        SELECT
            r.*,
            'world_bank_countries' AS source_dataset,
            c.rejection_reason,
            CURRENT_TIMESTAMP AS processed_at

        FROM raw_countries r

        JOIN classified_countries c
            USING (source_row_id)

        WHERE c.status = 'quarantined'

    """).write_parquet(
        str(QUARANTINE_FILE),
        compression="zstd"
    )


# 8. Generate the data quality report
def build_quality_report(con, input_count):

    status_counts = dict(
        con.execute("""
            SELECT status, COUNT(*)

            FROM classified_countries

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

        FROM classified_countries

        WHERE status = 'quarantined'

    """).fetchall()

    for (reason,) in reasons:
        failures.update(reason.split(" | "))

    expected_countries = con.execute("""
        SELECT COUNT(*)

        FROM required_countries

    """).fetchall()[0][0]

    matched_countries = con.execute("""
        SELECT COUNT(DISTINCT iso3_code)

        FROM classified_countries

        WHERE status = 'accepted'

    """).fetchall()[0][0]

    unmatched_countries = con.execute("""
        SELECT s.iso3_code

        FROM required_countries s

        WHERE NOT EXISTS (

            SELECT 1

            FROM classified_countries c

            WHERE c.iso3_code = s.iso3_code
              AND c.status = 'accepted'

        )

        ORDER BY s.iso3_code

    """).fetchall()

    excluded_aggregates = con.execute("""
        SELECT COUNT(*)

        FROM classified_countries

        WHERE status = 'excluded'
          AND wb_region = 'Aggregates'

    """).fetchall()[0][0]

    optional_columns = [
        "iso2_code",
        "wb_region",
        "income_group",
        "capital_city",
        "capital_latitude",
        "capital_longitude",
        "lending_type",
    ]

    missing_optional = {}

    for column in optional_columns:

        missing_optional[column] = con.execute(
            f"""
            SELECT COUNT(*)

            FROM classified_countries

            WHERE status = 'accepted'
              AND {column} IS NULL
            """
        ).fetchall()[0][0]

    invalid_coordinates = {}

    for column in [
        "capital_latitude",
        "capital_longitude"
    ]:

        invalid_coordinates[column] = con.execute(
            f"""
            SELECT COUNT(*)

            FROM raw_countries r

            JOIN classified_countries c
                USING (source_row_id)

            WHERE c.status = 'accepted'
              AND NULLIF(TRIM(r.{column}), '') IS NOT NULL
              AND c.{column} IS NULL
            """
        ).fetchall()[0][0]

    return {
        "dataset": "world_bank_countries",
        "layer": "Silver",
        "input_records": input_count,
        "accepted_records": accepted,
        "excluded_records": excluded,
        "quarantined_records": quarantined,
        "acceptance_rate_pct": round(
            accepted / input_count * 100, 2
        ),
        "exclusion_reason": "Outside country scope",
        "excluded_aggregates": excluded_aggregates,
        "validation_failures": dict(failures),
        "expected_countries": expected_countries,
        "matched_countries": matched_countries,
        "unmatched_countries": (
            expected_countries - matched_countries
        ),
        "metadata_coverage_pct": (
            round(
                matched_countries
                / expected_countries * 100, 2
            )
            if expected_countries else None
        ),
        "unmatched_country_codes": [
            code for (code,) in unmatched_countries
        ],
        "missing_optional_values": missing_optional,
        "invalid_coordinates": invalid_coordinates,
        "reconciliation_status": "PASSED",
    }


# 9. Main transformation workflow
def main():

    print("=" * 65)
    print("EUROGRID - SILVER COUNTRY METADATA PIPELINE")
    print("=" * 65)

    if not ELECTRICITY_FILE.is_file():
        raise FileNotFoundError(
            "Run clean_electricity.py first"
        )

    raw = load_source()

    print(f"\nInput records: {len(raw):,}")

    con = duckdb.connect(":memory:")

    try:

        con.register("raw_countries", raw)

        print("Determining required country scope...")
        create_scope(con)

        scope_count = con.execute("""
            SELECT COUNT(*)
            FROM required_countries

        """).fetchall()[0][0]

        if scope_count == 0:
            raise ValueError("Electricity scope is empty")

        print(f"Required countries: {scope_count:,}")

        print("Standardising country metadata...")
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
            "\nSILVER COUNTRY METADATA PIPELINE "
            "COMPLETED SUCCESSFULLY"
        )

    finally:
        con.close()


if __name__ == "__main__":
    main()
