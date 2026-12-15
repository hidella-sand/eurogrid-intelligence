import json
import subprocess
import sys

from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter


# 1. Project configuration
ROOT = Path(__file__).resolve().parent

REPORT_DIR = ROOT / "reports"

REPORT_FILE = REPORT_DIR / "pipeline_run_report.json"


# 2. Pipeline execution order
STEPS = [

    (
        "Bronze and Silver processing",
        ["src/transformation/run_silver.py"],
    ),

    (
        "Gold dimension construction",
        ["src/warehouse/build_dimensions.py"],
    ),

    (
        "Gold fact construction",
        ["src/warehouse/build_facts.py"],
    ),

    (
        "Business KPI calculation",
        ["src/warehouse/build_kpis.py"],
    ),

    (
        "KPI anomaly investigation",
        ["src/warehouse/audit_kpis.py"],
    ),

    (
        "Persistent DuckDB warehouse",
        ["src/warehouse/build_warehouse.py"],
    ),

    (
        "Independent warehouse testing",
        ["-m", "pytest", "tests/test_warehouse.py", "-v"],
    ),

]


# 3. Timestamp utility
def utc_now():

    return datetime.now(timezone.utc).isoformat()


# 4. Execute an individual pipeline step
def run_step(number, name, arguments):

    print("\n" + "=" * 70, flush=True)

    print(
        f"STEP {number}/{len(STEPS)}: {name}",
        flush=True,
    )

    print("=" * 70, flush=True)

    start_time = perf_counter()

    started_at = utc_now()

    # Use the same Python environment as the orchestrator.
    command = [
        sys.executable,
        "-u",
        *arguments,
    ]

    result = subprocess.run(
        command,
        cwd=ROOT,
        check=False,
    )

    elapsed = round(
        perf_counter() - start_time,
        3,
    )

    status = (
        "PASSED"
        if result.returncode == 0
        else "FAILED"
    )

    print(f"\nStep status: {status}", flush=True)

    print(
        f"Execution time: {elapsed:.3f} seconds",
        flush=True,
    )

    return {
        "step_number": number,
        "step_name": name,
        "command": ["python", *arguments],
        "started_at_utc": started_at,
        "completed_at_utc": utc_now(),
        "execution_seconds": elapsed,
        "exit_code": result.returncode,
        "status": status,
    }


# 5. Save the consolidated execution report
def save_report(report):

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_file = REPORT_FILE.with_suffix(
        ".json.tmp"
    )

    temporary_file.write_text(
        json.dumps(report, indent=4),
        encoding="utf-8",
    )

    temporary_file.replace(REPORT_FILE)


# 6. Main pipeline orchestration
def main():

    start_time = perf_counter()

    started_at = utc_now()

    results = []

    pipeline_status = "FAILED"

    error_message = None

    print("=" * 70, flush=True)

    print(
        "EUROGRID INTELLIGENCE - END-TO-END PIPELINE",
        flush=True,
    )

    print("=" * 70, flush=True)

    print(f"Project root: {ROOT}", flush=True)

    print(
        f"Planned execution steps: {len(STEPS)}",
        flush=True,
    )

    # Remove the previous execution report so that
    # an old successful report cannot be mistaken
    # for the result of the current run.
    REPORT_FILE.unlink(missing_ok=True)

    try:

        for number, (name, arguments) in enumerate(
            STEPS,
            start=1,
        ):

            result = run_step(
                number,
                name,
                arguments,
            )

            results.append(result)

            # Fail-fast execution
            if result["exit_code"] != 0:

                raise RuntimeError(
                    f"Pipeline failed at step "
                    f"{number}: {name}. "
                    f"Exit code: {result['exit_code']}"
                )

        pipeline_status = "PASSED"

    except KeyboardInterrupt:

        error_message = "Pipeline interrupted by user"

    except Exception as error:

        error_message = str(error)

    # 7. Build the consolidated execution summary
    execution_seconds = round(
        perf_counter() - start_time,
        3,
    )

    passed_steps = sum(
        item["status"] == "PASSED"
        for item in results
    )

    failed_steps = sum(
        item["status"] == "FAILED"
        for item in results
    )

    report = {
        "project": "EuroGrid Intelligence",
        "pipeline": "Bronze-Silver-Gold",
        "started_at_utc": started_at,
        "completed_at_utc": utc_now(),
        "total_steps": len(STEPS),
        "completed_steps": len(results),
        "passed_steps": passed_steps,
        "failed_steps": failed_steps,
        "unfinished_steps": len(STEPS) - len(results),
        "total_execution_seconds": execution_seconds,
        "pipeline_status": pipeline_status,
        "error_message": error_message,
        "steps": results,
    }

    save_report(report)

    # 8. Display the final execution summary
    print("\n" + "=" * 70)

    print("END-TO-END PIPELINE SUMMARY")

    print("=" * 70)

    for result in results:

        print(
            f"{result['step_number']}. "
            f"{result['step_name']}: "
            f"{result['status']} "
            f"({result['execution_seconds']:.3f}s)"
        )

    print(f"\nTotal steps: {len(STEPS)}")

    print(f"Passed steps: {passed_steps}")

    print(f"Failed steps: {failed_steps}")

    print(
        f"Unfinished steps: "
        f"{len(STEPS) - len(results)}"
    )

    print(
        f"Total execution time: "
        f"{execution_seconds:.3f} seconds"
    )

    print(f"Pipeline status: {pipeline_status}")

    print(f"Report saved: {REPORT_FILE.name}")

    if pipeline_status == "PASSED":

        print(
            "\nEND-TO-END PIPELINE "
            "COMPLETED SUCCESSFULLY"
        )

        return 0

    print(f"\nError: {error_message}")

    print("END-TO-END PIPELINE FAILED")

    return 1


if __name__ == "__main__":

    sys.exit(main())
