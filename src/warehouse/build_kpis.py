import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]

GOLD_DIR = ROOT / "data/gold"
REPORT_DIR = ROOT / "reports"

OUTPUT_FILE = GOLD_DIR / "agg_country_year_kpis.parquet"
REPORT_FILE = REPORT_DIR / "kpis_quality_report.json"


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


# 3. Load validated Gold fact tables
def load_inputs(con, fact_report):

    keys = {
        "fact_generation": [
            "iso3_code", "year", "energy_source"
        ],
        "fact_population": [
            "iso3_code", "year"
        ],
    }

    for table, columns in keys.items():

        path = GOLD_DIR / f"{table}.parquet"

        con.execute(
            f"""
            CREATE TEMP TABLE {table} AS
            SELECT * FROM read_parquet(?)
            """,
            [str(path)],
        ).fetchall()

        actual_count = scalar(
            con,
            f"SELECT COUNT(*) FROM {table}"
        )

        expected_count = fact_report[
            "facts"
        ][table]["row_count"]

        if actual_count != expected_count:
            raise RuntimeError(
                f"Fact count mismatch: {table}"
            )

        key_sql = ", ".join(columns)

        null_condition = " OR ".join(
            f"{column} IS NULL"
            for column in columns
        )

        null_keys = scalar(con, f"""
            SELECT COUNT(*)
            FROM {table}
            WHERE {null_condition}
        """)

        duplicate_keys = scalar(con, f"""
            SELECT COUNT(*)
            FROM (
                SELECT {key_sql}
                FROM {table}
                GROUP BY {key_sql}
                HAVING COUNT(*) > 1
            ) AS duplicate_groups
        """)

        if null_keys or duplicate_keys:
            raise RuntimeError(
                f"Invalid fact keys: {table}"
            )

        print(f"Loaded: {table} ({actual_count:,} rows)")


# 4. Transform electricity into country-year format
def build_generation_summary(con):

    con.execute("""
        CREATE TEMP TABLE generation_summary AS

        SELECT
            iso3_code,
            year,

            MAX(
                CASE
                    WHEN energy_source = 'Total generation'
                    THEN generation_twh
                END
            ) AS total_generation_twh,

            MAX(
                CASE
                    WHEN energy_source = 'Renewables'
                    THEN generation_twh
                END
            ) AS renewable_generation_twh,

            MAX(
                CASE
                    WHEN energy_source = 'Fossil'
                    THEN generation_twh
                END
            ) AS fossil_generation_twh,

            MAX(
                CASE
                    WHEN energy_source = 'Nuclear'
                    THEN generation_twh
                END
            ) AS nuclear_generation_twh,

            MAX(
                CASE
                    WHEN energy_source = 'Total generation'
                    THEN emissions_mtco2e
                END
            ) AS total_emissions_mtco2e

        FROM fact_generation

        GROUP BY iso3_code, year

    """).fetchall()

    print("Created: generation_summary")


# 5. Integrate population and calculate KPIs
def build_kpi_table(con):

    con.execute("""
        CREATE TEMP TABLE agg_country_year_kpis AS

        SELECT
            g.iso3_code,
            g.year,

            g.total_generation_twh,
            g.renewable_generation_twh,
            g.fossil_generation_twh,
            g.nuclear_generation_twh,
            g.total_emissions_mtco2e,

            p.population,

            g.renewable_generation_twh * 100.0
                / NULLIF(g.total_generation_twh, 0)
                AS renewable_share_pct,

            g.fossil_generation_twh * 100.0
                / NULLIF(g.total_generation_twh, 0)
                AS fossil_share_pct,

            g.total_generation_twh * 1000000000.0
                / NULLIF(p.population, 0)
                AS generation_per_capita_kwh,

            g.total_emissions_mtco2e * 1000.0
                / NULLIF(g.total_generation_twh, 0)
                AS emissions_intensity

        FROM generation_summary g

        LEFT JOIN fact_population p
            ON g.iso3_code = p.iso3_code
           AND g.year = p.year

    """).fetchall()

    print("Created: agg_country_year_kpis")


# 6. Validate table granularity and relationships
def validate_structure(con):

    expected_rows = scalar(con, """
        SELECT COUNT(*)
        FROM (
            SELECT DISTINCT iso3_code, year
            FROM fact_generation
        ) AS country_years
    """)

    actual_rows = scalar(con, """
        SELECT COUNT(*)
        FROM agg_country_year_kpis
    """)

    duplicate_keys = scalar(con, """
        SELECT COUNT(*)
        FROM (
            SELECT iso3_code, year
            FROM agg_country_year_kpis
            GROUP BY iso3_code, year
            HAVING COUNT(*) > 1
        ) AS duplicate_groups
    """)

    null_keys = scalar(con, """
        SELECT COUNT(*)
        FROM agg_country_year_kpis
        WHERE iso3_code IS NULL
           OR year IS NULL
    """)

    missing_population = scalar(con, """
        SELECT COUNT(*)
        FROM agg_country_year_kpis
        WHERE population IS NULL
           OR population <= 0
    """)

    countries = scalar(con, """
        SELECT COUNT(DISTINCT iso3_code)
        FROM agg_country_year_kpis
    """)

    if actual_rows == 0:
        raise RuntimeError("Empty KPI table")

    if actual_rows != expected_rows:
        raise RuntimeError(
            "Country-year record count mismatch"
        )

    if duplicate_keys or null_keys:
        raise RuntimeError("Invalid KPI business keys")

    if missing_population:
        raise RuntimeError(
            "Missing or invalid population references"
        )

    return {
        "expected_country_year_rows": expected_rows,
        "actual_country_year_rows": actual_rows,
        "countries_and_economies": countries,
        "null_keys": null_keys,
        "duplicate_key_groups": duplicate_keys,
        "missing_population_references": (
            missing_population
        ),
        "validation_status": "PASSED",
    }


# 7. Validate source measurement preservation
def validate_source_values(con):

    mappings = [
        (
            "Total generation",
            "generation_twh",
            "total_generation_twh",
        ),
        (
            "Renewables",
            "generation_twh",
            "renewable_generation_twh",
        ),
        (
            "Fossil",
            "generation_twh",
            "fossil_generation_twh",
        ),
        (
            "Nuclear",
            "generation_twh",
            "nuclear_generation_twh",
        ),
        (
            "Total generation",
            "emissions_mtco2e",
            "total_emissions_mtco2e",
        ),
    ]

    results = {}

    for source, source_column, target_column in mappings:

        mismatches = scalar(
            con,
            f"""
            SELECT COUNT(*)

            FROM agg_country_year_kpis k

            LEFT JOIN fact_generation f
                ON k.iso3_code = f.iso3_code
               AND k.year = f.year
               AND f.energy_source = ?

            WHERE k.{target_column}
                IS DISTINCT FROM f.{source_column}
            """,
            [source],
        )

        results[target_column] = mismatches

    results["population"] = scalar(con, """
        SELECT COUNT(*)

        FROM agg_country_year_kpis k

        LEFT JOIN fact_population p
            ON k.iso3_code = p.iso3_code
           AND k.year = p.year

        WHERE k.population IS DISTINCT FROM p.population
    """)

    if any(results.values()):
        raise RuntimeError(
            f"Source measurement mismatch: {results}"
        )

    results["validation_status"] = "PASSED"

    return results


# 8. Profile missing values and KPI availability
def profile_coverage(con):

    total_rows = scalar(con, """
        SELECT COUNT(*)
        FROM agg_country_year_kpis
    """)

    columns = [
        "total_generation_twh",
        "renewable_generation_twh",
        "fossil_generation_twh",
        "nuclear_generation_twh",
        "total_emissions_mtco2e",
        "population",
        "renewable_share_pct",
        "fossil_share_pct",
        "generation_per_capita_kwh",
        "emissions_intensity",
    ]

    results = {}

    for column in columns:

        missing = scalar(con, f"""
            SELECT COUNT(*)
            FROM agg_country_year_kpis
            WHERE {column} IS NULL
        """)

        results[column] = {
            "available_records": total_rows - missing,
            "missing_records": missing,
            "coverage_pct": round(
                (total_rows - missing)
                / total_rows * 100,
                2,
            ),
        }

    return results


# 9. Validate calculated KPI values
def validate_measures(con):

    checks = {
        "invalid_total_generation": """
            total_generation_twh IS NOT NULL
            AND (
                total_generation_twh < 0
                OR NOT ISFINITE(total_generation_twh)
            )
        """,

        "invalid_population": """
            population IS NULL
            OR population <= 0
        """,

        "invalid_renewable_share": """
            renewable_share_pct IS NOT NULL
            AND NOT ISFINITE(renewable_share_pct)
        """,

        "invalid_fossil_share": """
            fossil_share_pct IS NOT NULL
            AND NOT ISFINITE(fossil_share_pct)
        """,

        "invalid_generation_per_capita": """
            generation_per_capita_kwh IS NOT NULL
            AND (
                generation_per_capita_kwh < 0
                OR NOT ISFINITE(generation_per_capita_kwh)
            )
        """,

        "invalid_emissions_intensity": """
            emissions_intensity IS NOT NULL
            AND NOT ISFINITE(emissions_intensity)
        """,

        "incorrect_zero_denominator_handling": """
            total_generation_twh = 0

            AND (
                renewable_share_pct IS NOT NULL
                OR fossil_share_pct IS NOT NULL
                OR emissions_intensity IS NOT NULL
            )
        """,
    }

    results = {}

    for name, condition in checks.items():

        results[name] = scalar(con, f"""
            SELECT COUNT(*)
            FROM agg_country_year_kpis
            WHERE {condition}
        """)

    if any(results.values()):
        raise RuntimeError(
            f"Invalid KPI measurements: {results}"
        )

    results["validation_status"] = "PASSED"

    return results


# 10. Identify source rounding or share anomalies
def profile_anomalies(con):

    checks = {
        "renewable_share_outside_range": """
            renewable_share_pct < 0
            OR renewable_share_pct > 100
        """,

        "fossil_share_outside_range": """
            fossil_share_pct < 0
            OR fossil_share_pct > 100
        """,

        "combined_share_above_100": """
            renewable_share_pct
            + fossil_share_pct > 100
        """,

        "zero_total_generation": """
            total_generation_twh = 0
        """,
    }

    return {
        name: scalar(con, f"""
            SELECT COUNT(*)
            FROM agg_country_year_kpis
            WHERE {condition}
        """)
        for name, condition in checks.items()
    }


# 11. Display initial country-level KPI results
def display_country_preview(con):

    print("\n===== GERMANY KPI PREVIEW =====")

    result = con.execute("""
        SELECT
            iso3_code,
            year,

            ROUND(total_generation_twh, 2)
                AS generation_twh,

            ROUND(renewable_share_pct, 2)
                AS renewable_pct,

            ROUND(fossil_share_pct, 2)
                AS fossil_pct,

            ROUND(generation_per_capita_kwh, 2)
                AS kwh_per_person,

            ROUND(emissions_intensity, 2)
                AS carbon_intensity

        FROM agg_country_year_kpis

        WHERE iso3_code = 'DEU'
          AND year IN (2000, 2010, 2020, 2025)

        ORDER BY year
    """).df()

    print(result.to_string(index=False))


# 12. Calculate regional reference KPIs
def display_regional_preview(con):

    print("\n===== STUDY REGION KPI PREVIEW =====")

    result = con.execute("""
        SELECT
            year,

            COUNT(*) AS country_year_records,

            COUNT(total_generation_twh)
                AS generation_coverage,

            ROUND(
                SUM(total_generation_twh),
                2
            ) AS generation_twh,

            ROUND(
                SUM(renewable_generation_twh)
                    FILTER (
                        WHERE renewable_share_pct IS NOT NULL
                    )
                * 100.0
                / NULLIF(
                    SUM(total_generation_twh)
                        FILTER (
                            WHERE renewable_share_pct IS NOT NULL
                        ),
                    0
                ),
                2
            ) AS renewable_pct,

            ROUND(
                SUM(fossil_generation_twh)
                    FILTER (
                        WHERE fossil_share_pct IS NOT NULL
                    )
                * 100.0
                / NULLIF(
                    SUM(total_generation_twh)
                        FILTER (
                            WHERE fossil_share_pct IS NOT NULL
                        ),
                    0
                ),
                2
            ) AS fossil_pct,

            ROUND(
                SUM(total_generation_twh)
                    FILTER (
                        WHERE generation_per_capita_kwh
                            IS NOT NULL
                    )
                * 1000000000.0
                / NULLIF(
                    SUM(population)
                        FILTER (
                            WHERE generation_per_capita_kwh
                                IS NOT NULL
                        ),
                    0
                ),
                2
            ) AS kwh_per_person,

            ROUND(
                SUM(total_emissions_mtco2e)
                    FILTER (
                        WHERE emissions_intensity IS NOT NULL
                    )
                * 1000.0
                / NULLIF(
                    SUM(total_generation_twh)
                        FILTER (
                            WHERE emissions_intensity IS NOT NULL
                        ),
                    0
                ),
                2
            ) AS carbon_intensity

        FROM agg_country_year_kpis

        WHERE year IN (2000, 2010, 2020, 2025)

        GROUP BY year

        ORDER BY year
    """).df()

    print(result.to_string(index=False))

    print("\nRegional KPI coverage by year:")

    coverage = con.execute("""
        SELECT
            year,

            COUNT(*) AS country_year_records,

            COUNT(renewable_share_pct)
                AS renewable_contributors,

            COUNT(fossil_share_pct)
                AS fossil_contributors,

            COUNT(generation_per_capita_kwh)
                AS per_capita_contributors,

            COUNT(emissions_intensity)
                AS intensity_contributors

        FROM agg_country_year_kpis

        WHERE year IN (2000, 2010, 2020, 2025)

        GROUP BY year

        ORDER BY year
    """).df()

    print(coverage.to_string(index=False))


# 13. Export and verify the Gold KPI table
def export_kpis(con, expected_count):

    temporary_file = GOLD_DIR / (
        "agg_country_year_kpis.tmp.parquet"
    )

    con.sql("""
        SELECT *
        FROM agg_country_year_kpis
        ORDER BY iso3_code, year
    """).write_parquet(
        str(temporary_file),
        compression="zstd",
    )

    actual_count = scalar(
        con,
        "SELECT COUNT(*) FROM read_parquet(?)",
        [str(temporary_file)],
    )

    if actual_count != expected_count:
        raise RuntimeError(
            "KPI Parquet output count mismatch"
        )

    temporary_file.replace(OUTPUT_FILE)

    print(f"\nExported: {OUTPUT_FILE.name}")

    return {
        "row_count": actual_count,
        "file_size_bytes": OUTPUT_FILE.stat().st_size,
        "output_verification": "PASSED",
    }


# 14. Main KPI workflow
def main():

    print("=" * 65)
    print("EUROGRID - GOLD BUSINESS KPI PIPELINE")
    print("=" * 65)

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    REPORT_FILE.unlink(missing_ok=True)

    fact_report = read_report(
        "facts_quality_report.json"
    )

    print("\nFact table pipeline status: PASSED")

    con = duckdb.connect(":memory:")

    try:

        print("\n===== LOADING FACT TABLES =====")

        load_inputs(con, fact_report)

        print("\n===== COUNTRY-YEAR AGGREGATION =====")

        build_generation_summary(con)
        build_kpi_table(con)

        print("\n===== STRUCTURAL VALIDATION =====")

        structure = validate_structure(con)

        print("\n===== SOURCE VALUE VALIDATION =====")

        source_validation = validate_source_values(con)

        print("\n===== KPI MEASURE VALIDATION =====")

        measures = validate_measures(con)

        coverage = profile_coverage(con)
        anomalies = profile_anomalies(con)

        display_country_preview(con)
        display_regional_preview(con)

        output = export_kpis(
            con,
            structure["actual_country_year_rows"],
        )

        report = {
            "project": "EuroGrid Intelligence",
            "layer": "Gold",
            "stage": "Business KPIs",

            "completed_at_utc": datetime.now(
                timezone.utc
            ).isoformat(),

            "table": "agg_country_year_kpis",

            "grain": "One country per reporting year",

            "primary_key": ["iso3_code", "year"],

            "primary_kpi_count": 5,

            "structure_validation": structure,

            "source_value_validation": (
                source_validation
            ),

            "measure_validation": measures,

            "measurement_coverage": coverage,

            "source_anomalies": anomalies,

            "output": output,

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

        print("\n===== KPI QUALITY REPORT =====")
        print(json.dumps(report, indent=4))

        print(f"\nReport saved: {REPORT_FILE.name}")

        print(
            "\nGOLD BUSINESS KPI PIPELINE "
            "COMPLETED SUCCESSFULLY"
        )

    finally:
        con.close()


if __name__ == "__main__":
    main()
