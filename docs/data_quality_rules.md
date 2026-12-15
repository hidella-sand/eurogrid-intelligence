# EuroGrid Intelligence — Data Quality Contract

## 1. Purpose

This document defines the data quality, validation,
scope and reconciliation rules for EuroGrid Intelligence.

The rules are derived from empirical data profiling
and integration analysis conducted on the original
Ember and World Bank datasets.

## 2. Source Baseline

| Dataset | Records |
|---|---:|
| Ember electricity | 27,541 |
| World Bank population | 10,906 |
| World Bank country metadata | 296 |
| Total | 38,743 |

Observed reporting period: 1985–2025.

The study covers 37 countries and economies
represented in the Ember country-level dataset.

## 3. Profiling Findings

- No exact duplicate rows in any of the three datasets.
- 26,969 Ember country/economy records.
- 572 Ember EU regional aggregate records.
- 521 negative electricity values, all under Net imports.
- 14,342 electricity records marked as aggregated sources.
- 46 missing population measurements in the raw dataset.
- 205 population records with missing integration keys.
- 79 World Bank country metadata aggregates.
- 100% metadata coverage across 37 required country codes.
- 100% usable population coverage across 1,299
  required country-year combinations.
- No duplicate valid business keys detected.

Evidence:

- evidence/01_data_profiling.txt
- evidence/02_integration_analysis.txt

## 4. Dataset Granularity

### Electricity

One record per country/economy, year and electricity
source within the country-level study scope.

Business key:

- iso3_code
- year
- energy_source

### Population

One observation per country/economy or aggregate
and reporting year, where integration keys are valid.

Business key:

- iso3_code
- year

### Country Metadata

One record per country/economy or aggregate code.

Business key:

- iso3_code

## 5. Data Quality Rules

### DQ-01: Schema Validation

All required source columns must exist.

Action: Stop processing if required columns are absent.

### DQ-02: Required Integration Keys

Required business keys must not contain null values,
empty strings or whitespace-only strings.

Action: Quarantine unusable records.

Known regional aggregate records are handled through
scope classification rather than being incorrectly
rejected for missing country codes.

### DQ-03: Reporting Year Validation

Reporting years must be valid integers within the
configured study period.

Initial study period: 1985–2025.

Action: Quarantine invalid years.

### DQ-04: Business Key Uniqueness

Business keys must be unique at the declared grain.

Action: Quarantine conflicting duplicate-key records
until the conflict can be resolved.

Exact duplicates may be removed deterministically,
with their counts recorded.

### DQ-05: Numeric Electricity Measurements

Required electricity measurements must be numeric
and finite.

Action: Quarantine invalid required measurements.

### DQ-06: Negative Electricity Measurements

Electricity generation measurements must be
non-negative for generation categories.

Net imports are signed measurements and may be
negative, indicating net electricity exports.

Action: Retain valid signed net imports and
quarantine invalid negative generation measurements.

### DQ-07: Population Validation

Population measurements used for per-capita
calculations must be numeric, finite and positive.

Action: Quarantine unusable in-scope population
records and report missing population coverage.

Do not impute population values without justification.

### DQ-08: Country Reference Integrity

Country codes used for metadata enrichment must
be checked against the reference dataset.

Action: Report unmatched country codes.
Preserve valid electricity measurements.

### DQ-09: Population Join Coverage

Population integration must use country code and year.

Check key uniqueness before joining.

Action: Report missing or ambiguous matches.
Do not silently remove valid electricity records.
Per-capita metrics must be null when a valid
population denominator is unavailable.

### DQ-10: Record Count Reconciliation

For each source dataset:

Input = Accepted + Excluded + Quarantined

Each source record must receive one final status.

Action: Stop processing if reconciliation fails.

### DQ-11: Optional Missing Measurements

Missing emissions, emissions intensity and
year-over-year growth values must be investigated.

Missing optional measurements do not automatically
invalidate an electricity generation record.

Action: Preserve null values and report missingness.

Do not replace missing measurements with zero
without a documented justification.

### DQ-12: Electricity Source Hierarchy

Electricity source categories may overlap.

Published aggregates must not be added to their
constituent categories.

Use explicit source-category selection for KPIs.

Action: Prevent double-counting through documented
analytical models and metric definitions.

## 6. Scope Exclusion Policy

The country-level study will exclude:

- Ember regional aggregates.
- World Bank population records outside the
  required country-year scope.
- World Bank country metadata outside the
  selected country/economy scope.

Scope exclusions are not automatically considered
data quality failures.

The original records remain preserved in Bronze.

The geographical scope follows the available Ember
country/economy records rather than assuming that
the dataset covers every European country.

## 7. Missing Value Policy

- Required invalid keys: quarantine.
- Required invalid measurements: quarantine.
- Optional missing measurements: retain as null.
- Missing population denominator: no per-capita result.
- Blank optional metadata: standardise to null.
- No automatic replacement of missing values with zero.

## 8. Quarantine Policy

Quarantined records should retain:

- Original record values
- Source dataset
- Validation rule identifier
- Rejection reason
- Processing timestamp

A record may fail multiple rules but must be counted
only once in the quarantined record total.

## 9. Analytical Integrity

Generation totals must use an explicitly defined
source category, preferably Ember's published
Total generation records.

Renewable, fossil and nuclear generation must use
the appropriate published source categories.

Demand and net imports must not be included as
domestic electricity generation sources.

Population must not be summed repeatedly across
electricity source records.

Per-capita generation:

Generation (TWh) * 1,000,000,000 / Population

Regional per-capita calculations must use matching
country-year coverage for both numerator and denominator.

Percentage measures must be aggregated using
appropriate weighted calculations or ratios of sums.

Current World Bank country classifications must
not be represented as historical classifications.

## 10. Monitoring and Quality Reporting

The Silver pipeline must produce a quality report
containing:

- Input record counts
- Accepted record counts
- Excluded record counts
- Quarantined record counts
- Validation failures by rule
- Missing value statistics
- Business key uniqueness results
- Metadata join coverage
- Population join coverage
- Reconciliation status

## 11. Reproducibility

All rules must be implemented consistently in code.

Bronze source files must remain unchanged.

Transformations must be reproducible and should
not create duplicate records when rerun.

The data quality contract may be revised when new
source evidence or business requirements emerge.

## 12. Initial Validation Status

Initial profiling: Completed.

Integration feasibility: Verified.

Data quality rules: Defined.

Automated Silver validation: Pending implementation.
