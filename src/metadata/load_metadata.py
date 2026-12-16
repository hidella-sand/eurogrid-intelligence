
import csv
import hashlib
import io
import json
from pathlib import Path

from dotenv import dotenv_values
from pymongo import MongoClient


PROJECT_ROOT = Path(__file__).resolve().parents[2]

ENV_FILE = (
    PROJECT_ROOT
    / "infrastructure"
    / "mongodb"
    / ".env"
)

REPORTS_DIR = PROJECT_ROOT / "reports"

MANIFEST_FILE = (
    PROJECT_ROOT
    / "data"
    / "bronze"
    / "ingestion_manifest.json"
)

PIPELINE_FILE = REPORTS_DIR / "pipeline_run_report.json"

ANOMALIES_FILE = REPORTS_DIR / "kpi_share_anomalies.csv"

QUALITY_FILES = [
    "electricity_quality_report.json",
    "population_quality_report.json",
    "countries_quality_report.json",
    "silver_quality_report.json",
    "dimensions_quality_report.json",
    "facts_quality_report.json",
    "kpis_quality_report.json",
    "warehouse_build_report.json",
]


def load_inputs():
    paths = [
        MANIFEST_FILE,
        PIPELINE_FILE,
        ANOMALIES_FILE,
    ]

    paths.extend(
        REPORTS_DIR / name
        for name in QUALITY_FILES
    )

    missing = [
        str(path.relative_to(PROJECT_ROOT))
        for path in paths
        if not path.is_file()
    ]

    if missing:
        raise FileNotFoundError(
            f"Missing metadata files: {missing}"
        )

    contents = {
        path: path.read_bytes()
        for path in paths
    }

    return contents


def create_snapshot_id(contents):
    checksums = {
        path.relative_to(PROJECT_ROOT).as_posix():
        hashlib.sha256(content).hexdigest()
        for path, content in contents.items()
    }

    payload = json.dumps(
        checksums,
        sort_keys=True,
    ).encode("utf-8")

    return hashlib.sha256(payload).hexdigest()


def read_json(contents, path):
    return json.loads(
        contents[path].decode("utf-8-sig")
    )


def make_document(snapshot_id, path, key, data):
    return {
        "_id": f"{snapshot_id}:{key}",
        "project": "EuroGrid Intelligence",
        "snapshot_id": snapshot_id,
        "source_file": (
            path.relative_to(PROJECT_ROOT).as_posix()
        ),
        "data": data,
    }


def prepare_documents(contents, snapshot_id):
    documents = {
        "dataset_manifests": [],
        "data_quality_reports": [],
        "pipeline_runs": [],
        "kpi_anomalies": [],
    }

    # Bronze ingestion manifest

    manifest = read_json(
        contents,
        MANIFEST_FILE,
    )

    documents["dataset_manifests"].append(
        make_document(
            snapshot_id,
            MANIFEST_FILE,
            "bronze_manifest",
            manifest,
        )
    )

    # Individual data quality reports

    for filename in QUALITY_FILES:
        path = REPORTS_DIR / filename

        report = read_json(contents, path)

        documents["data_quality_reports"].append(
            make_document(
                snapshot_id,
                path,
                filename,
                report,
            )
        )

    # End-to-end pipeline execution report

    pipeline_report = read_json(
        contents,
        PIPELINE_FILE,
    )

    documents["pipeline_runs"].append(
        make_document(
            snapshot_id,
            PIPELINE_FILE,
            "pipeline_run",
            pipeline_report,
        )
    )

    # KPI anomaly records

    csv_text = contents[ANOMALIES_FILE].decode(
        "utf-8-sig"
    )

    reader = csv.DictReader(
        io.StringIO(csv_text)
    )

    required_columns = {
        "iso3_code",
        "year",
        "anomaly_class",
    }

    if not required_columns.issubset(
        reader.fieldnames or []
    ):
        raise RuntimeError(
            "Missing required anomaly columns."
        )

    for row_number, row in enumerate(
        reader,
        start=1,
    ):
        row["year"] = int(row["year"])

        documents["kpi_anomalies"].append(
            make_document(
                snapshot_id,
                ANOMALIES_FILE,
                f"anomaly:{row_number}",
                row,
            )
        )

    return documents


def write_collection(collection, documents):
    inserted = 0
    existing = 0

    for document in documents:
        result = collection.replace_one(
            {"_id": document["_id"]},
            document,
            upsert=True,
        )

        if result.upserted_id is not None:
            inserted += 1
        else:
            existing += result.matched_count

    return inserted, existing


def verify_collection(
    collection,
    documents,
    snapshot_id,
):
    expected_count = len(documents)

    actual_count = collection.count_documents(
        {"snapshot_id": snapshot_id}
    )

    if actual_count != expected_count:
        raise RuntimeError(
            f"{collection.name}: expected "
            f"{expected_count}, found {actual_count}"
        )

    for document in documents:
        stored = collection.find_one(
            {"_id": document["_id"]}
        )

        if stored != document:
            raise RuntimeError(
                f"Document verification failed: "
                f"{document['_id']}"
            )

    return actual_count


def main():
    print("=" * 60)
    print("EUROGRID - MONGODB METADATA PIPELINE")
    print("=" * 60)

    config = dotenv_values(ENV_FILE)

    required_keys = [
        "MONGO_APP_USERNAME",
        "MONGO_APP_PASSWORD",
        "MONGO_DATABASE",
    ]

    for key in required_keys:
        if not config.get(key):
            raise RuntimeError(
                f"Missing configuration: {key}"
            )

    print("\n===== SOURCE VALIDATION =====")

    contents = load_inputs()

    snapshot_id = create_snapshot_id(
        contents
    )

    documents = prepare_documents(
        contents,
        snapshot_id,
    )

    print(f"Metadata source files: {len(contents)}")
    print(f"Snapshot ID: {snapshot_id}")

    database_name = config["MONGO_DATABASE"]

    with MongoClient(
        host="127.0.0.1",
        port=27017,
        username=config["MONGO_APP_USERNAME"],
        password=config["MONGO_APP_PASSWORD"],
        authSource=database_name,
        serverSelectionTimeoutMS=5000,
    ) as client:

        client.admin.command("ping")

        database = client[database_name]

        print("\n===== DATABASE CONNECTION =====")
        print(f"Database: {database_name}")
        print("Authentication: PASSED")

        print("\n===== DOCUMENT INGESTION =====")

        total_inserted = 0
        total_existing = 0

        for name, items in documents.items():
            collection = database[name]

            collection.create_index("snapshot_id")

            inserted, existing = write_collection(
                collection,
                items,
            )

            total_inserted += inserted
            total_existing += existing

            print(f"\nCollection: {name}")
            print(f"New documents: {inserted}")
            print(f"Existing documents: {existing}")

        print("\n===== INDEPENDENT VERIFICATION =====")

        total_verified = 0

        for name, items in documents.items():
            count = verify_collection(
                database[name],
                items,
                snapshot_id,
            )

            total_verified += count

            print(f"{name}: {count} documents - PASSED")

        print("\n===== KPI ANOMALY CLASSIFICATION =====")

        anomaly_summary = database.kpi_anomalies.aggregate([
            {
                "$match": {
                    "snapshot_id": snapshot_id,
                }
            },
            {
                "$group": {
                    "_id": "$data.anomaly_class",
                    "count": {"$sum": 1},
                }
            },
            {
                "$sort": {
                    "count": -1,
                }
            },
        ])

        for item in anomaly_summary:
            print(
                f"{item['_id']}: "
                f"{item['count']}"
            )

        print("\n===== METADATA PIPELINE SUMMARY =====")

        print(f"Collections: {len(documents)}")
        print(f"Source files: {len(contents)}")
        print(f"Documents inserted: {total_inserted}")
        print(f"Existing documents: {total_existing}")
        print(f"Documents verified: {total_verified}")
        print("Data verification: PASSED")
        print("Pipeline status: PASSED")

    print("\n" + "=" * 60)
    print("MONGODB METADATA PIPELINE COMPLETED SUCCESSFULLY")
    print("=" * 60)


if __name__ == "__main__":
    main()
