
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[2]

REPORT_PATH = ROOT / "reports" / "benchmark_comparison.json"
OUTPUT_DIR = ROOT / "reports" / "figures"

DUCKDB_COLOR = "#E8B923"
SPARK_COLOR = "#E76F51"


def load_results():
    with REPORT_PATH.open(encoding="utf-8") as file:
        report = json.load(file)

    if report["pipeline_status"] != "PASSED":
        raise RuntimeError("Benchmark validation failed")

    return sorted(
        report["workloads"],
        key=lambda row: row["scale_factor"],
    )


def save_figure(fig, filename):
    path = OUTPUT_DIR / filename

    fig.tight_layout()
    fig.savefig(path, dpi=300, bbox_inches="tight")
    plt.close(fig)

    print(f"Generated: {filename}")


def main():
    print("=" * 60)
    print("EUROGRID - BENCHMARK VISUALISATION")
    print("=" * 60)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    results = load_results()

    scales = [
        f"{r['scale_factor']:,}x"
        for r in results
    ]

    duck_times = [
        r["duckdb_median_seconds"]
        for r in results
    ]

    spark_times = [
        r["spark_median_seconds"]
        for r in results
    ]

    duck_throughput = [
        r["duckdb_rows_per_second"] / 1_000_000
        for r in results
    ]

    spark_throughput = [
        r["spark_rows_per_second"] / 1_000_000
        for r in results
    ]

    speedups = [
        r["duckdb_speedup"]
        for r in results
    ]

    plt.style.use("seaborn-v0_8-whitegrid")

    # Figure 1: Query execution time

    fig, ax = plt.subplots(figsize=(10, 6))

    ax.plot(
        scales,
        duck_times,
        marker="o",
        linewidth=2.5,
        color=DUCKDB_COLOR,
        label="DuckDB",
    )

    ax.plot(
        scales,
        spark_times,
        marker="o",
        linewidth=2.5,
        color=SPARK_COLOR,
        label="Apache Spark",
    )

    ax.set_title(
        "DuckDB vs Apache Spark: Query Execution Time",
        fontsize=15,
        fontweight="bold",
    )

    ax.set_xlabel("Synthetic workload scale")
    ax.set_ylabel("Median execution time (seconds)")
    ax.set_yscale("log")
    ax.legend()

    save_figure(fig, "benchmark_execution_time.png")

    # Figure 2: Processing throughput

    fig, ax = plt.subplots(figsize=(10, 6))

    ax.plot(
        scales,
        duck_throughput,
        marker="o",
        linewidth=2.5,
        color=DUCKDB_COLOR,
        label="DuckDB",
    )

    ax.plot(
        scales,
        spark_throughput,
        marker="o",
        linewidth=2.5,
        color=SPARK_COLOR,
        label="Apache Spark",
    )

    ax.set_title(
        "DuckDB vs Apache Spark: Processing Throughput",
        fontsize=15,
        fontweight="bold",
    )

    ax.set_xlabel("Synthetic workload scale")
    ax.set_ylabel("Million input rows per second")
    ax.legend()

    save_figure(fig, "benchmark_throughput.png")

    # Figure 3: Relative speedup

    fig, ax = plt.subplots(figsize=(10, 6))

    bars = ax.bar(
        scales,
        speedups,
        color="#2563EB",
        width=0.55,
    )

    ax.bar_label(
        bars,
        labels=[f"{v:.2f}x" for v in speedups],
        padding=5,
        fontsize=11,
    )

    ax.set_title(
        "DuckDB Relative Speedup over Apache Spark",
        fontsize=15,
        fontweight="bold",
    )

    ax.set_xlabel("Synthetic workload scale")
    ax.set_ylabel("Relative speedup (times)")
    ax.set_ylim(0, max(speedups) * 1.2)
    ax.axhline(1, color="gray", linestyle="--")

    save_figure(fig, "benchmark_speedup.png")

    print("\nFigures generated: 3")
    print("Resolution: 300 DPI")
    print("Source validation: PASSED")
    print("BENCHMARK VISUALISATION COMPLETED SUCCESSFULLY")


if __name__ == "__main__":
    main()
