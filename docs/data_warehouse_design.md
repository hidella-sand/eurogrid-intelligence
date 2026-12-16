> **Historical planning document:** This document records
> the initial design and planning decisions.
> For the final implemented system, refer to
> [Implemented Architecture](implemented_architecture.md)
> and [Final Technical Review](final_technical_review.md).
> AWS S3 supersedes the original Azure storage decision.

# EuroGrid Intelligence — Data Warehouse Design

## 1. Purpose

This document defines the proposed Gold-layer
analytical data model for EuroGrid Intelligence.

The warehouse supports electricity generation,
renewable energy transition, fossil fuel dependence,
population-normalised analysis and carbon emissions
reporting.

The design follows dimensional modelling principles
and separates measurements from descriptive attributes.

## 2. Modelling Approach

The warehouse uses multiple fact tables sharing
conformed country and year dimensions.

This creates a fact constellation, also known as
a galaxy schema, consisting of related star schemas.

A derived country-year KPI table is included to
simplify Business Intelligence reporting.

## 3. Kimball Four-Step Design Process

### Step 1: Select the Business Process

Analyse historical electricity generation and
renewable energy transition.

### Step 2: Declare the Grain

Electricity generation:
One record per country, year and energy source.

Population:
One record per country and year.

Country-year KPIs:
One record per country and year.

### Step 3: Identify Dimensions

- Country
- Year
- Energy source

### Step 4: Identify Facts

- Electricity generation
- Population
- Carbon emissions
- Emissions intensity
- Renewable electricity generation
- Fossil electricity generation
- Nuclear electricity generation

## 4. Entity Relationship Diagram

```mermaid
erDiagram

    DIM_COUNTRY ||--o{ FACT_GENERATION : describes
    DIM_YEAR ||--o{ FACT_GENERATION : identifies
    DIM_ENERGY_SOURCE ||--o{ FACT_GENERATION : classifies

    DIM_COUNTRY ||--o{ FACT_POPULATION : describes
    DIM_YEAR ||--o{ FACT_POPULATION : identifies

    DIM_COUNTRY ||--o{ AGG_COUNTRY_YEAR_KPIS : describes
    DIM_YEAR ||--o{ AGG_COUNTRY_YEAR_KPIS : identifies

    DIM_COUNTRY {
        string iso3_code PK
        string country_name
        string wb_region
        string income_group
        string capital_city
        double capital_latitude
        double capital_longitude
    }

    DIM_YEAR {
        int year PK
        int decade
    }

    DIM_ENERGY_SOURCE {
        string energy_source PK
        string energy_category
        boolean is_aggregated_source
    }

    FACT_GENERATION {
        string iso3_code PK, FK
        int year PK, FK
        string energy_source PK, FK
        double generation_twh
        double emissions_mtco2e
        double emissions_intensity
        double source_share_pct
    }

    FACT_POPULATION {
        string iso3_code PK, FK
        int year PK, FK
        bigint population
    }

    AGG_COUNTRY_YEAR_KPIS {
        string iso3_code PK, FK
        int year PK, FK
        double total_generation_twh
        double renewable_generation_twh
        double fossil_generation_twh
        double nuclear_generation_twh
        double total_emissions_mtco2e
        bigint population
        double renewable_share_pct
        double fossil_share_pct
        double generation_per_capita_kwh
        double emissions_intensity
    }
```

## 5. Dimension Tables

### 5.1 dim_country

Grain:
One record per country or economy.

Primary key:
iso3_code

Expected initial size:
37 records, subject to final validation.

Attributes:

| Column | Type |
|---|---|
| iso3_code | VARCHAR |
| country_name | VARCHAR |
| wb_region | VARCHAR |
| income_group | VARCHAR |
| capital_city | VARCHAR |
| capital_latitude | DOUBLE |
| capital_longitude | DOUBLE |

Sources:

- Ember electricity data
- World Bank country metadata

Country codes provide consistent integration keys.

Country names are descriptive attributes and are
not used as primary integration keys.

Provider-specific country codes such as XKX
are retained when verified across the datasets.

Current World Bank classifications are treated
as current descriptive metadata, not historical
classifications.

Capital city coordinates represent the capital,
not the geographical centre of the country.

### 5.2 dim_year

Grain:
One record per calendar year.

Primary key:
year

Initial study range:
1985–2025.

Expected size:
41 records.

Attributes:

| Column | Type |
|---|---|
| year | INTEGER |
| decade | INTEGER |

The year dimension supports filtering,
historical trends and decade-level grouping.

Not every country necessarily has observations
for every year in the dimension.

### 5.3 dim_energy_source

Grain:
One record per included generation category.

Primary key:
energy_source

Attributes:

| Column | Type |
|---|---|
| energy_source | VARCHAR |
| energy_category | VARCHAR |
| is_aggregated_source | BOOLEAN |

Possible broad classifications include:

- Renewable
- Fossil
- Nuclear
- Mixed or total aggregate

The classification must be implemented using
an explicit, documented source mapping.

Mixed aggregates such as Clean and Total
generation must not be incorrectly classified
as exclusively renewable or fossil.

Demand and Net imports are not domestic
generation categories and are excluded from
the Gold generation fact table.

Their valid original measurements remain
available in the Silver layer.

## 6. Fact Tables

### 6.1 fact_generation

Grain:
One record per country, year and included
electricity generation source.

Composite primary key:

- iso3_code
- year
- energy_source

Foreign keys reference:

- dim_country
- dim_year
- dim_energy_source

Measures:

| Column | Unit |
|---|---|
| generation_twh | TWh |
| emissions_mtco2e | MtCO2e |
| emissions_intensity | gCO2e/kWh |
| source_share_pct | Percentage |

The original Ember generation categories
include both individual and aggregated sources.

All included categories are retained with
their original meanings.

Published aggregate categories must not
be added to their constituent categories.

The primary electricity generation KPI uses
the published Total generation category.

### 6.2 fact_population

Grain:
One record per country and reporting year.

Composite primary key:

- iso3_code
- year

Foreign keys reference:

- dim_country
- dim_year

Measure:

| Column | Unit |
|---|---|
| population | Persons |

Expected initial size:
1,299 matched country-year observations,
subject to final Silver validation.

Population must not be duplicated across
multiple electricity generation source rows
when calculating aggregate population measures.

## 7. Derived Analytical Table

### 7.1 agg_country_year_kpis

Grain:
One record per country and reporting year.

Composite primary key:

- iso3_code
- year

This table is derived from the validated
generation and population fact tables.

Expected initial maximum:
1,299 country-year records for the
observed electricity study scope.

Columns:

| Column | Unit |
|---|---|
| iso3_code | Country code |
| year | Calendar year |
| total_generation_twh | TWh |
| renewable_generation_twh | TWh |
| fossil_generation_twh | TWh |
| nuclear_generation_twh | TWh |
| total_emissions_mtco2e | MtCO2e |
| population | Persons |
| renewable_share_pct | Percentage |
| fossil_share_pct | Percentage |
| generation_per_capita_kwh | kWh/person |
| emissions_intensity | gCO2e/kWh |

Generation categories must be selected
explicitly from Ember:

- Total generation
- Renewables
- Fossil
- Nuclear

Missing category observations remain null.
Missing measurements must not be interpreted
automatically as zero.

The presence of a country-year record does
not guarantee that every measurement exists
for that country-year.

The derived table provides convenient
country-year reporting without replacing
the detailed generation fact table.

## 8. Measure Additivity

### Additive Measures

Electricity generation and total emissions
may be summed across compatible countries
and periods for a consistently selected
generation category.

Overlapping energy categories must not
be summed together.

### Semi-Additive Measures

Population may be summed across countries
for the same reporting year.

Population must not be summed across years
and interpreted as a population snapshot.

### Non-Additive Measures

The following measures require appropriate
recalculation when aggregated:

- Renewable electricity share
- Fossil electricity share
- Generation per capita
- Emissions intensity

Do not calculate European percentages
using an unweighted average of country
percentages.

## 9. Analytical Calculation Principles

Renewable share:

Renewable generation / Total generation * 100

Fossil share:

Fossil generation / Total generation * 100

Generation per capita:

Total generation (TWh) * 1,000,000,000
/ Population

Emissions intensity:

Total emissions (MtCO2e) * 1,000
/ Total generation (TWh)

All calculations require valid denominators.

Division by zero must return null or an
appropriate unavailable result.

Regional metrics must use matching country-year
coverage for numerator and denominator.

Multi-year population-normalised measures
must have an explicitly defined interpretation.

The detailed KPI definitions and reporting
policies will be documented separately.

## 10. Relationship Design

All dimension-to-fact relationships follow
a one-to-many relationship.

The country and year dimensions are shared
across the fact and derived analytical tables.

The energy source dimension applies to
fact_generation only.

No direct fact-to-fact relationships are
required in the Power BI semantic model.

Single-direction filtering from dimensions
to fact tables is preferred.

The derived country-year KPI table will
support the main dashboard metrics.

The detailed generation fact table will
support energy-source analysis.

Measures must reference the correct fact
table and respect its declared grain.

## 11. Key Selection

Stable natural keys are selected for the
initial implementation:

- iso3_code
- year
- energy_source

This reduces implementation complexity
and supports transparent integration.

Surrogate keys may become useful if future
requirements include historical dimension
versions or more complex source integration.

The warehouse design does not currently
implement Slowly Changing Dimension Type 2.

## 12. Storage and Implementation

DuckDB will implement the analytical model
and SQL transformations locally.

Gold tables will be exported as Parquet.

The proposed Gold output files are:

- dim_country.parquet
- dim_year.parquet
- dim_energy_source.parquet
- fact_generation.parquet
- fact_population.parquet
- agg_country_year_kpis.parquet

Validated Gold outputs will subsequently
be uploaded to Azure Data Lake Storage Gen2.

Power BI will consume the analytical Gold
tables using an authenticated cloud connection
or the documented local-file fallback.

## 13. Warehouse Validation

The Gold pipeline must validate:

- Primary key uniqueness
- Foreign key integrity
- Required attribute completeness
- Table granularity
- Population integration coverage
- Generation category selection
- Correct handling of missing observations
- Record count reconciliation
- Prevention of double-counting
- Consistency of derived KPI calculations

## 14. Design Limitations

Historical coverage varies between countries.

Current country classifications do not
necessarily describe past classifications.

Published generation categories overlap.

Not all optional emissions and growth
measurements are available.

Country-level results represent the selected
Ember study scope, not necessarily every
European country.

The current data model uses annual observations
and does not support hourly electricity analysis.

## 15. Implementation Status

Data source profiling: Completed.

Integration feasibility: Verified.

Data warehouse design: Defined.

Gold table implementation: Pending.

Power BI semantic model: Pending.

Warehouse validation: Pending.
