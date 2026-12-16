
import argparse
import json
import platform
import statistics
import time
from pathlib import Path


SCALE_FACTORS = [1, 10, 100, 1000]
BASE_RECORDS = 24_386

THREADS = 4
WARMUP_RUNS = 1
MEASURED_RUNS = 3

# Identical analytical workload for both engines.
QUERY = """
SELECT
    year,
    energy_source,
    COUNT(*) AS record_count,
    SUM(generation_twh) AS total_generation_twh,
    SUM(emissions_mtco2e) AS total_emissions_mtco2e
FROM benchmark_generation
GROUP BY year, energy_source
ORDER BY year, energy_source
"""


def parse_arguments():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--engine",
        choices=["duckdb", "spark"],
        required=True,
    )

    parser.add_argument(
        "--data-dir",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )

    return parser.parse_args()


def validate_result(rows, expected_records):
    """Ensure the aggregation accounts for every input row."""

    actual_records = sum(int(row[2]) for row in rows)

    if actual_records != expected_records:
        raise ValueError(
            f"Expected {expected_records:,} records, "
            f"but query processed {actual_records:,}"
        )

    if not rows:
        raise ValueError("Query returned no results.")

    return actual_records


def benchmark_workload(
    scale,
    source_file,
    prepare_data,
    execute_query,
):
    expected_records = BASE_RECORDS * scale

    print("\n" + "=" * 65)
    print(f"BENCHMARKING {scale:,}x WORKLOAD")
    print("=" * 65)
    print(f"Input records: {expected_records:,}")
    print(f"Input file: {source_file.name}")

    # Register the input before starting query measurements.
    prepare_data(source_file)

    # Warm-up allows runtime initialization and caching effects
    # to settle before the measured executions.
    for run in range(WARMUP_RUNS):
        rows = execute_query()

        validate_result(rows, expected_records)

        print(f"Warm-up {run + 1}: COMPLETED")

    timings = []

    for run in range(MEASURED_RUNS):

        start = time.perf_counter()

        # Fully materialize the query result.
        rows = execute_query()

        elapsed = time.perf_counter() - start

        # Validation is deliberately outside the timed interval.
        validate_result(rows, expected_records)

        timings.append(elapsed)

        print(
            f"Measured run {run + 1}: "
            f"{elapsed:.6f} seconds"
        )

    median_seconds = statistics.median(timings)
    mean_seconds = statistics.mean(timings)

    throughput = expected_records / median_seconds

    result = {
        "scale_factor": scale,
        "input_records": expected_records,
        "input_file_size_bytes": source_file.stat().st_size,
        "warmup_runs": WARMUP_RUNS,
        "measured_runs": MEASURED_RUNS,
        "execution_times_seconds": [
            round(value, 9) for value in timings
        ],
        "median_seconds": round(median_seconds, 9),
        "mean_seconds": round(mean_seconds, 9),
        "min_seconds": round(min(timings), 9),
        "max_seconds": round(max(timings), 9),
        "std_seconds": round(
            statistics.stdev(timings), 9
        ),
        "throughput_rows_per_second": round(throughput, 2),
        "result_groups": len(rows),
        "record_count_validation": "PASSED",
        "status": "PASSED",

        # Retain results for subsequent cross-engine validation.
        "query_results": [
            list(row) for row in rows
        ],
    }

    print(f"Median time: {median_seconds:.6f} seconds")
    print(f"Mean time: {mean_seconds:.6f} seconds")
    print(f"Throughput: {throughput:,.2f} rows/second")
    print(f"Result groups: {len(rows):,}")
    print("Record count validation: PASSED")

    return result


def main():
    args = parse_arguments()

    print("=" * 65)
    print("EUROGRID INTELLIGENCE - ENGINE BENCHMARK")
    print("=" * 65)
    print(f"Engine: {args.engine.upper()}")
    print(f"Operating system: {platform.platform()}")
    print(f"Python version: {platform.python_version()}")
    print(f"Warm-up runs: {WARMUP_RUNS}")
    print(f"Measured runs: {MEASURED_RUNS}")

    con = None
    spark = None

    try:

        if args.engine == "duckdb":

            import duckdb

            con = duckdb.connect()

            con.execute(f"SET threads = {THREADS}")
            con.execute("SET memory_limit = '2GB'")

            engine_version = duckdb.__version__

            configuration = {
                "threads": THREADS,
                "memory_limit": "2GB",
                "environment": "Native host",
            }

            def prepare_data(path):
                safe_path = path.as_posix().replace("'", "''")

                con.execute(
                    f"""
                    CREATE OR REPLACE VIEW
                        benchmark_generation AS
                    SELECT *
                    FROM read_parquet('{safe_path}')
                    """
                )

            def execute_query():
                return con.execute(QUERY).fetchall()

        else:

            from pyspark.sql import SparkSession

            spark = (
                SparkSession.builder
                .appName("EuroGrid-Engine-Benchmark")
                .getOrCreate()
            )

            spark.sparkContext.setLogLevel("ERROR")

            if spark.sparkContext.master != "local[4]":
                raise RuntimeError(
                    "Spark benchmark requires local[4]."
                )

            engine_version = spark.version

            configuration = {
                "master": spark.sparkContext.master,
                "default_parallelism": (
                    spark.sparkContext.defaultParallelism
                ),
                "shuffle_partitions": spark.conf.get(
                    "spark.sql.shuffle.partitions"
                ),
                "driver_memory": spark.sparkContext.getConf().get(
                    "spark.driver.memory", "unspecified"
                ),
                "environment": "Docker container",
            }

            def prepare_data(path):
                spark.catalog.clearCache()

                df = spark.read.parquet(str(path))

                df.createOrReplaceTempView(
                    "benchmark_generation"
                )

                print(f"Input partitions: {df.rdd.getNumPartitions()}")

            def execute_query():
                return [
                    tuple(row)
                    for row in spark.sql(QUERY).collect()
                ]

        print(f"Engine version: {engine_version}")
        print(f"Configuration: {configuration}")

        results = []

        for scale in SCALE_FACTORS:

            source_file = (
                args.data_dir / f"generation_{scale}x.parquet"
            )

            if not source_file.is_file():
                raise FileNotFoundError(source_file)

            result = benchmark_workload(
                scale,
                source_file,
                prepare_data,
                execute_query,
            )

            results.append(result)

        report = {
            "project": "EuroGrid Intelligence",
            "stage": "Analytical engine benchmark",
            "engine": args.engine,
            "engine_version": engine_version,
            "platform": platform.platform(),
            "python_version": platform.python_version(),
            "configuration": configuration,
            "synthetic_data": True,
            "query": QUERY.strip(),
            "workloads": results,
            "pipeline_status": "PASSED",
        }

        args.output.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        args.output.write_text(
            json.dumps(report, indent=4, allow_nan=False),
            encoding="utf-8",
        )

        print("\n" + "=" * 65)
        print(f"{args.engine.upper()} BENCHMARK SUMMARY")
        print("=" * 65)

        print(
            f"{'Scale':>8}"
            f"{'Records':>16}"
            f"{'Median (s)':>16}"
            f"{'Rows/s':>18}"
        )

        for item in results:

            scale_label = str(item["scale_factor"]) + "x"

            print(
                f"{scale_label:>8}"
                f"{item['input_records']:>16,}"
                f"{item['median_seconds']:>16.6f}"
                f"{item['throughput_rows_per_second']:>18,.2f}"
            )

        print(f"\nReport saved: {args.output.name}")

        print("\n" + "=" * 65)
        print("ENGINE BENCHMARK COMPLETED SUCCESSFULLY")
        print("=" * 65)

    finally:

        if con is not None:
            con.close()

        if spark is not None:
            spark.stop()


if __name__ == "__main__":
    main()
