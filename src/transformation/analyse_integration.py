import json
from pathlib import Path

import pandas as pd


# 1. Define project paths
ROOT = Path(__file__).resolve().parents[2]
BRONZE_DIR = ROOT / "data" / "bronze"


# 2. Load datasets
electricity = pd.read_csv(
    BRONZE_DIR / "ember_electricity_yearly.csv"
)

with open(
    BRONZE_DIR / "world_bank_population.json",
    encoding="utf-8"
) as file:
    population = pd.json_normalize(json.load(file)[1])

with open(
    BRONZE_DIR / "world_bank_countries.json",
    encoding="utf-8"
) as file:
    countries = pd.json_normalize(json.load(file)[1])


# 3. Standardise integration keys in memory
electricity = electricity.rename(columns={
    "ISO 3 code": "iso3_code",
    "Year": "year",
    "Area": "country_name",
    "Area type": "area_type",
    "Electricity source": "energy_source",
    "Generation (TWh)": "generation_twh"
})

population = population.rename(columns={
    "countryiso3code": "iso3_code",
    "date": "year",
    "value": "population"
})

countries = countries.rename(columns={
    "id": "iso3_code",
    "name": "country_name",
    "region.value": "wb_region"
})

for df in [electricity, population, countries]:
    df["iso3_code"] = (
        df["iso3_code"]
        .astype("string")
        .str.strip()
        .str.upper()
        .replace("", pd.NA)
    )

for df in [electricity, population]:
    df["year"] = pd.to_numeric(
        df["year"], errors="coerce"
    ).astype("Int64")

population["population"] = pd.to_numeric(
    population["population"], errors="coerce"
)


# 4. Investigate geographical scope
print("\n===== GEOGRAPHICAL SCOPE =====")

print("\nMissing ISO codes by area type:")
print(
    electricity.loc[
        electricity["iso3_code"].isna(),
        "area_type"
    ].value_counts()
)

print("\nEmber regional aggregates:")
print(
    electricity.loc[
        electricity["area_type"] == "Region",
        "country_name"
    ].unique()
)

# Scope analysis to individual Ember countries/economies
scope = electricity.loc[
    electricity["area_type"] == "Country or economy"
].copy()

print(f"\nCountry/economy rows: {len(scope):,}")
print(f"Distinct ISO codes: {scope['iso3_code'].nunique()}")
print(f"Missing ISO codes: {scope['iso3_code'].isna().sum()}")

print("\nCountries and economies in scope:")
print(
    scope[["iso3_code", "country_name"]]
    .drop_duplicates()
    .sort_values("country_name")
    .to_string(index=False)
)


# 5. Check candidate key uniqueness
print("\n===== BUSINESS KEY VALIDATION =====")


def check_key(name, df, keys):

    missing = df[keys].isna().any(axis=1)
    valid = df.loc[~missing]

    duplicates = valid.duplicated(
        subset=keys,
        keep=False
    )

    print(f"\n{name}")
    print(f"Key columns: {keys}")
    print(f"Rows with missing keys: {missing.sum():,}")
    print(f"Rows sharing duplicate keys: {duplicates.sum():,}")

    if duplicates.any():
        print(
            valid.loc[duplicates, keys]
            .drop_duplicates()
            .head(20)
            .to_string(index=False)
        )


check_key(
    "Electricity country/economy data",
    scope,
    ["iso3_code", "year", "energy_source"]
)

check_key(
    "World Bank population",
    population,
    ["iso3_code", "year"]
)

check_key(
    "World Bank country metadata",
    countries,
    ["iso3_code"]
)


# 6. Check country metadata coverage
print("\n===== COUNTRY METADATA COVERAGE =====")

scope_codes = (
    scope[["iso3_code", "country_name"]]
    .dropna(subset=["iso3_code"])
    .drop_duplicates(subset=["iso3_code"])
)

metadata_codes = set(
    countries.loc[
        countries["wb_region"] != "Aggregates",
        "iso3_code"
    ].dropna()
)

metadata_matched = scope_codes["iso3_code"].isin(
    metadata_codes
)

print(f"Expected country codes: {len(scope_codes)}")
print(f"Matched country codes: {metadata_matched.sum()}")
print(f"Unmatched country codes: {(~metadata_matched).sum()}")

print(
    f"Metadata coverage: "
    f"{metadata_matched.mean() * 100:.2f}%"
)

print("\nCountries without matching metadata:")
print(
    scope_codes.loc[~metadata_matched]
    .to_string(index=False)
)


# 7. Check population coverage at country-year grain
print("\n===== POPULATION JOIN COVERAGE =====")

country_years = (
    scope[["iso3_code", "year"]]
    .dropna()
    .drop_duplicates()
)

valid_population_keys = population.dropna(
    subset=["iso3_code", "year"]
)

# Count records per key before joining.
# This avoids accidentally multiplying rows.
population_keys = (
    valid_population_keys
    .groupby(["iso3_code", "year"])
    .agg(
        source_rows=("population", "size"),
        population_value=("population", "first")
    )
    .reset_index()
)

coverage = country_years.merge(
    population_keys,
    on=["iso3_code", "year"],
    how="left",
    validate="one_to_one",
    indicator=True
)

coverage["status"] = "Valid population"

coverage.loc[
    coverage["_merge"] == "left_only",
    "status"
] = "No matching record"

coverage.loc[
    (coverage["source_rows"] == 1)
    & (
        coverage["population_value"].isna()
        | (coverage["population_value"] <= 0)
    ),
    "status"
] = "Missing or non-positive population"

coverage.loc[
    coverage["source_rows"] > 1,
    "status"
] = "Ambiguous population key"

print(f"Expected country-year pairs: {len(coverage):,}")

print("\nCoverage status:")
print(coverage["status"].value_counts())

valid_count = (
    coverage["status"] == "Valid population"
).sum()

print(
    f"\nUsable population coverage: "
    f"{valid_count / len(coverage) * 100:.2f}%"
)

issues = coverage.loc[
    coverage["status"] != "Valid population"
]

print("\nProblematic country-year pairs (first 30):")
print(
    issues[
        ["iso3_code", "year", "status"]
    ].head(30).to_string(index=False)
)

print("\nPopulation issues by country:")
print(
    issues["iso3_code"]
    .value_counts()
    .to_string()
)


# 8. Investigate negative electricity values
print("\n===== NEGATIVE ELECTRICITY VALUES =====")

negative = electricity.loc[
    electricity["generation_twh"] < 0
]

print(f"Total negative values: {len(negative):,}")

print("\nNegative values by electricity source:")
print(
    negative["energy_source"]
    .value_counts()
    .to_string()
)


# 9. Inspect electricity source hierarchy
print("\n===== ELECTRICITY SOURCE HIERARCHY =====")

hierarchy = (
    electricity.groupby(
        ["energy_source", "Is aggregated source"]
    )
    .size()
    .reset_index(name="records")
)

print(hierarchy.to_string(index=False))


# 10. Completion message
print("\n" + "=" * 70)
print("INTEGRATION ANALYSIS COMPLETED SUCCESSFULLY")
print("=" * 70)
