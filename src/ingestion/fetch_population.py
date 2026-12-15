import json
from pathlib import Path

import pandas as pd
import requests


# 1. Define project paths
ROOT = Path(__file__).resolve().parents[2]
BRONZE_DIR = ROOT / "data" / "bronze"

EMBER_FILE = BRONZE_DIR / "ember_electricity_yearly.csv"
OUTPUT_FILE = BRONZE_DIR / "world_bank_population.json"


# 2. Determine required year range
electricity = pd.read_csv(
    EMBER_FILE,
    usecols=["Year"]
)

start_year = int(electricity["Year"].min())
end_year = int(electricity["Year"].max())


# 3. Configure the World Bank API
API_URL = (
    "https://api.worldbank.org/v2/country/all/"
    "indicator/SP.POP.TOTL"
)

params = {
    "format": "json",
    "date": f"{start_year}:{end_year}",
    "per_page": 20000,
    "source": 2,
}

print("Fetching World Bank population data...")
print(f"Year range: {start_year}-{end_year}")


# 4. Send HTTP request
response = requests.get(
    API_URL,
    params=params,
    timeout=120
)

response.raise_for_status()

payload = response.json()


# 5. Validate the response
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
    raise ValueError("No population records returned")


# 6. Preserve the original JSON response
OUTPUT_FILE.write_bytes(response.content)


# 7. Display ingestion summary
print("\n===== INGESTION SUMMARY =====")
print(f"HTTP status: {response.status_code}")
print(f"Total records: {len(records):,}")
print(f"API pages: {metadata['pages']}")
print(f"File size: {OUTPUT_FILE.stat().st_size:,} bytes")
print(f"Saved to: {OUTPUT_FILE}")


# 8. Display a sample record
print("\n===== SAMPLE RECORD =====")
print(json.dumps(records[0], indent=4))

print("\nPopulation data acquisition completed!")
