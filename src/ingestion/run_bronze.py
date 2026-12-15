import argparse
import json
import subprocess
import sys
from pathlib import Path

from build_bronze_manifest import (
    DATASETS,
    calculate_checksum,
    main as build_manifest,
)


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]
BRONZE_DIR = ROOT / "data" / "bronze"
BASELINE_FILE = ROOT / "config" / "bronze_baseline.json"

INGESTION_DIR = ROOT / "src" / "ingestion"

API_SCRIPTS = {
    "world_bank_population.json": "fetch_population.py",
    "world_bank_countries.json": "fetch_countries.py",
}


# 2. Load the original source baseline
def load_baseline():

    if not BASELINE_FILE.is_file():
        raise FileNotFoundError(
            "Bronze baseline file is missing."
        )

    with BASELINE_FILE.open(encoding="utf-8") as file:
        baseline = json.load(file)

    if baseline["validation_status"] != "PASSED":
        raise ValueError("Baseline is not validated")

    datasets = baseline["datasets"]

    expected_files = {
        item["filename"] for item in DATASETS
    }

    baseline_files = {
        item["filename"] for item in datasets
    }

    if (
        baseline_files != expected_files
        or len(datasets) != len(expected_files)
    ):
        raise ValueError("Unexpected baseline inventory")

    return {
        item["filename"]: item
        for item in datasets
    }


# 3. Acquire missing source files when requested
def ensure_source(filename, fetch_missing):

    path = BRONZE_DIR / filename

    if path.is_file():
        print(f"Existing source: {filename}")
        return path

    if filename not in API_SCRIPTS:
        raise FileNotFoundError(
            f"{filename} is missing. "
            "Download or restore the original Ember CSV."
        )

    if not fetch_missing:
        raise FileNotFoundError(
            f"{filename} is missing. "
            "Restore the original snapshot or run "
            "with --fetch-missing."
        )

    script = INGESTION_DIR / API_SCRIPTS[filename]

    print(f"Fetching missing source: {filename}")

    subprocess.run(
        [sys.executable, str(script)],
        cwd=ROOT,
        check=True
    )

    if not path.is_file():
        raise FileNotFoundError(
            f"Acquisition did not create {filename}"
        )

    return path


# 4. Verify source integrity
def verify_integrity(path, expected_checksum):

    actual_checksum = calculate_checksum(path)

    if actual_checksum != expected_checksum:
        raise ValueError(
            f"Checksum mismatch: {path.name}\n"
            f"Expected: {expected_checksum}\n"
            f"Actual:   {actual_checksum}\n"
            "Source content differs from the original "
            "validated snapshot. Restore the original "
            "file or review the new source version."
        )

    print(f"Checksum verified: {path.name}")


# 5. Main orchestration workflow
def main():

    parser = argparse.ArgumentParser(
        description="EuroGrid Bronze ingestion pipeline"
    )

    parser.add_argument(
        "--fetch-missing",
        action="store_true",
        help="Acquire missing World Bank API datasets"
    )

    args = parser.parse_args()

    print("=" * 65)
    print("EUROGRID INTELLIGENCE - BRONZE PIPELINE")
    print("=" * 65)

    baseline = load_baseline()

    print("\n===== SOURCE AVAILABILITY AND INTEGRITY =====")

    for dataset in DATASETS:

        filename = dataset["filename"]

        path = ensure_source(
            filename,
            args.fetch_missing
        )

        verify_integrity(
            path,
            baseline[filename]["sha256"]
        )

    print("\nAll source checksums match the baseline.")

    print("\n===== STRUCTURAL VALIDATION =====")

    build_manifest()

    # Verify sources again before declaring success
    for dataset in DATASETS:
        filename = dataset["filename"]

        verify_integrity(
            BRONZE_DIR / filename,
            baseline[filename]["sha256"]
        )

    print("\n" + "=" * 65)
    print("BRONZE PIPELINE COMPLETED SUCCESSFULLY")
    print("=" * 65)


if __name__ == "__main__":
    main()
