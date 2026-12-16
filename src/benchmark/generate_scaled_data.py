
import json
import shutil
import time
from pathlib import Path

import duckdb


# Project paths
ROOT = Path(__file__).resolve().parents[2]

SOURCE_FILE = ROOT / "data/gold/fact_generation.parquet"
BENCHMARK_DIR = ROOT / "data/benchmark"
REPORT_DIR = ROOT / "reports"

REPORT_FILE = REPORT_DIR / "benchmark_generation_report.json"

# Experimental configuration
SCALE_FACTORS = [1, 10, 100, 1000]
EXPECTED_BASE_ROWS = 24_386
THREADS = 4
MEMORY_LIMIT = "2GB"


def sql_path(path):
    """Safely represent a filesystem path in SQL."""
    return "'" + path.as_posix().replace("'", "''") + "'"


def generate_dataset(con, scale, base_rows):
    """Generate and validate one synthetic workload."""

    output_file = (
        BENCHMARK_DIR / f"generation_{scale}x.parquet"
    )

    temporary_file = (
        BENCHMARK_DIR / f"generation_{scale}x.tmp.parquet"
    )

    expected_rows = base_rows * scale

    print("\n" + "=" * 65)
    print(f"GENERATING {scale:,}x WORKLOAD")
    print("=" * 65)
    print(f"Expected records: {expected_rows:,}")

    if temporary_file.exists():
        temporary_file.unlink()

    start = time.perf_counter()

    try:
        # Replicate original observations using CROSS JOIN.
        # replica_id distinguishes each synthetic copy.
        con.execute(
            f"""
            COPY (
                SELECT
                    g.*,
                    CAST(r.replica_id AS INTEGER) AS replica_id
                FROM read_parquet({sql_path(SOURCE_FILE)}) AS g
                CROSS JOIN range(0, {scale}) AS r(replica_id)
            )
            TO {sql_path(temporary_file)}
            (
                FORMAT PARQUET,
                COMPRESSION ZSTD,
                ROW_GROUP_SIZE 122880
            )
            """
        )

        generation_seconds = time.perf_counter() - start

        # Independently validate the generated Parquet file.
        actual_rows = con.execute(
            f"""
            SELECT COUNT(*)
            FROM read_parquet({sql_path(temporary_file)})
            """
        ).fetchone()[0]

        replica_counts = con.execute(
            f"""
            SELECT
                replica_id,
                COUNT(*) AS row_count
            FROM read_parquet({sql_path(temporary_file)})
            GROUP BY replica_id
            ORDER BY replica_id
            """
        ).fetchall()

        expected_replica_counts = [
            (replica_id, base_rows)
            for replica_id in range(scale)
        ]

        if actual_rows != expected_rows:
            raise ValueError(
                f"Expected {expected_rows:,} records, "
                f"but found {actual_rows:,}"
            )

        if replica_counts != expected_replica_counts:
            raise ValueError("Replica validation failed.")

        # Publish only after successful validation.
        temporary_file.replace(output_file)

    finally:
        if temporary_file.exists():
            temporary_file.unlink()

    file_size_bytes = output_file.stat().st_size
    file_size_mib = file_size_bytes / (1024 ** 2)

    result = {
        "scale_factor": scale,
        "expected_records": expected_rows,
        "actual_records": actual_rows,
        "replica_count": len(replica_counts),
        "file_name": output_file.name,
        "file_size_bytes": file_size_bytes,
        "file_size_mib": round(file_size_mib, 3),
        "generation_seconds": round(generation_seconds, 3),
        "compression": "ZSTD",
        "row_count_validation": "PASSED",
        "replica_validation": "PASSED",
        "status": "PASSED",
    }

    print(f"Actual records: {actual_rows:,}")
    print(f"Replicas verified: {len(replica_counts):,}")
    print(f"File size: {file_size_mib:,.3f} MiB")
    print(f"Generation time: {generation_seconds:.3f} seconds")
    print("Record count validation: PASSED")
    print("Replica validation: PASSED")

    return result


def main():
    print("=" * 65)
    print("EUROGRID INTELLIGENCE - BENCHMARK DATA GENERATION")
    print("=" * 65)

    if not SOURCE_FILE.exists():
        raise FileNotFoundError(
            f"Missing Gold source file: {SOURCE_FILE}"
        )

    BENCHMARK_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    free_bytes = shutil.disk_usage(BENCHMARK_DIR).free
    free_gib = free_bytes / (1024 ** 3)

    print(f"Available disk space: {free_gib:.2f} GiB")

    if free_gib < 10:
        raise RuntimeError(
            "Insufficient disk space for benchmark generation."
        )

    total_start = time.perf_counter()
    results = []

    with duckdb.connect() as con:

        con.execute(f"SET threads = {THREADS}")
        con.execute(f"SET memory_limit = '{MEMORY_LIMIT}'")

        con.execute(
            f"""
            SET temp_directory =
                {sql_path(BENCHMARK_DIR / "duckdb_temp")}
            """
        )

        con.execute("SET preserve_insertion_order = false")

        base_rows = con.execute(
            f"""
            SELECT COUNT(*)
            FROM read_parquet({sql_path(SOURCE_FILE)})
            """
        ).fetchone()[0]

        if base_rows != EXPECTED_BASE_ROWS:
            raise ValueError(
                f"Unexpected Gold source count: {base_rows:,}"
            )

        print(f"DuckDB version: {duckdb.__version__}")
        print(f"Base records: {base_rows:,}")
        print(f"Threads: {THREADS}")
        print(f"Memory limit: {MEMORY_LIMIT}")
        print(f"Scale factors: {SCALE_FACTORS}")

        for scale in SCALE_FACTORS:
            results.append(
                generate_dataset(con, scale, base_rows)
            )

    total_seconds = time.perf_counter() - total_start

    report = {
        "project": "EuroGrid Intelligence",
        "stage": "Synthetic benchmark data generation",
        "source": "data/gold/fact_generation.parquet",
        "base_records": base_rows,
        "generation_method": "Deterministic SQL CROSS JOIN",
        "synthetic_data": True,
        "duckdb_version": duckdb.__version__,
        "threads": THREADS,
        "memory_limit": MEMORY_LIMIT,
        "workloads": results,
        "total_generated_records": sum(
            item["actual_records"] for item in results
        ),
        "total_file_size_bytes": sum(
            item["file_size_bytes"] for item in results
        ),
        "total_execution_seconds": round(total_seconds, 3),
        "pipeline_status": "PASSED",
    }

    REPORT_FILE.write_text(
        json.dumps(report, indent=4),
        encoding="utf-8",
    )

    print("\n" + "=" * 65)
    print("BENCHMARK GENERATION SUMMARY")
    print("=" * 65)

    print(
        f"{'Scale':>8}"
        f"{'Records':>16}"
        f"{'Size (MiB)':>16}"
        f"{'Time (s)':>14}"
    )

    for item in results:
        print(
            f"{str(item['scale_factor']) + 'x':>8}"
            f"{item['actual_records']:>16,}"
            f"{item['file_size_mib']:>16.3f}"
            f"{item['generation_seconds']:>14.3f}"
        )

    print(
        f"\nTotal generated records: "
        f"{report['total_generated_records']:,}"
    )

    print(f"Total execution time: {total_seconds:.3f} seconds")
    print(f"Report saved: {REPORT_FILE.name}")

    print("\n" + "=" * 65)
    print("BENCHMARK DATA GENERATION COMPLETED SUCCESSFULLY")
    print("=" * 65)


if __name__ == "__main__":
    main()
