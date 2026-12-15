import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]

SILVER_DIR = ROOT / "data/silver"
QUARANTINE_DIR = ROOT / "data/quarantine"
REPORT_DIR = ROOT / "reports"

BASELINE_FILE = ROOT / "config/bronze_baseline.json"

REPORT_FILE = REPORT_DIR / "silver_quality_report.json"


PIPELINE_STEPS = [
    (
        "Bronze integrity verification",
        "src/ingestion/run_bronze.py",
    ),
    (
        "Electricity transformation",
        "src/transformation/clean_electricity.py",
    ),
    (
        "Population transformation",
        "src/transformation/clean_population.py",
    ),
    (
        "Country metadata transformation",
        "src/transformation/clean_countries.py",
    ),
]


DATASETS = {
    "electricity": "ember_electricity",
    "population": "world_bank_population",
    "countries": "world_bank_countries",
}


# 2. Execute an individual pipeline step
def run_step(name, script):

    print("\n" + "=" * 65, flush=True)
    print(f"RUNNING: {name}", flush=True)
    print("=" * 65, flush=True)

    start = time.perf_counter()

    subprocess.run(
        [sys.executable, str(ROOT / script)],
        cwd=ROOT,
        check=True,
    )

    elapsed = time.perf_counter() - start

    print(f"\nStep completed: {name}")
    print(f"Execution time: {elapsed:.3f} seconds")

    return {
        "step": name,
        "status": "PASSED",
        "duration_seconds": round(elapsed, 3),
    }


# 3. Read JSON metadata
def read_json(path):

    with path.open(encoding="utf-8") as file:
        return json.load(file)


# 4. Execute scalar SQL queries safely
def scalar(con, query, parameters=None):

    return con.execute(
        query,
        parameters or [],
    ).fetchall()[0][0]


# 5. Load the generated Silver tables
def load_silver_tables(con):

    for name in DATASETS:

        path = SILVER_DIR / f"{name}_clean.parquet"

        con.execute(
            f"""
            CREATE TEMP TABLE {name} AS
            SELECT * FROM read_parquet(?)
            """,
            [str(path)],
        ).fetchall()


# 6. Independently validate record counts
def validate_counts(con):

    baseline = read_json(BASELINE_FILE)

    baseline_counts = {
        item["dataset"]: item["record_count"]
        for item in baseline["datasets"]
    }

    reports = {}

    totals = {
        "input_records": 0,
        "accepted_records": 0,
        "excluded_records": 0,
        "quarantined_records": 0,
    }

    for name, dataset_id in DATASETS.items():

        report = read_json(
            REPORT_DIR / f"{name}_quality_report.json"
        )

        if report["dataset"] != dataset_id:
            raise RuntimeError(
                f"Unexpected dataset report: {name}"
            )

        if report["reconciliation_status"] != "PASSED":
            raise RuntimeError(
                f"Reconciliation failed: {name}"
            )

        if report["output_verification"] != "PASSED":
            raise RuntimeError(
                f"Output verification failed: {name}"
            )

        if (
            report["input_records"]
            != baseline_counts[dataset_id]
        ):
            raise RuntimeError(
                f"Bronze input count mismatch: {name}"
            )

        silver_count = scalar(
            con,
            f"SELECT COUNT(*) FROM {name}"
        )

        quarantine_path = (
            QUARANTINE_DIR / f"{name}_rejected.parquet"
        )

        quarantine_count = scalar(
            con,
            "SELECT COUNT(*) FROM read_parquet(?)",
            [str(quarantine_path)],
        )

        if silver_count != report["accepted_records"]:
            raise RuntimeError(
                f"Silver count mismatch: {name}"
            )

        if quarantine_count != report["quarantined_records"]:
            raise RuntimeError(
                f"Quarantine count mismatch: {name}"
            )

        reconciled = (
            silver_count
            + report["excluded_records"]
            + quarantine_count
        )

        if reconciled != report["input_records"]:
            raise RuntimeError(
                f"DQ-10: Reconciliation failed: {name}"
            )

        reports[name] = report

        for key in totals:
            totals[key] += report[key]

    if totals["input_records"] != baseline["total_records"]:
        raise RuntimeError("Bronze total count mismatch")

    if totals["input_records"] != (
        totals["accepted_records"]
        + totals["excluded_records"]
        + totals["quarantined_records"]
    ):
        raise RuntimeError(
            "Combined record reconciliation failed"
        )

    totals["acceptance_rate_pct"] = round(
        totals["accepted_records"]
        / totals["input_records"] * 100,
        2,
    )

    totals["reconciliation_status"] = "PASSED"

    return reports, totals


# 7. Validate business key uniqueness
def validate_business_keys(con):

    keys = {
        "electricity": [
            "iso3_code", "year", "energy_source"
        ],
        "population": [
            "iso3_code", "year"
        ],
        "countries": [
            "iso3_code"
        ],
    }

    results = {}

    for table, columns in keys.items():

        key_sql = ", ".join(columns)

        null_condition = " OR ".join(
            f"{column} IS NULL"
            for column in columns
        )

        null_keys = scalar(
            con,
            f"""
            SELECT COUNT(*)
            FROM {table}
            WHERE {null_condition}
            """,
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
            """,
        )

        results[table] = {
            "business_key": columns,
            "null_key_records": null_keys,
            "duplicate_key_groups": duplicate_keys,
        }

        if null_keys or duplicate_keys:
            raise RuntimeError(
                f"Business key validation failed: {table}"
            )

    return results


# 8. Validate integration coverage
def validate_integration(con):

    required_countries = scalar(con, """
        SELECT COUNT(DISTINCT iso3_code)
        FROM electricity
    """)

    required_pairs = scalar(con, """
        SELECT COUNT(*)
        FROM (
            SELECT DISTINCT iso3_code, year
            FROM electricity
        ) AS required
    """)

    if required_countries == 0 or required_pairs == 0:
        raise RuntimeError("Electricity scope is empty")

    missing_countries = con.execute("""
        SELECT DISTINCT e.iso3_code

        FROM electricity e

        WHERE NOT EXISTS (
            SELECT 1
            FROM countries c
            WHERE c.iso3_code = e.iso3_code
        )

        ORDER BY e.iso3_code

    """).fetchall()

    missing_population = con.execute("""
        SELECT DISTINCT e.iso3_code, e.year

        FROM electricity e

        WHERE NOT EXISTS (
            SELECT 1
            FROM population p
            WHERE p.iso3_code = e.iso3_code
              AND p.year = e.year
              AND p.population > 0
        )

        ORDER BY e.iso3_code, e.year

    """).fetchall()

    matched_countries = (
        required_countries - len(missing_countries)
    )

    matched_pairs = (
        required_pairs - len(missing_population)
    )

    metadata_coverage = round(
        matched_countries / required_countries * 100,
        2,
    )

    population_coverage = round(
        matched_pairs / required_pairs * 100,
        2,
    )

    # Check that enrichment does not multiply records
    electricity_rows = scalar(
        con,
        "SELECT COUNT(*) FROM electricity"
    )

    joined_rows = scalar(con, """
        SELECT COUNT(*)

        FROM electricity e

        LEFT JOIN countries c
            ON e.iso3_code = c.iso3_code

        LEFT JOIN population p
            ON e.iso3_code = p.iso3_code
           AND e.year = p.year
    """)

    if electricity_rows != joined_rows:
        raise RuntimeError(
            "Join cardinality failure: record multiplication"
        )

    coverage_complete = (
        not missing_countries
        and not missing_population
    )

    return {
        "required_countries": required_countries,
        "matched_countries": matched_countries,
        "metadata_coverage_pct": metadata_coverage,
        "required_country_year_pairs": required_pairs,
        "matched_country_year_pairs": matched_pairs,
        "population_coverage_pct": population_coverage,
        "missing_country_codes": [
            code for (code,) in missing_countries
        ],
        "missing_population_keys": [
            {"iso3_code": code, "year": year}
            for code, year in missing_population
        ],
        "electricity_rows_before_join": electricity_rows,
        "electricity_rows_after_join": joined_rows,
        "join_cardinality_status": "PASSED",
        "coverage_status": (
            "PASSED" if coverage_complete else "WARNING"
        ),
    }


# 9. Main orchestration workflow
def main():

    start = time.perf_counter()

    print("=" * 65)
    print("EUROGRID INTELLIGENCE - SILVER PIPELINE")
    print("=" * 65)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    # Prevent an old report from indicating current success
    REPORT_FILE.unlink(missing_ok=True)

    step_results = []

    for name, script in PIPELINE_STEPS:
        step_results.append(run_step(name, script))

    print("\n===== INDEPENDENT SILVER VALIDATION =====")

    con = duckdb.connect(":memory:")

    try:

        load_silver_tables(con)

        reports, totals = validate_counts(con)

        business_keys = validate_business_keys(con)

        integration = validate_integration(con)

    finally:
        con.close()

    pipeline_status = integration["coverage_status"]

    report = {
        "project": "EuroGrid Intelligence",
        "layer": "Silver",
        "completed_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "duration_seconds": round(
            time.perf_counter() - start, 3
        ),
        "pipeline_status": pipeline_status,
        "steps": step_results,
        "totals": totals,
        "business_key_validation": business_keys,
        "integration_validation": integration,
        "datasets": reports,
    }

    temporary_file = REPORT_FILE.with_suffix(
        ".json.tmp"
    )

    temporary_file.write_text(
        json.dumps(report, indent=4),
        encoding="utf-8",
    )

    temporary_file.replace(REPORT_FILE)

    print("\n===== CONSOLIDATED SILVER SUMMARY =====")
    print(json.dumps(totals, indent=4))

    print("\n===== BUSINESS KEY VALIDATION =====")
    print(json.dumps(business_keys, indent=4))

    print("\n===== INTEGRATION VALIDATION =====")
    print(json.dumps(integration, indent=4))

    print(
        f"\nTotal execution time: "
        f"{report['duration_seconds']} seconds"
    )

    print(f"Report saved: {REPORT_FILE.name}")

    if pipeline_status == "PASSED":

        print(
            "\nSILVER PIPELINE COMPLETED SUCCESSFULLY"
        )

    else:

        print(
            "\nSILVER PIPELINE COMPLETED WITH "
            "INTEGRATION WARNINGS"
        )


if __name__ == "__main__":
    main()
