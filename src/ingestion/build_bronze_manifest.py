import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]
BRONZE_DIR = ROOT / "data" / "bronze"
MANIFEST_FILE = BRONZE_DIR / "ingestion_manifest.json"


# 2. Source dataset definitions
DATASETS = [
    {
        "name": "ember_electricity",
        "provider": "Ember",
        "filename": "ember_electricity_yearly.csv",
        "format": "CSV",
        "acquisition_method": "Manual CSV download",
        "source_url": (
            "https://ember-energy.org/data/"
            "yearly-electricity-data/"
        ),
        "required_fields": [
            "Area",
            "ISO 3 code",
            "Year",
            "Area type",
            "Electricity source",
            "Is aggregated source",
            "Generation (TWh)",
            "Emissions (MtCO2e)",
            "Emissions intensity (gCO2e/kWh)",
            "Share of generation (%)",
        ],
    },
    {
        "name": "world_bank_population",
        "provider": "World Bank",
        "filename": "world_bank_population.json",
        "format": "JSON",
        "acquisition_method": "REST API",
        "source_url": (
            "https://api.worldbank.org/v2/country/all/"
            "indicator/SP.POP.TOTL"
        ),
        "required_fields": [
            "countryiso3code",
            "date",
            "value",
            "indicator",
            "country",
        ],
    },
    {
        "name": "world_bank_countries",
        "provider": "World Bank",
        "filename": "world_bank_countries.json",
        "format": "JSON",
        "acquisition_method": "REST API",
        "source_url": (
            "https://api.worldbank.org/v2/country"
        ),
        "required_fields": [
            "id",
            "name",
            "iso2Code",
            "region",
            "incomeLevel",
            "capitalCity",
        ],
    },
]


# 3. Generate SHA-256 checksum
def calculate_checksum(path):
    with path.open("rb") as file:
        return hashlib.file_digest(
            file, "sha256"
        ).hexdigest()


# 4. Validate CSV datasets
def validate_csv(path, required_fields):

    df = pd.read_csv(path)

    missing_fields = (
        set(required_fields) - set(df.columns)
    )

    if missing_fields:
        raise ValueError(
            f"Missing required columns in {path.name}: "
            f"{sorted(missing_fields)}"
        )

    if df.empty:
        raise ValueError(
            f"Empty dataset: {path.name}"
        )

    return len(df), len(df.columns), {}


# 5. Validate World Bank JSON datasets
def validate_json(path, required_fields):

    with path.open(encoding="utf-8") as file:
        payload = json.load(file)

    if (
        not isinstance(payload, list)
        or len(payload) != 2
        or not isinstance(payload[0], dict)
        or not isinstance(payload[1], list)
    ):
        raise ValueError(
            f"Invalid JSON structure: {path.name}"
        )

    metadata, records = payload

    if not records:
        raise ValueError(
            f"No records in {path.name}"
        )

    if int(metadata["pages"]) != 1:
        raise ValueError(
            f"Incomplete pagination: {path.name}"
        )

    if len(records) != int(metadata["total"]):
        raise ValueError(
            f"Record count mismatch: {path.name}"
        )

    for index, record in enumerate(records):

        if not isinstance(record, dict):
            raise ValueError(
                f"Invalid record at index {index}"
            )

        missing_fields = (
            set(required_fields) - set(record)
        )

        if missing_fields:
            raise ValueError(
                f"Missing fields in {path.name}, "
                f"record {index}: {missing_fields}"
            )

    columns = len(
        pd.json_normalize(records).columns
    )

    return len(records), columns, metadata


# 6. Inspect an individual dataset
def inspect_dataset(dataset):

    path = BRONZE_DIR / dataset["filename"]

    if not path.is_file():
        raise FileNotFoundError(
            f"Source file not found: {path}"
        )

    checksum = calculate_checksum(path)

    if dataset["format"] == "CSV":
        rows, columns, metadata = validate_csv(
            path,
            dataset["required_fields"]
        )

    elif dataset["format"] == "JSON":
        rows, columns, metadata = validate_json(
            path,
            dataset["required_fields"]
        )

    else:
        raise ValueError("Unsupported file format")

    if checksum != calculate_checksum(path):
        raise RuntimeError(
            f"File changed during validation: {path.name}"
        )

    return {
        "dataset": dataset["name"],
        "provider": dataset["provider"],
        "source_url": dataset["source_url"],
        "acquisition_method": (
            dataset["acquisition_method"]
        ),
        "filename": dataset["filename"],
        "format": dataset["format"],
        "record_count": rows,
        "column_count": columns,
        "file_size_bytes": path.stat().st_size,
        "sha256": checksum,
        "source_metadata": metadata,
        "validation_status": "PASSED",
    }


# 7. Build the Bronze manifest
def main():

    print("=" * 65)
    print("EUROGRID INTELLIGENCE - BRONZE VALIDATION")
    print("=" * 65)

    results = []

    for dataset in DATASETS:

        print(f"\nValidating: {dataset['filename']}")

        result = inspect_dataset(dataset)
        results.append(result)

        print(f"Provider: {result['provider']}")
        print(f"Records: {result['record_count']:,}")
        print(f"Columns: {result['column_count']}")
        print(
            f"File size: "
            f"{result['file_size_bytes']:,} bytes"
        )
        print(f"SHA-256: {result['sha256']}")
        print("Validation: PASSED")

    total_records = sum(
        item["record_count"] for item in results
    )

    total_bytes = sum(
        item["file_size_bytes"] for item in results
    )

    manifest = {
        "project": "EuroGrid Intelligence",
        "layer": "Bronze",
        "verified_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "dataset_count": len(results),
        "total_records": total_records,
        "total_bytes": total_bytes,
        "validation_status": "PASSED",
        "datasets": results,
    }

    # Write manifest only after all checks pass
    temporary_file = MANIFEST_FILE.with_suffix(
        ".json.tmp"
    )

    temporary_file.write_text(
        json.dumps(manifest, indent=4),
        encoding="utf-8"
    )

    temporary_file.replace(MANIFEST_FILE)

    print("\n" + "=" * 65)
    print("BRONZE VALIDATION SUMMARY")
    print("=" * 65)

    print(f"Datasets validated: {len(results)}")
    print(f"Total raw records: {total_records:,}")
    print(f"Total raw bytes: {total_bytes:,}")
    print(f"Manifest saved: {MANIFEST_FILE}")

    print("\nBRONZE VALIDATION COMPLETED SUCCESSFULLY")


if __name__ == "__main__":
    main()
