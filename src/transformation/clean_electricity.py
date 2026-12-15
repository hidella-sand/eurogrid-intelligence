import json
from collections import Counter
from pathlib import Path

import duckdb
import pandas as pd


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    ROOT / "data/bronze/ember_electricity_yearly.csv"
)

SILVER_FILE = (
    ROOT / "data/silver/electricity_clean.parquet"
)

QUARANTINE_FILE = (
    ROOT / "data/quarantine/electricity_rejected.parquet"
)

REPORT_FILE = (
    ROOT / "reports/electricity_quality_report.json"
)

START_YEAR = 1985
END_YEAR = 2025


# 2. Standardised column names
COLUMN_MAPPING = {
    "Area": "country_name",
    "ISO 3 code": "iso3_code",
    "Year": "year",
    "Area type": "area_type",
    "Electricity source": "energy_source",
    "Is aggregated source": "is_aggregated_source",
    "Generation (TWh)": "generation_twh",
    "Generation YoY change (TWh)": "generation_yoy_twh",
    "Generation YoY change (%)": "generation_yoy_pct",
    "Share of generation (%)": "source_share_pct",
    "Share of generation YoY change (% points)": "share_yoy_pp",
    "Emissions (MtCO2e)": "emissions_mtco2e",
    "Emissions YoY change (MtCO2e)": "emissions_yoy_mtco2e",
    "Emissions YoY change (%)": "emissions_yoy_pct",
    "Share of emissions (%)": "emissions_share_pct",
    "Emissions intensity (gCO2e/kWh)": "emissions_intensity",
    "Continent": "continent",
    "Ember region": "ember_region",
    "EU member": "eu_member",
    "OECD member": "oecd_member",
    "G20 member": "g20_member",
    "G7 member": "g7_member",
    "ASEAN member": "asean_member",
}


OPTIONAL_NUMERIC_COLUMNS = [
    "generation_yoy_twh",
    "generation_yoy_pct",
    "source_share_pct",
    "share_yoy_pp",
    "emissions_mtco2e",
    "emissions_yoy_mtco2e",
    "emissions_yoy_pct",
    "emissions_share_pct",
    "emissions_intensity",
]


# 3. Load original data
def load_source():

    raw = pd.read_csv(
        INPUT_FILE,
        dtype=str,
        keep_default_na=False
    )

    missing_columns = (
        set(COLUMN_MAPPING) - set(raw.columns)
    )

    if missing_columns:
        raise ValueError(
            f"DQ-01: Missing columns: "
            f"{sorted(missing_columns)}"
        )

    # Record ordinal for source-level traceability
    raw.insert(
        0,
        "source_row_id",
        range(1, len(raw) + 1)
    )

    return raw


# 4. Standardise data types using DuckDB
def standardise_data(con):

    optional_sql = ",\n".join(
        f"""
        CASE
            WHEN ISFINITE(TRY_CAST({col} AS DOUBLE))
            THEN TRY_CAST({col} AS DOUBLE)
            ELSE NULL
        END AS {col}
        """
        for col in OPTIONAL_NUMERIC_COLUMNS
    )

    con.execute(f"""
        CREATE TEMP TABLE typed_electricity AS

        SELECT
            source_row_id,

            NULLIF(TRIM(country_name), '')
                AS country_name,

            NULLIF(UPPER(TRIM(iso3_code)), '')
                AS iso3_code,

            CASE
                WHEN REGEXP_FULL_MATCH(
                    TRIM(year), '[0-9]{{4}}'
                )
                THEN TRY_CAST(year AS INTEGER)
                ELSE NULL
            END AS year,

            NULLIF(TRIM(area_type), '')
                AS area_type,

            NULLIF(TRIM(energy_source), '')
                AS energy_source,

            TRY_CAST(is_aggregated_source AS BOOLEAN)
                AS is_aggregated_source,

            TRY_CAST(generation_twh AS DOUBLE)
                AS generation_twh,

            {optional_sql},

            NULLIF(TRIM(continent), '')
                AS continent,

            NULLIF(TRIM(ember_region), '')
                AS ember_region,

            TRY_CAST(eu_member AS BOOLEAN)
                AS eu_member,

            TRY_CAST(oecd_member AS BOOLEAN)
                AS oecd_member,

            TRY_CAST(g20_member AS BOOLEAN)
                AS g20_member,

            TRY_CAST(g7_member AS BOOLEAN)
                AS g7_member,

            TRY_CAST(asean_member AS BOOLEAN)
                AS asean_member

        FROM source_rows
    """)


# 5. Apply data quality rules
def classify_records(con):

    con.execute(f"""
        CREATE TEMP TABLE classified_electricity AS

        WITH key_checks AS (

            SELECT *,
                COUNT(*) OVER (
                    PARTITION BY
                        area_type,
                        iso3_code,
                        year,
                        energy_source
                ) AS key_count

            FROM typed_electricity

        ),

        validation AS (

            SELECT *,

                CONCAT_WS(
                    ' | ',

                    CASE
                        WHEN iso3_code IS NULL
                          OR energy_source IS NULL
                          OR country_name IS NULL
                        THEN 'DQ-02: Missing required key or name'
                    END,

                    CASE
                        WHEN year IS NULL
                          OR year NOT BETWEEN
                             {START_YEAR} AND {END_YEAR}
                        THEN 'DQ-03: Invalid reporting year'
                    END,

                    CASE
                        WHEN key_count > 1
                          AND iso3_code IS NOT NULL
                          AND year IS NOT NULL
                          AND energy_source IS NOT NULL
                        THEN 'DQ-04: Duplicate business key'
                    END,

                    CASE
                        WHEN generation_twh IS NULL
                          OR NOT ISFINITE(generation_twh)
                        THEN 'DQ-05: Invalid electricity value'
                    END,

                    CASE
                        WHEN generation_twh < 0
                          AND energy_source <> 'Net imports'
                        THEN 'DQ-06: Invalid negative value'
                    END,

                    CASE
                        WHEN is_aggregated_source IS NULL
                        THEN 'DQ-05: Invalid source flag'
                    END,

                    CASE
                        WHEN area_type IS NULL
                          OR area_type NOT IN (
                              'Country or economy',
                              'Region'
                          )
                        THEN 'DQ-05: Invalid area type'
                    END

                ) AS rejection_reason

            FROM key_checks

        )

        SELECT *,

            CASE
                WHEN area_type = 'Region'
                    THEN 'excluded'

                WHEN rejection_reason <> ''
                    THEN 'quarantined'

                ELSE 'accepted'

            END AS status

        FROM validation
    """)


# 6. Write Parquet outputs
def write_outputs(con):

    SILVER_FILE.parent.mkdir(
        parents=True, exist_ok=True
    )

    QUARANTINE_FILE.parent.mkdir(
        parents=True, exist_ok=True
    )

    # Validated and typed electricity records
    con.sql("""
        SELECT * EXCLUDE (
            key_count,
            rejection_reason,
            status
        )

        FROM classified_electricity

        WHERE status = 'accepted'

        ORDER BY iso3_code, year, energy_source

    """).write_parquet(
        str(SILVER_FILE),
        compression="zstd"
    )

    # Preserve original source fields for rejected rows
    con.sql("""
        SELECT
            r.*,
            'ember_electricity' AS source_dataset,
            c.rejection_reason,
            CURRENT_TIMESTAMP AS processed_at

        FROM raw_electricity r

        JOIN classified_electricity c
            USING (source_row_id)

        WHERE c.status = 'quarantined'

    """).write_parquet(
        str(QUARANTINE_FILE),
        compression="zstd"
    )


# 7. Generate data quality report
def build_quality_report(con, input_count):

    status_counts = dict(
        con.execute("""
            SELECT status, COUNT(*)

            FROM classified_electricity

            GROUP BY status
        """).fetchall()
    )

    accepted = status_counts.get("accepted", 0)
    excluded = status_counts.get("excluded", 0)
    quarantined = status_counts.get("quarantined", 0)

    reconciled = (
        input_count ==
        accepted + excluded + quarantined
    )

    if not reconciled:
        raise RuntimeError(
            "DQ-10: Record reconciliation failed"
        )

    failures = Counter()

    rejected_reasons = con.execute("""
        SELECT rejection_reason

        FROM classified_electricity

        WHERE status = 'quarantined'
    """).fetchall()

    for (reason,) in rejected_reasons:
        failures.update(reason.split(" | "))

    missing_optional = {}

    for column in OPTIONAL_NUMERIC_COLUMNS:

        missing_optional[column] = con.execute(
            f"""
            SELECT COUNT(*)

            FROM classified_electricity

            WHERE status = 'accepted'
              AND {column} IS NULL
            """
        ).fetchall()[0][0]

    negative_net_imports = con.execute("""
        SELECT COUNT(*)

        FROM classified_electricity

        WHERE status = 'accepted'
          AND energy_source = 'Net imports'
          AND generation_twh < 0
    """).fetchall()[0][0]

    country_count = con.execute("""
        SELECT COUNT(DISTINCT iso3_code)

        FROM classified_electricity

        WHERE status = 'accepted'
    """).fetchall()[0][0]

    return {
        "dataset": "ember_electricity",
        "layer": "Silver",
        "input_records": input_count,
        "accepted_records": accepted,
        "excluded_records": excluded,
        "quarantined_records": quarantined,
        "acceptance_rate_pct": round(
            accepted / input_count * 100, 2
        ),
        "exclusion_reason": "Regional aggregates",
        "validation_failures": dict(failures),
        "missing_optional_values": missing_optional,
        "negative_net_imports_retained": (
            negative_net_imports
        ),
        "countries_and_economies": country_count,
        "reconciliation_status": "PASSED",
    }


# 8. Main transformation workflow
def main():

    print("=" * 65)
    print("EUROGRID - SILVER ELECTRICITY PIPELINE")
    print("=" * 65)

    raw = load_source()

    if raw.empty:
        raise ValueError("Empty electricity dataset")

    print(f"\nInput records: {len(raw):,}")

    normalised = raw.rename(
        columns=COLUMN_MAPPING
    )

    con = duckdb.connect(":memory:")

    try:

        con.register("raw_electricity", raw)
        con.register("source_rows", normalised)

        print("Standardising data types...")
        standardise_data(con)

        print("Applying data quality rules...")
        classify_records(con)

        report = build_quality_report(
            con, len(raw)
        )

        print("Writing Silver and quarantine files...")
        write_outputs(con)

        # Verify the actual Parquet output counts
        silver_count = con.execute(
            "SELECT COUNT(*) FROM read_parquet(?)",
            [str(SILVER_FILE)]
        ).fetchall()[0][0]

        quarantine_count = con.execute(
            "SELECT COUNT(*) FROM read_parquet(?)",
            [str(QUARANTINE_FILE)]
        ).fetchall()[0][0]

        if silver_count != report["accepted_records"]:
            raise RuntimeError(
                "Silver output count mismatch"
            )

        if quarantine_count != report["quarantined_records"]:
            raise RuntimeError(
                "Quarantine output count mismatch"
            )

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
        print(
            f"Quarantine output: "
            f"{QUARANTINE_FILE.name}"
        )
        print(f"Quality report: {REPORT_FILE.name}")

        print(
            "\nSILVER ELECTRICITY PIPELINE "
            "COMPLETED SUCCESSFULLY"
        )

    finally:
        con.close()


if __name__ == "__main__":
    main()
