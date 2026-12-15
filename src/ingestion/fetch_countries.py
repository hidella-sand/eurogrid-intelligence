import json
from pathlib import Path

import requests


# 1. Define project paths
ROOT = Path(__file__).resolve().parents[2]
BRONZE_DIR = ROOT / "data" / "bronze"

OUTPUT_FILE = BRONZE_DIR / "world_bank_countries.json"


# 2. Configure the World Bank Country API
API_URL = "https://api.worldbank.org/v2/country"

params = {
    "format": "json",
    "per_page": 500,
}

print("Fetching World Bank country metadata...")


# 3. Send HTTP request
response = requests.get(
    API_URL,
    params=params,
    timeout=120
)

response.raise_for_status()

payload = response.json()


# 4. Validate API response
if (
    not isinstance(payload, list)
    or len(payload) != 2
    or not isinstance(payload[1], list)
):
    raise ValueError("Unexpected World Bank API response")

metadata, records = payload

if int(metadata["pages"]) != 1:
    raise ValueError("Multiple API pages detected")

if len(records) != int(metadata["total"]):
    raise ValueError("Incomplete API response")

if not records:
    raise ValueError("No country records returned")


# 5. Preserve original JSON response
OUTPUT_FILE.write_bytes(response.content)


# 6. Display ingestion summary
print("\n===== INGESTION SUMMARY =====")
print(f"HTTP status: {response.status_code}")
print(f"Total records: {len(records):,}")
print(f"API pages: {metadata['pages']}")
print(f"File size: {OUTPUT_FILE.stat().st_size:,} bytes")
print(f"Saved to: {OUTPUT_FILE}")


# 7. Preview Germany's metadata
germany = next(
    (record for record in records
     if record["id"] == "DEU"),
    None
)

print("\n===== SAMPLE RECORD: GERMANY =====")
print(json.dumps(germany, indent=4))

print("\nCountry metadata acquisition completed!")
