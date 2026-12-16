> **Historical planning document:** This document records
> the initial design and planning decisions.
> For the final implemented system, refer to
> [Implemented Architecture](implemented_architecture.md)
> and [Final Technical Review](final_technical_review.md).
> AWS S3 supersedes the original Azure storage decision.

# EuroGrid Intelligence — Business Requirements and KPIs

## 1. Business Context

European electricity systems are undergoing changes
in their generation mix, renewable energy adoption,
fossil fuel dependence and environmental impact.

EuroGrid Intelligence provides a unified analytical
platform for investigating these changes using
historical electricity and population data.

## 2. Target Stakeholders

Primary stakeholder:

- Energy policy analysts

Secondary stakeholders:

- Energy sector researchers
- Sustainability analysts
- Electricity market analysts
- Environmental organisations
- Policymakers

## 3. Main Business Question

How have electricity generation patterns,
renewable energy adoption, fossil fuel dependence
and carbon intensity changed across the selected
European countries and economies between
1985 and 2025?

## 4. Supporting Business Questions

BQ-01:
Which countries generate the most electricity?

BQ-02:
Which countries have the highest renewable
electricity generation share?

BQ-03:
Which countries are most dependent on fossil
fuel electricity generation?

BQ-04:
Which countries have made the greatest progress
towards renewable electricity generation?

BQ-05:
How does electricity generation per capita vary
between countries?

BQ-06:
How has electricity generation carbon intensity
changed over time?

BQ-07:
Which energy sources contribute to changes in
national electricity generation patterns?

## 5. Analytical Scope

The initial study covers 37 countries and economies
represented in the Ember electricity dataset.

Observed source period: 1985-2025.

The study contains 1,299 observed country-year
combinations before final Silver validation.

Historical availability varies by country.

European results represent the selected Ember
study scope and must not automatically be
interpreted as complete geographical Europe.

Regional aggregate rows are excluded from
country-level calculations to avoid double-counting.

The analysis is descriptive and diagnostic.

Predictive modelling, causal inference and
real-time electricity monitoring are outside
the initial project scope.

## 6. Primary KPI Definitions

### KPI-01: Total Electricity Generation

Business purpose:

Measure the overall scale of domestic
electricity production.

Calculation:

SUM(total_generation_twh)

Unit:

Terawatt-hours (TWh).

Source:

Ember Total generation category.

Gold table:

agg_country_year_kpis

Aggregation:

Additive across compatible countries and periods.

For a multi-year selection, the result represents
cumulative generation across the selected years.

Do not calculate this KPI by summing overlapping
electricity source categories.

### KPI-02: Renewable Electricity Share

Business purpose:

Measure the proportion of electricity generated
from renewable sources.

Calculation:

SUM(renewable_generation_twh)
/
SUM(total_generation_twh)
* 100

Unit:

Percentage (%).

Source:

Ember Renewables and Total generation categories.

Gold table:

agg_country_year_kpis

Aggregation:

Ratio of sums over country-year observations
where both measurements are available.

Do not use an unweighted average of country
renewable share percentages.

Interpretation:

Higher values indicate a larger renewable
contribution to domestic electricity generation.

### KPI-03: Fossil Fuel Electricity Share

Business purpose:

Measure dependence on fossil fuel generation.

Calculation:

SUM(fossil_generation_twh)
/
SUM(total_generation_twh)
* 100

Unit:

Percentage (%).

Source:

Ember Fossil and Total generation categories.

Gold table:

agg_country_year_kpis

Aggregation:

Ratio of sums over country-year observations
where both measurements are available.

Interpretation:

Higher values indicate greater reliance on
fossil fuel electricity generation.

### KPI-04: Electricity Generation Per Capita

Business purpose:

Enable population-normalised comparisons
between countries and economies.

Calculation:

SUM(total_generation_twh) * 1,000,000,000
/
SUM(population)

Unit:

Kilowatt-hours per person (kWh/person).

Sources:

- Ember Total generation
- World Bank population

Gold table:

agg_country_year_kpis

Aggregation:

Use matching country-year observations.

The primary KPI requires one selected year.

For multiple years, return an unavailable
result unless a separately defined multi-year
metric is implemented.

Historical trends are calculated separately
for each reporting year.

Interpretation:

Measures domestic electricity production
relative to population.

This is not equivalent to electricity
consumption per person.

### KPI-05: Electricity Generation Carbon Intensity

Business purpose:

Measure greenhouse gas emissions associated
with each unit of electricity generated.

Calculation:

SUM(total_emissions_mtco2e) * 1,000
/
SUM(total_generation_twh)

Unit:

Grams of CO2 equivalent per kilowatt-hour
(gCO2e/kWh).

Source:

Ember Total generation category.

Gold table:

agg_country_year_kpis

Aggregation:

Ratio of sums using country-year observations
where both emissions and generation are available.

Interpretation:

Lower values indicate fewer reported greenhouse
gas emissions per unit of electricity generated.

## 7. Supporting Analytical Metrics

### Total Electricity Emissions

Calculation:

SUM(total_emissions_mtco2e)

Unit:

Million tonnes of CO2 equivalent (MtCO2e).

Use a consistent generation category and
report missing emissions coverage.

### Renewable Generation

Calculation:

SUM(renewable_generation_twh)

Unit:

TWh.

### Fossil Generation

Calculation:

SUM(fossil_generation_twh)

Unit:

TWh.

### Nuclear Generation

Calculation:

SUM(nuclear_generation_twh)

Unit:

TWh.

### Renewable Transition Progress

Calculation:

Renewable share in end year
-
Renewable share in start year

Unit:

Percentage points.

Both endpoint observations must be available.

Country rankings must use comparable start
and end years.

### Year-over-Year Generation Growth

Calculation:

(Current generation - Previous year generation)
/
Previous year generation
* 100

Unit:

Percentage (%).

Requires consecutive reporting years and
a positive previous-year denominator.

## 8. KPI Calculation Policies

All calculations must use validated Gold data.

Missing measurements remain null.

Missing measurements must not automatically
be replaced with zero.

Division by zero must return null or an
appropriate unavailable result.

Ratio-based KPIs must use matching numerator
and denominator coverage.

Report the number of contributing countries
and relevant country-year observations.

Published aggregate generation categories
must not be combined with their constituent
categories in the same total.

Demand and net imports must not be interpreted
as domestic electricity generation.

Population must not be duplicated across
electricity source records.

Population must not be summed across years
and presented as a population snapshot.

Percentage measures must not be summed
or averaged without justification.

## 9. Dashboard Design Requirements

### Page 1: European Electricity Overview

Purpose:

Provide an executive overview of the
selected electricity systems.

Planned visualisations:

- Five primary KPI cards
- Renewable, fossil and nuclear generation mix
- Historical total generation trend
- Country-level renewable share comparison
- Reporting year selector

### Page 2: Country Comparison

Purpose:

Compare the electricity characteristics
of individual countries and economies.

Planned visualisations:

- Electricity generation by country
- Generation per capita by country
- Renewable share ranking
- Fossil fuel dependence comparison
- Carbon intensity comparison

### Page 3: Renewable Energy Transition

Purpose:

Investigate historical changes in electricity
generation patterns.

Planned visualisations:

- Renewable electricity share over time
- Fossil electricity share over time
- Carbon intensity over time
- Renewable transition progress by country
- Energy source composition

Use comparable historical periods when
evaluating transition progress.

## 10. Dashboard Interactivity

The dashboard should provide appropriate
interactive controls, including:

- Country or economy selection
- Reporting year selection
- Historical period selection
- Energy source selection on relevant visuals

The energy source filter applies to detailed
generation analysis, not automatically to
country-year aggregate KPIs.

Use shared country and year dimensions
for consistent report filtering.

## 11. Semantic Layer

Power BI measures will provide consistent
definitions for all primary business KPIs.

SQL-based reference calculations will be
used to verify Power BI results.

The same KPI must use the same definition
throughout the reporting platform.

Use single-direction relationships from
dimensions to fact tables where appropriate.

Avoid direct fact-to-fact relationships.

## 12. Project Success Criteria

The completed system should demonstrate:

- Integration of three real-world datasets
  from two independent providers.
- A reproducible Bronze-Silver-Gold pipeline.
- Documented and tested data quality rules.
- Record count reconciliation.
- Verified analytical table granularity.
- Five correctly calculated primary KPIs.
- Consistent SQL and Power BI results.
- An interactive business dashboard.
- Documented Azure cloud storage integration.
- Meaningful business findings supported
  by actual processed data.

## 13. Limitations

The analysis uses annual electricity data.

The geographical scope is limited to countries
and economies represented in the source dataset.

Some countries have shorter historical coverage.

Missing emissions observations may reduce
coverage for carbon intensity analysis.

Current country classifications do not
necessarily describe historical classifications.

Electricity generation does not represent
electricity consumption or energy independence.

Observed trends and associations do not
establish causal relationships.

## 14. Implementation Status

Business questions: Defined.

Primary KPIs: Defined.

Supporting metrics: Defined.

Dashboard requirements: Defined.

Gold analytical calculations: Pending.

Power BI semantic model: Pending.

KPI validation: Pending.

Business findings: Pending actual analysis.
