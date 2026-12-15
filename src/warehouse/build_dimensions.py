import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]

SILVER_DIR = ROOT / "data/silver"
GOLD_DIR = ROOT / "data/gold"
REPORT_DIR = ROOT / "reports"

SILVER_REPORT = REPORT_DIR / "silver_quality_report.json"
REPORT_FILE = REPORT_DIR / "dimensions_quality_report.json"

START_YEAR = 1985
END_YEAR = 2025


# 2. Explicit energy source classification
ENERGY_SOURCE_MAPPING = {
    # Renewable sources and aggregates
    "Solar": "Renewable",
    "Wind": "Renewable",
    "Onshore wind": "Renewable",
    "Offshore wind": "Renewable",
    "Hydro": "Renewable",
    "Bioenergy": "Renewable",
    "Other renewables": "Renewable",
    "Renewables": "Renewable",
    "Wind and solar": "Renewable",
    "Hydro, bioenergy and other renewables": "Renewable",

    # Fossil sources and aggregates
    "Coal": "Fossil",
    "Hard coal": "Fossil",
    "Lignite": "Fossil",
    "Gas": "Fossil",
    "Other fossil": "Fossil",
    "Fossil": "Fossil",

    # Nuclear
    "Nuclear": "Nuclear",

    # Mixed and total aggregates
    "Clean": "Mixed or total aggregate",
    "Thermal": "Mixed or total aggregate",
    "Total generation": "Mixed or total aggregate",
}


EXCLUDED_SOURCES = {
    "Demand",
    "Net imports",
}


# 3. Safe scalar query execution
def scalar(con, query, parameters=None):

    return con.execute(
        query,
        parameters or [],
    ).fetchall()[0][0]


# 4. Verify Silver pipeline status
def verify_silver():

    if not SILVER_REPORT.is_file():
        raise FileNotFoundError(
            "Silver quality report is missing. "
            "Run run_silver.py first."
        )

    with SILVER_REPORT.open(encoding="utf-8") as file:
        report = json.load(file)

    if report["pipeline_status"] != "PASSED":
        raise RuntimeError(
            "Silver pipeline has not passed validation"
        )

    for filename in [
        "electricity_clean.parquet",
        "population_clean.parquet",
        "countries_clean.parquet",
    ]:

        if not (SILVER_DIR / filename).is_file():
            raise FileNotFoundError(
                f"Missing Silver dataset: {filename}"
            )

    return report


# 5. Load the validated Silver datasets
def load_silver_tables(con):

    for name in [
        "electricity",
        "population",
        "countries",
    ]:

        path = SILVER_DIR / f"{name}_clean.parquet"

        con.execute(
            f"""
            CREATE TEMP TABLE {name} AS

            SELECT *
            FROM read_parquet(?)
            """,
            [str(path)],
        ).fetchall()


# 6. Build country dimension
def build_dim_country(con):

    con.execute("""
        CREATE TEMP TABLE dim_country AS

        SELECT
            iso3_code,
            country_name,
            wb_region,
            income_group,
            capital_city,
            capital_latitude,
            capital_longitude

        FROM countries

    """).fetchall()

    print("Created: dim_country")


# 7. Build year dimension
def build_dim_year(con):

    con.execute(
        """
        CREATE TEMP TABLE dim_year AS

        SELECT
            CAST(y AS INTEGER) AS year,

            CAST(
                y - (y % 10)
                AS INTEGER
            ) AS decade

        FROM range(?, ?) AS years(y)
        """,
        [START_YEAR, END_YEAR + 1],
    ).fetchall()

    print("Created: dim_year")


# 8. Build energy source dimension
def build_dim_energy_source(con):

    source_rows = con.execute("""
        SELECT DISTINCT energy_source
        FROM electricity
        ORDER BY energy_source
    """).fetchall()

    observed_sources = {
        row[0] for row in source_rows
    }

    known_sources = (
        set(ENERGY_SOURCE_MAPPING)
        | EXCLUDED_SOURCES
    )

    unknown_sources = (
        observed_sources - known_sources
    )

    if unknown_sources:
        raise ValueError(
            f"Unmapped energy sources: "
            f"{sorted(unknown_sources, key=str)}"
        )

    # A source must have a consistent aggregate flag
    inconsistent_flags = con.execute("""
        SELECT energy_source

        FROM electricity

        WHERE energy_source NOT IN (
            'Demand', 'Net imports'
        )

        GROUP BY energy_source

        HAVING COUNT(
            DISTINCT is_aggregated_source
        ) <> 1

        OR COUNT(is_aggregated_source) <> COUNT(*)

    """).fetchall()

    if inconsistent_flags:
        raise RuntimeError(
            f"Inconsistent aggregate flags: "
            f"{inconsistent_flags}"
        )

    # Create an explicit classification mapping table
    con.execute("""
        CREATE TEMP TABLE source_mapping (
            energy_source VARCHAR PRIMARY KEY,
            energy_category VARCHAR NOT NULL
        )
    """).fetchall()

    con.executemany(
        """
        INSERT INTO source_mapping
        VALUES (?, ?)
        """,
        list(ENERGY_SOURCE_MAPPING.items()),
    )

    con.fetchall()

    con.execute("""
        CREATE TEMP TABLE dim_energy_source AS

        SELECT DISTINCT
            e.energy_source,
            m.energy_category,
            e.is_aggregated_source

        FROM electricity e

        INNER JOIN source_mapping m
            ON e.energy_source = m.energy_source

        WHERE e.energy_source NOT IN (
            'Demand', 'Net imports'
        )

    """).fetchall()

    print("Created: dim_energy_source")


# 9. Validate dimension primary keys
def validate_dimension(con, table, key):

    row_count = scalar(
        con,
        f"SELECT COUNT(*) FROM {table}"
    )

    null_keys = scalar(
        con,
        f"""
        SELECT COUNT(*)
        FROM {table}
        WHERE {key} IS NULL
        """
    )

    duplicate_keys = scalar(
        con,
        f"""
        SELECT COUNT(*)

        FROM (
            SELECT {key}

            FROM {table}

            GROUP BY {key}

            HAVING COUNT(*) > 1

        ) AS duplicate_groups
        """
    )

    if row_count == 0:
        raise RuntimeError(
            f"Empty dimension: {table}"
        )

    if null_keys or duplicate_keys:
        raise RuntimeError(
            f"Invalid primary key: {table}"
        )

    return {
        "primary_key": key,
        "row_count": row_count,
        "null_keys": null_keys,
        "duplicate_key_groups": duplicate_keys,
        "validation_status": "PASSED",
    }


# 10. Validate dimension reference coverage
def validate_references(con):

    checks = {
        "missing_electricity_countries": """
            SELECT COUNT(*)

            FROM electricity e

            WHERE NOT EXISTS (
                SELECT 1
                FROM dim_country c
                WHERE c.iso3_code = e.iso3_code
            )
        """,

        "missing_population_countries": """
            SELECT COUNT(*)

            FROM population p

            WHERE NOT EXISTS (
                SELECT 1
                FROM dim_country c
                WHERE c.iso3_code = p.iso3_code
            )
        """,

        "missing_electricity_years": """
            SELECT COUNT(*)

            FROM electricity e

            WHERE NOT EXISTS (
                SELECT 1
                FROM dim_year y
                WHERE y.year = e.year
            )
        """,

        "missing_population_years": """
            SELECT COUNT(*)

            FROM population p

            WHERE NOT EXISTS (
                SELECT 1
                FROM dim_year y
                WHERE y.year = p.year
            )
        """,

        "missing_energy_sources": """
            SELECT COUNT(*)

            FROM electricity e

            WHERE e.energy_source NOT IN (
                'Demand', 'Net imports'
            )

            AND NOT EXISTS (
                SELECT 1
                FROM dim_energy_source s
                WHERE s.energy_source = e.energy_source
            )
        """,

        "invalid_dimension_sources": """
            SELECT COUNT(*)

            FROM dim_energy_source

            WHERE energy_source IN (
                'Demand', 'Net imports'
            )
        """,

        "missing_country_names": """
            SELECT COUNT(*)

            FROM dim_country

            WHERE country_name IS NULL
               OR TRIM(country_name) = ''
        """,

        "missing_energy_classifications": """
            SELECT COUNT(*)

            FROM dim_energy_source

            WHERE energy_category IS NULL
               OR is_aggregated_source IS NULL
        """,
    }

    results = {
        name: scalar(con, query)
        for name, query in checks.items()
    }

    if any(results.values()):
        raise RuntimeError(
            f"Dimension reference validation failed: "
            f"{results}"
        )

    results["validation_status"] = "PASSED"

    return results


# 11. Export dimensions as Parquet
def export_dimensions(con, dimensions):

    GOLD_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_files = []

    for table, validation in dimensions.items():

        key = validation["primary_key"]

        final_path = GOLD_DIR / f"{table}.parquet"
        temporary_path = GOLD_DIR / f"{table}.tmp.parquet"

        con.sql(
            f"""
            SELECT *
            FROM {table}
            ORDER BY {key}
            """
        ).write_parquet(
            str(temporary_path),
            compression="zstd",
        )

        actual_count = scalar(
            con,
            "SELECT COUNT(*) FROM read_parquet(?)",
            [str(temporary_path)],
        )

        if actual_count != validation["row_count"]:
            raise RuntimeError(
                f"Parquet count mismatch: {table}"
            )

        validation["output_verification"] = "PASSED"

        temporary_files.append(
            (temporary_path, final_path)
        )

    # Publish files after all export checks pass
    for temporary_path, final_path in temporary_files:

        temporary_path.replace(final_path)

        print(f"Exported: {final_path.name}")


# 12. Main Gold dimension workflow
def main():

    print("=" * 65)
    print("EUROGRID - GOLD DIMENSION PIPELINE")
    print("=" * 65)

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    REPORT_FILE.unlink(missing_ok=True)

    silver_report = verify_silver()

    print("\nSilver pipeline status: PASSED")

    con = duckdb.connect(":memory:")

    try:

        load_silver_tables(con)

        # Verify current Silver file counts
        for name in [
            "electricity",
            "population",
            "countries",
        ]:

            actual_count = scalar(
                con,
                f"SELECT COUNT(*) FROM {name}"
            )

            expected_count = silver_report[
                "datasets"
            ][name]["accepted_records"]

            if actual_count != expected_count:
                raise RuntimeError(
                    f"Silver record count mismatch: {name}"
                )

        print("\n===== BUILDING DIMENSIONS =====")

        build_dim_country(con)
        build_dim_year(con)
        build_dim_energy_source(con)

        print("\n===== PRIMARY KEY VALIDATION =====")

        dimensions = {
            "dim_country": validate_dimension(
                con, "dim_country", "iso3_code"
            ),
            "dim_year": validate_dimension(
                con, "dim_year", "year"
            ),
            "dim_energy_source": validate_dimension(
                con, "dim_energy_source", "energy_source"
            ),
        }

        expected_years = END_YEAR - START_YEAR + 1

        if (
            dimensions["dim_year"]["row_count"]
            != expected_years
        ):
            raise RuntimeError(
                "Year dimension count mismatch"
            )

        print("\n===== REFERENCE VALIDATION =====")

        references = validate_references(con)

        excluded_rows = scalar(con, """
            SELECT COUNT(*)

            FROM electricity

            WHERE energy_source IN (
                'Demand', 'Net imports'
            )
        """)

        print("\n===== PARQUET EXPORT =====")

        export_dimensions(con, dimensions)

        report = {
            "project": "EuroGrid Intelligence",
            "layer": "Gold",
            "stage": "Dimension tables",
            "completed_at_utc": datetime.now(
                timezone.utc
            ).isoformat(),
            "dimension_count": len(dimensions),
            "total_dimension_records": sum(
                item["row_count"]
                for item in dimensions.values()
            ),
            "excluded_energy_sources": sorted(
                EXCLUDED_SOURCES
            ),
            "electricity_rows_outside_generation_scope": (
                excluded_rows
            ),
            "dimensions": dimensions,
            "reference_validation": references,
            "pipeline_status": "PASSED",
        }

        temporary_report = REPORT_FILE.with_suffix(
            ".json.tmp"
        )

        temporary_report.write_text(
            json.dumps(report, indent=4),
            encoding="utf-8",
        )

        temporary_report.replace(REPORT_FILE)

        print("\n===== DIMENSION QUALITY REPORT =====")
        print(json.dumps(report, indent=4))

        print(f"\nReport saved: {REPORT_FILE.name}")

        print(
            "\nGOLD DIMENSION PIPELINE "
            "COMPLETED SUCCESSFULLY"
        )

    finally:
        con.close()


if __name__ == "__main__":
    main()
