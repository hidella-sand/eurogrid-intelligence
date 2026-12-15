import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import duckdb


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]

GOLD_DIR = ROOT / "data/gold"
REPORT_DIR = ROOT / "reports"

SCHEMA_FILE = ROOT / "sql/warehouse_schema.sql"

DATABASE_FILE = GOLD_DIR / "eurogrid.duckdb"

REPORT_FILE = REPORT_DIR / "warehouse_build_report.json"


# 2. Table loading order
# Dimensions must exist before dependent facts.

TABLES = [
    "dim_country",
    "dim_year",
    "dim_energy_source",
    "fact_generation",
    "fact_population",
    "agg_country_year_kpis",
]


# 3. Utility functions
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


# 4. Read expected counts from validated reports
def get_expected_counts():

    dimensions = read_report(
        "dimensions_quality_report.json"
    )

    facts = read_report(
        "facts_quality_report.json"
    )

    kpis = read_report(
        "kpis_quality_report.json"
    )

    counts = {}

    for name, result in dimensions["dimensions"].items():

        counts[name] = result["row_count"]

    for name, result in facts["facts"].items():

        counts[name] = result["row_count"]

    counts["agg_country_year_kpis"] = (
        kpis["output"]["row_count"]
    )

    return counts


# 5. Verify required source files
def verify_inputs():

    if not SCHEMA_FILE.is_file():

        raise FileNotFoundError(
            f"Missing warehouse schema: {SCHEMA_FILE}"
        )

    for table in TABLES:

        path = GOLD_DIR / f"{table}.parquet"

        if not path.is_file():

            raise FileNotFoundError(
                f"Missing Gold dataset: {path}"
            )

    print("All required Gold inputs exist.")


# 6. Create the relational database schema
def create_schema(con):

    schema_sql = SCHEMA_FILE.read_text(
        encoding="utf-8"
    )

    con.execute(schema_sql).fetchall()

    print("Warehouse SQL schema created.")


# 7. Load validated Parquet datasets
def load_tables(con, expected_counts):

    results = {}

    for table in TABLES:

        path = GOLD_DIR / f"{table}.parquet"

        input_count = scalar(
            con,
            "SELECT COUNT(*) FROM read_parquet(?)",
            [str(path)],
        )

        expected_count = expected_counts[table]

        if input_count != expected_count:

            raise RuntimeError(
                f"Unexpected input count: {table}"
            )

        # Match columns by name rather than position.
        con.execute(
            f"""
            INSERT INTO {table} BY NAME

            SELECT *
            FROM read_parquet(?)
            """,
            [str(path)],
        ).fetchall()

        output_count = scalar(
            con,
            f"SELECT COUNT(*) FROM {table}"
        )

        if output_count != expected_count:

            raise RuntimeError(
                f"Warehouse count mismatch: {table}"
            )

        results[table] = {
            "expected_records": expected_count,
            "parquet_records": input_count,
            "warehouse_records": output_count,
            "reconciliation_status": "PASSED",
        }

        print(
            f"Loaded: {table} "
            f"({output_count:,} records)"
        )

    return results


# 8. Verify complete data equality
def validate_data_equality(con, table):

    path = GOLD_DIR / f"{table}.parquet"

    # Explicitly obtain the database column order.
    columns = con.execute(
        f"PRAGMA table_info('{table}')"
    ).fetchall()

    column_sql = ", ".join(
        f'"{column[1]}"'
        for column in columns
    )

    # Rows present in the database
    # but not in the original Parquet file.
    database_only = scalar(
        con,
        f"""
        SELECT COUNT(*)

        FROM (

            SELECT {column_sql}
            FROM {table}

            EXCEPT ALL

            SELECT {column_sql}
            FROM read_parquet(?)

        ) AS differences
        """,
        [str(path)],
    )

    # Rows present in the Parquet file
    # but not in the database.
    parquet_only = scalar(
        con,
        f"""
        SELECT COUNT(*)

        FROM (

            SELECT {column_sql}
            FROM read_parquet(?)

            EXCEPT ALL

            SELECT {column_sql}
            FROM {table}

        ) AS differences
        """,
        [str(path)],
    )

    if database_only or parquet_only:

        raise RuntimeError(
            f"Data equality validation failed: {table}"
        )

    return {
        "database_only_records": database_only,
        "parquet_only_records": parquet_only,
        "validation_status": "PASSED",
    }


# 9. Inspect physical database constraints
def validate_constraints(con):

    constraints = con.execute("""
        SELECT
            table_name,
            constraint_type,
            COUNT(*) AS constraint_count

        FROM duckdb_constraints()

        WHERE schema_name = 'main'

        GROUP BY
            table_name,
            constraint_type

        ORDER BY
            table_name,
            constraint_type
    """).df()

    print(constraints.to_string(index=False))

    expected_primary_keys = {
        table: 1 for table in TABLES
    }

    expected_foreign_keys = {
        "dim_country": 0,
        "dim_year": 0,
        "dim_energy_source": 0,
        "fact_generation": 3,
        "fact_population": 2,
        "agg_country_year_kpis": 2,
    }

    results = {}

    for table in TABLES:

        primary_keys = scalar(
            con,
            """
            SELECT COUNT(*)

            FROM duckdb_constraints()

            WHERE schema_name = 'main'
              AND table_name = ?
              AND constraint_type = 'PRIMARY KEY'
            """,
            [table],
        )

        foreign_keys = scalar(
            con,
            """
            SELECT COUNT(*)

            FROM duckdb_constraints()

            WHERE schema_name = 'main'
              AND table_name = ?
              AND constraint_type = 'FOREIGN KEY'
            """,
            [table],
        )

        if primary_keys != expected_primary_keys[table]:

            raise RuntimeError(
                f"Primary key constraint mismatch: {table}"
            )

        if foreign_keys != expected_foreign_keys[table]:

            raise RuntimeError(
                f"Foreign key constraint mismatch: {table}"
            )

        results[table] = {
            "primary_key_constraints": primary_keys,
            "foreign_key_constraints": foreign_keys,
        }

    return results


# 10. Verify the persisted database
def verify_persistence(path, expected_counts):

    con = duckdb.connect(
        str(path),
        read_only=True,
    )

    try:

        actual_tables = {
            row[0]
            for row in con.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'main'
                  AND table_type = 'BASE TABLE'
            """).fetchall()
        }

        if actual_tables != set(TABLES):

            raise RuntimeError(
                "Persisted table inventory mismatch"
            )

        results = {}

        for table in TABLES:

            actual_count = scalar(
                con,
                f"SELECT COUNT(*) FROM {table}"
            )

            if actual_count != expected_counts[table]:

                raise RuntimeError(
                    f"Persisted count mismatch: {table}"
                )

            results[table] = actual_count

        return results

    finally:

        con.close()


# 11. Main warehouse construction workflow
def main():

    start_time = perf_counter()

    print("=" * 65)
    print("EUROGRID - PERSISTENT DUCKDB WAREHOUSE")
    print("=" * 65)

    GOLD_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    REPORT_FILE.unlink(missing_ok=True)

    verify_inputs()

    expected_counts = get_expected_counts()

    # Build in a temporary directory.
    # Preserve the previous warehouse if construction fails.

    with TemporaryDirectory(
        prefix="warehouse_build_",
        dir=GOLD_DIR,
    ) as temp_directory:

        temporary_database = (
            Path(temp_directory) / DATABASE_FILE.name
        )

        con = duckdb.connect(
            str(temporary_database)
        )

        try:

            con.execute(
                "BEGIN TRANSACTION"
            ).fetchall()

            try:

                print("\n===== SCHEMA CREATION =====")

                create_schema(con)

                print("\n===== TABLE LOADING =====")

                tables = load_tables(
                    con,
                    expected_counts,
                )

                print("\n===== DATA EQUALITY =====")

                for table in TABLES:

                    tables[table]["data_equality"] = (
                        validate_data_equality(con, table)
                    )

                    print(f"{table}: PASSED")

                print("\n===== CONSTRAINT VALIDATION =====")

                constraints = validate_constraints(con)

                con.execute("COMMIT").fetchall()

            except Exception:

                con.execute("ROLLBACK").fetchall()

                raise

            # Flush database changes before closing.
            con.execute("CHECKPOINT").fetchall()

        finally:

            con.close()

        print("\n===== PERSISTENCE VERIFICATION =====")

        persisted_counts = verify_persistence(
            temporary_database,
            expected_counts,
        )

        print("Database reopened successfully.")

        # Publish only after successful validation.
        temporary_database.replace(DATABASE_FILE)

    total_records = sum(
        persisted_counts.values()
    )

    execution_seconds = round(
        perf_counter() - start_time,
        3,
    )

    report = {

        "project": "EuroGrid Intelligence",

        "layer": "Gold",

        "stage": "Persistent analytical warehouse",

        "completed_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),

        "database_file": DATABASE_FILE.name,

        "database_size_bytes": (
            DATABASE_FILE.stat().st_size
        ),

        "duckdb_version": duckdb.__version__,

        "table_count": len(TABLES),

        "total_records": total_records,

        "tables": tables,

        "constraints": constraints,

        "primary_key_constraints": sum(
            item["primary_key_constraints"]
            for item in constraints.values()
        ),

        "foreign_key_constraints": sum(
            item["foreign_key_constraints"]
            for item in constraints.values()
        ),

        "persistence_validation": "PASSED",

        "execution_seconds": execution_seconds,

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

    print("\n===== WAREHOUSE BUILD REPORT =====")

    print(json.dumps(report, indent=4))

    print(f"\nDatabase: {DATABASE_FILE.name}")
    print(f"Report: {REPORT_FILE.name}")

    print(
        "\nPERSISTENT DUCKDB WAREHOUSE "
        "COMPLETED SUCCESSFULLY"
    )


if __name__ == "__main__":
    main()
