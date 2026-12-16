
import csv
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports"

REL_TOL = 1e-8
ABS_TOL = 1e-6
SCALES = {1, 10, 100, 1000}


def load_report(filename):
    with (REPORTS / filename).open(
        encoding="utf-8-sig"
    ) as file:
        return json.load(file)


def index_results(workload):
    results = {}

    for row in workload["query_results"]:
        year, source, count, generation, emissions = row

        key = (int(year), source)

        if key in results:
            raise ValueError(f"Duplicate result key: {key}")

        results[key] = (
            int(count),
            generation,
            emissions,
        )

    return results


def numbers_equal(a, b):
    if a is None or b is None:
        return a is None and b is None

    return math.isclose(
        float(a),
        float(b),
        rel_tol=REL_TOL,
        abs_tol=ABS_TOL,
    )


def main():
    print("=" * 65)
    print("EUROGRID - CROSS-ENGINE BENCHMARK VALIDATION")
    print("=" * 65)

    duck = load_report("benchmark_duckdb.json")
    spark = load_report("benchmark_spark.json")

    duck_workloads = {
        w["scale_factor"]: w for w in duck["workloads"]
    }

    spark_workloads = {
        w["scale_factor"]: w for w in spark["workloads"]
    }

    if set(duck_workloads) != SCALES:
        raise ValueError("Unexpected DuckDB workloads")

    if set(spark_workloads) != SCALES:
        raise ValueError("Unexpected Spark workloads")

    comparison = []

    for scale in sorted(SCALES):
        d = duck_workloads[scale]
        s = spark_workloads[scale]

        if d["status"] != "PASSED" or s["status"] != "PASSED":
            raise ValueError(f"Unsuccessful workload: {scale}x")

        if d["input_records"] != s["input_records"]:
            raise ValueError(f"Input mismatch: {scale}x")

        d_rows = index_results(d)
        s_rows = index_results(s)

        keys_match = set(d_rows) == set(s_rows)

        count_mismatches = 0
        generation_mismatches = 0
        emissions_mismatches = 0

        common_keys = set(d_rows) & set(s_rows)

        for key in common_keys:
            d_count, d_gen, d_em = d_rows[key]
            s_count, s_gen, s_em = s_rows[key]

            if d_count != s_count:
                count_mismatches += 1

            if not numbers_equal(d_gen, s_gen):
                generation_mismatches += 1

            if not numbers_equal(d_em, s_em):
                emissions_mismatches += 1

        passed = (
            keys_match
            and count_mismatches == 0
            and generation_mismatches == 0
            and emissions_mismatches == 0
        )

        speedup = (
            s["median_seconds"] / d["median_seconds"]
        )

        result = {
            "scale_factor": scale,
            "input_records": d["input_records"],
            "duckdb_median_seconds": d["median_seconds"],
            "spark_median_seconds": s["median_seconds"],
            "duckdb_rows_per_second": (
                d["throughput_rows_per_second"]
            ),
            "spark_rows_per_second": (
                s["throughput_rows_per_second"]
            ),
            "duckdb_speedup": round(speedup, 4),
            "duckdb_result_groups": len(d_rows),
            "spark_result_groups": len(s_rows),
            "matched_result_groups": len(common_keys),
            "grouping_keys_match": keys_match,
            "count_mismatches": count_mismatches,
            "generation_mismatches": generation_mismatches,
            "emissions_mismatches": emissions_mismatches,
            "validation_status": (
                "PASSED" if passed else "FAILED"
            ),
        }

        comparison.append(result)

        print(f"\n===== {scale:,}x WORKLOAD =====")
        print(f"Input records: {d['input_records']:,}")
        print(f"Matched groups: {len(common_keys):,}")
        print(f"Grouping keys match: {keys_match}")
        print(f"Count mismatches: {count_mismatches}")
        print(f"Generation mismatches: {generation_mismatches}")
        print(f"Emissions mismatches: {emissions_mismatches}")
        print(f"DuckDB speedup: {speedup:.2f}x")
        print(f"Validation: {result['validation_status']}")

    all_passed = all(
        r["validation_status"] == "PASSED"
        for r in comparison
    )

    report = {
        "project": "EuroGrid Intelligence",
        "stage": "Cross-engine benchmark comparison",
        "relative_tolerance": REL_TOL,
        "absolute_tolerance": ABS_TOL,
        "synthetic_data": True,
        "workloads": comparison,
        "pipeline_status": (
            "PASSED" if all_passed else "FAILED"
        ),
    }

    json_path = REPORTS / "benchmark_comparison.json"
    csv_path = REPORTS / "benchmark_comparison.csv"

    with json_path.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2)

    with csv_path.open(
        "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(comparison[0]),
        )
        writer.writeheader()
        writer.writerows(comparison)

    print("\n===== FINAL VALIDATION =====")
    print(f"Workloads compared: {len(comparison)}")
    print(f"JSON report: {json_path.name}")
    print(f"CSV report: {csv_path.name}")
    print(f"Pipeline status: {report['pipeline_status']}")

    if not all_passed:
        raise SystemExit(1)

    print("\nCROSS-ENGINE VALIDATION COMPLETED SUCCESSFULLY")


if __name__ == "__main__":
    main()
