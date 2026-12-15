import json
from pathlib import Path

import pandas as pd


# 1. Define project paths
ROOT = Path(__file__).resolve().parents[2]
BRONZE_DIR = ROOT / "data" / "bronze"


# 2. Load all three datasets
electricity = pd.read_csv(
    BRONZE_DIR / "ember_electricity_yearly.csv"
)

with open(
    BRONZE_DIR / "world_bank_population.json",
    encoding="utf-8"
) as file:
    population_raw = json.load(file)

with open(
    BRONZE_DIR / "world_bank_countries.json",
    encoding="utf-8"
) as file:
    countries_raw = json.load(file)


# Flatten nested JSON into tabular structures
population = pd.json_normalize(population_raw[1])
countries = pd.json_normalize(countries_raw[1])


# 3. Reusable dataset profiling function
def profile_dataset(name, df):

    print("\n" + "=" * 70)
    print(name)
    print("=" * 70)

    print(f"Rows: {len(df):,}")
    print(f"Columns: {len(df.columns)}")
    print(f"Exact duplicate rows: {df.duplicated().sum():,}")

    summary = pd.DataFrame({
        "Data type": df.dtypes.astype(str),
        "Missing": df.isna().sum(),
        "Missing (%)": (
            df.isna().mean() * 100
        ).round(2),
        "Unique values": df.nunique()
    })

    print("\nCOLUMN PROFILE")
    print(summary.to_string())


# 4. Profile Ember electricity
profile_dataset("EMBER ELECTRICITY DATA", electricity)

print("\nYear range:")
print(electricity["Year"].min(),
      electricity["Year"].max())

print("\nUnique geographical areas:")
print(electricity["Area"].nunique())

print("\nArea types:")
print(
    electricity["Area type"]
    .value_counts(dropna=False)
)

print("\nElectricity sources:")
print(
    electricity["Electricity source"]
    .value_counts(dropna=False)
)

print("\nAggregated source flags:")
print(
    electricity["Is aggregated source"]
    .value_counts(dropna=False)
)

print("\nGeneration statistics (TWh):")
print(
    electricity["Generation (TWh)"].describe()
)

print("\nNegative generation values:")
print(
    (electricity["Generation (TWh)"] < 0).sum()
)


# 5. Profile World Bank population
profile_dataset("WORLD BANK POPULATION DATA", population)

print("\nYear range:")
print(population["date"].min(),
      population["date"].max())

print("\nUnique country and aggregate codes:")
print(population["countryiso3code"].nunique())

print("\nMissing population values:")
print(population["value"].isna().sum())

print("\nPopulation statistics:")
print(population["value"].describe())

print("\nGermany population sample:")
print(
    population.loc[
        population["countryiso3code"] == "DEU",
        ["countryiso3code", "country.value",
         "date", "value"]
    ].head(5).to_string(index=False)
)


# 6. Profile World Bank country metadata
profile_dataset("WORLD BANK COUNTRY METADATA", countries)

print("\nWorld Bank regions:")
print(
    countries["region.value"]
    .value_counts(dropna=False)
)

print("\nIncome classifications:")
print(
    countries["incomeLevel.value"]
    .value_counts(dropna=False)
)

print("\nGermany country metadata:")
print(
    countries.loc[
        countries["id"] == "DEU",
        ["id", "name", "region.value",
         "incomeLevel.value", "capitalCity"]
    ].to_string(index=False)
)


print("\n" + "=" * 70)
print("DATA PROFILING COMPLETED SUCCESSFULLY")
print("=" * 70)
