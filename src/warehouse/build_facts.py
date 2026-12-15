import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]

SILVER_DIR = ROOT / "data/silver"
GOLD_DIR = ROOT / "data/gold"
REPORT_DIR = ROOT / "reports"

REPORT_FILE = REPORT_DIR / "facts_quality_report.json"

EXCLUDED_SOURCES = ("Demand", "Net imports")


# 2. Utility functions
def scalar(con, query, parameters=None):

    return con.execute(
        query,
        parameters or [],
    ).fetchall()[0][0]


def read_report(filename):

    path = REPORT_DIR / filename

    with path.open(encoding="utf-8") as file:
        report = json.load(file)

    if report["pipeline_status"] != "PASSED":
        raise RuntimeError(
            f"Upstream validation failed: {filename}"
        )

    return report


def load_table(con, table, path):

    if not path.is_file():
        raise FileNotFoundError(
            f"Required dataset missing: {path}"
        )

    con.execute(
        f"""
        CREATE TEMP TABLE {table} AS
        SELECT * FROM read_parquet(?)
        """,
        [str(path)],
    ).fetchall()


# 3. Load Silver data and Gold dimensions
def load_inputs(con):

    for name in ["electricity", "population"]:

        load_table(
            con,
            name,
            SILVER_DIR / f"{name}_clean.parquet",
        )

    for name in [
        "dim_country",
        "dim_year",
        "dim_energy_source",
    ]:

        load_table(
            con,
            name,
            GOLD_DIR / f"{name}.parquet",
        )


# 4. Validate table keys
def validate_keys(con, table, columns):

    key_sql = ", ".join(columns)

    null_condition = " OR ".join(
        f"{column} IS NULL"
        for column in columns
    )

    row_count = scalar(
        con,
        f"SELECT COUNT(*) FROM {table}"
    )

    null_keys = scalar(
        con,
        f"""
        SELECT COUNT(*)
        FROM {table}
        WHERE {null_condition}
        """
    )

    duplicate_keys = scalar(
        con,
        f"""
        SELECT COUNT(*)

        FROM (
            SELECT {key_sql}
            FROM {table}
            GROUP BY {key_sql}
            HAVING COUNT(*) > 1
        ) AS duplicate_groups
        """
    )

    if row_count == 0:
        raise RuntimeError(
            f"Empty table: {table}"
        )

    if null_keys or duplicate_keys:
        raise RuntimeError(
            f"Business key validation failed: {table}"
        )

    return {
        "primary_key": columns,
        "row_count": row_count,
        "null_keys": null_keys,
        "duplicate_key_groups": duplicate_keys,
        "validation_status": "PASSED",
    }


# 5. Verify upstream inputs
def verify_inputs(con, silver_report, dimension_report):

    for name in ["electricity", "population"]:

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

    dimension_keys = {
        "dim_country": ["iso3_code"],
        "dim_year": ["year"],
        "dim_energy_source": ["energy_source"],
    }

    for table, keys in dimension_keys.items():

        validation = validate_keys(
            con, table, keys
        )

        expected_count = dimension_report[
            "dimensions"
        ][table]["row_count"]

        if validation["row_count"] != expected_count:
            raise RuntimeError(
                f"Dimension count mismatch: {table}"
            )


# 6. Build electricity generation fact
def build_fact_generation(con):

    con.execute(
        """
        CREATE TEMP TABLE fact_generation AS

        SELECT
            iso3_code,
            year,
            energy_source,
            generation_twh,
            emissions_mtco2e,
            emissions_intensity,
            source_share_pct

        FROM electricity

        WHERE energy_source NOT IN (?, ?)
        """,
        list(EXCLUDED_SOURCES),
    ).fetchall()

    print("Created: fact_generation")


# 7. Build population fact
def build_fact_population(con):

    con.execute("""
        CREATE TEMP TABLE fact_population AS

        SELECT
            iso3_code,
            year,
            population

        FROM population
    """).fetchall()

    print("Created: fact_population")


# 8. Validate foreign key relationships
def validate_references(con):

    relationships = [
        (
            "fact_generation",
            "dim_country",
            "iso3_code",
        ),
        (
            "fact_generation",
            "dim_year",
            "year",
        ),
        (
            "fact_generation",
            "dim_energy_source",
            "energy_source",
        ),
        (
            "fact_population",
            "dim_country",
            "iso3_code",
        ),
        (
            "fact_population",
            "dim_year",
            "year",
        ),
    ]

    results = {}

    for fact, dimension, key in relationships:

        missing = scalar(
            con,
            f"""
            SELECT COUNT(*)

            FROM {fact} f

            WHERE NOT EXISTS (
                SELECT 1
                FROM {dimension} d
                WHERE f.{key} = d.{key}
            )
            """
        )

        name = f"{fact}_to_{dimension}"

        results[name] = {
            "foreign_key": key,
            "missing_references": missing,
            "validation_status": (
                "PASSED" if missing == 0 else "FAILED"
            ),
        }

        if missing:
            raise RuntimeError(
                f"Foreign key validation failed: {name}"
            )

    return results


# 9. Reconcile source and fact record counts
def validate_reconciliation(con, dimension_report):

    electricity_count = scalar(
        con,
        "SELECT COUNT(*) FROM electricity"
    )

    generation_count = scalar(
        con,
        "SELECT COUNT(*) FROM fact_generation"
    )

    excluded_count = scalar(
        con,
        """
        SELECT COUNT(*)
        FROM electricity
        WHERE energy_source IN (?, ?)
        """,
        list(EXCLUDED_SOURCES),
    )

    population_input = scalar(
        con,
        "SELECT COUNT(*) FROM population"
    )

    population_output = scalar(
        con,
        "SELECT COUNT(*) FROM fact_population"
    )

    if electricity_count != (
        generation_count + excluded_count
    ):
        raise RuntimeError(
            "Generation reconciliation failed"
        )

    if excluded_count != dimension_report[
        "electricity_rows_outside_generation_scope"
    ]:
        raise RuntimeError(
            "Excluded generation count mismatch"
        )

    if population_input != population_output:
        raise RuntimeError(
            "Population reconciliation failed"
        )

    return {
        "electricity_input_records": electricity_count,
        "generation_fact_records": generation_count,
        "excluded_non_generation_records": excluded_count,
        "population_input_records": population_input,
        "population_fact_records": population_output,
        "reconciliation_status": "PASSED",
    }


# 10. Validate analytical measurements
def validate_measures(con):

    checks = {
        "invalid_generation_values": """
            SELECT COUNT(*)

            FROM fact_generation

            WHERE generation_twh IS NULL
               OR NOT ISFINITE(generation_twh)
               OR generation_twh < 0
        """,

        "invalid_population_values": """
            SELECT COUNT(*)

            FROM fact_population

            WHERE population IS NULL
               OR population <= 0
        """,

        "excluded_sources_in_generation": """
            SELECT COUNT(*)

            FROM fact_generation

            WHERE energy_source IN (
                'Demand', 'Net imports'
            )
        """,

        "missing_population_references": """
            SELECT COUNT(*)

            FROM (
                SELECT DISTINCT iso3_code, year
                FROM fact_generation
            ) g

            WHERE NOT EXISTS (
                SELECT 1
                FROM fact_population p
                WHERE p.iso3_code = g.iso3_code
                  AND p.year = g.year
            )
        """,
    }

    results = {
        name: scalar(con, query)
        for name, query in checks.items()
    }

    if any(results.values()):
        raise RuntimeError(
            f"Fact measure validation failed: {results}"
        )

    results["validation_status"] = "PASSED"

    return results


# 11. Profile missing optional measurements
def profile_optional_measures(con):

    results = {}

    for column in [
        "emissions_mtco2e",
        "emissions_intensity",
        "source_share_pct",
    ]:

        results[column] = scalar(
            con,
            f"""
            SELECT COUNT(*)

            FROM fact_generation

            WHERE {column} IS NULL
            """
        )

    return results


# 12. Export fact tables as Parquet
def export_facts(con, facts):

    GOLD_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_files = []

    for table, validation in facts.items():

        order_by = ", ".join(
            validation["primary_key"]
        )

        temporary_path = (
            GOLD_DIR / f"{table}.tmp.parquet"
        )

        final_path = (
            GOLD_DIR / f"{table}.parquet"
        )

        con.sql(
            f"""
            SELECT *
            FROM {table}
            ORDER BY {order_by}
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

    for temporary_path, final_path in temporary_files:

        temporary_path.replace(final_path)

        print(f"Exported: {final_path.name}")


# 13. Main fact table workflow
def main():

    print("=" * 65)
    print("EUROGRID - GOLD FACT TABLE PIPELINE")
    print("=" * 65)

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    REPORT_FILE.unlink(missing_ok=True)

    silver_report = read_report(
        "silver_quality_report.json"
    )

    dimension_report = read_report(
        "dimensions_quality_report.json"
    )

    print("\nSilver pipeline status: PASSED")
    print("Dimension pipeline status: PASSED")

    con = duckdb.connect(":memory:")

    try:

        print("\n===== LOADING INPUTS =====")

        load_inputs(con)

        verify_inputs(
            con,
            silver_report,
            dimension_report,
        )

        print("\n===== BUILDING FACT TABLES =====")

        build_fact_generation(con)
        build_fact_population(con)

        print("\n===== PRIMARY KEY VALIDATION =====")

        facts = {
            "fact_generation": validate_keys(
                con,
                "fact_generation",
                ["iso3_code", "year", "energy_source"],
            ),
            "fact_population": validate_keys(
                con,
                "fact_population",
                ["iso3_code", "year"],
            ),
        }

        print("\n===== FOREIGN KEY VALIDATION =====")

        references = validate_references(con)

        print("\n===== RECORD RECONCILIATION =====")

        reconciliation = validate_reconciliation(
            con,
            dimension_report,
        )

        print("\n===== MEASURE VALIDATION =====")

        measures = validate_measures(con)

        optional_missing = profile_optional_measures(
            con
        )

        print("\n===== PARQUET EXPORT =====")

        export_facts(con, facts)

        report = {
            "project": "EuroGrid Intelligence",
            "layer": "Gold",
            "stage": "Fact tables",
            "completed_at_utc": datetime.now(
                timezone.utc
            ).isoformat(),
            "fact_table_count": len(facts),
            "total_fact_records": sum(
                item["row_count"]
                for item in facts.values()
            ),
            "excluded_energy_sources": list(
                EXCLUDED_SOURCES
            ),
            "facts": facts,
            "foreign_key_validation": references,
            "reconciliation": reconciliation,
            "measure_validation": measures,
            "missing_optional_values": optional_missing,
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

        print("\n===== FACT TABLE QUALITY REPORT =====")
        print(json.dumps(report, indent=4))

        print(f"\nReport saved: {REPORT_FILE.name}")

        print(
            "\nGOLD FACT TABLE PIPELINE "
            "COMPLETED SUCCESSFULLY"
        )

    finally:
        con.close()


if __name__ == "__main__":
    main()
