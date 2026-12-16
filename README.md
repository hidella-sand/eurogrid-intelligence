# EuroGrid Intelligence

An end-to-end Big Data and Business Intelligence platform for analysing European electricity generation, renewable energy transition, fossil fuel dependency and carbon emissions.

## 1. Project Overview

EuroGrid Intelligence integrates electricity generation data from Ember with population and country metadata from the World Bank.

The platform implements a hybrid local-cloud analytical architecture, combining reproducible data engineering, dimensional modelling, cloud object storage, NoSQL metadata management, scalability benchmarking and interactive business intelligence.

## 2. Business Objectives

- Analyse European electricity generation trends.
- Evaluate renewable energy adoption.
- Measure fossil fuel dependency.
- Compare electricity performance across countries.
- Investigate electricity-related carbon emissions.
- Analyse electricity generation per capita.
- Evaluate analytical processing performance at increasing data volumes.

## 3. Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.12 | Data engineering and orchestration |
| uv | Dependency management |
| DuckDB | Analytical processing and warehouse |
| Apache Parquet | Columnar analytical storage |
| AWS S3 | Cloud object storage |
| MongoDB 8.0 | Document-oriented metadata storage |
| Docker | Containerised execution |
| Apache Spark 4.0.1 | Parallel processing and benchmarking |
| Microsoft Power BI | Business intelligence and reporting |
| DAX | Interactive business KPI calculations |
| pytest | Automated warehouse validation |
| Matplotlib | Benchmark visualisation |
| Git and GitHub | Version control |

## 4. System Architecture

The platform implements a hybrid local-cloud, batch-oriented Medallion architecture.

- Bronze: Original source data and ingestion manifests.
- Silver: Cleaning, standardisation, integration and validation.
- Gold: Business-ready facts, dimensions and analytical KPIs.

AWS S3 provides supporting cloud storage, while MongoDB stores dataset manifests, quality reports, pipeline execution metadata and KPI anomalies.

Power BI imports local Gold-layer Parquet files and benchmark comparison results.

See the [Implemented Architecture](docs/implemented_architecture.md) for the complete architecture diagrams and technical design.

## 5. Data Sources

| Source | Dataset | Format |
|---|---|---|
| Ember | Yearly electricity data | CSV |
| World Bank | Population statistics | JSON |
| World Bank | Country metadata | JSON |

Source references:

- https://ember-energy.org/data/yearly-electricity-data/
- https://data.worldbank.org/indicator/SP.POP.TOTL
- https://api.worldbank.org/v2/country

The analytical study covers the period from 1985 to 2025, subject to source availability.

## 6. Dataset Summary

| Metric | Value |
|---|---:|
| Original Bronze records | 38,743 |
| Countries and economies | 37 |
| Calendar years | 41 |
| Energy source categories | 20 |
| Gold generation records | 24,386 |
| Country-year population records | 1,299 |
| Country-year KPI records | 1,299 |
| Maximum synthetic benchmark records | 24,386,000 |

The maximum benchmark workload contains replicated synthetic records, not additional real-world electricity observations.

## 7. Dimensional Data Model

The analytical warehouse implements a fact constellation, also known as a galaxy schema.

Dimension tables:

- dim_country
- dim_year
- dim_energy_source

Fact and analytical tables:

- fact_generation
- fact_population
- agg_country_year_kpis

Separate generation and population fact tables preserve their respective analytical grains and prevent population double-counting.

![Dimensional Model](evidence/13_powerbi_dimensional_model.png)

## 8. Power BI Report

The Power BI implementation contains five interactive report pages.

### Executive Overview

![Executive Overview](evidence/14_powerbi_executive_overview.png)

### Renewable Energy Transition

![Renewable Energy Transition](evidence/15_powerbi_renewable_transition.png)

### Country Comparison

![Country Comparison](evidence/16_powerbi_country_comparison.png)

### Emissions and Sustainability

![Emissions and Sustainability](evidence/17_powerbi_emissions_sustainability.png)

### Big Data Performance

![Big Data Performance](evidence/18_powerbi_big_data_performance.png)

The Power BI report is available at:

[EuroGrid Intelligence Power BI Report](dashboard/EuroGrid_Intelligence.pbix)

## 9. Scalability and Performance Benchmarking

DuckDB and Apache Spark were evaluated using equivalent analytical workloads at four scale factors.

| Scale | Input Records | DuckDB Speedup |
|---:|---:|---:|
| 1x | 24,386 | 51.45x |
| 10x | 243,860 | 27.65x |
| 100x | 2,438,600 | 20.98x |
| 1000x | 24,386,000 | 8.07x |

### Execution Time

![Execution Time](reports/figures/benchmark_execution_time.png)

### Processing Throughput

![Processing Throughput](reports/figures/benchmark_throughput.png)

### Relative Speedup

![Relative Speedup](reports/figures/benchmark_speedup.png)

All four workloads passed cross-engine validation, with 795 matching analytical result groups per workload and no detected count, generation or emissions mismatches under the implemented validation criteria.

Spark was executed in local[4] mode inside Docker. These experiments demonstrate single-machine workload scaling rather than multi-node distributed scalability.

## 10. Data Quality and Validation

The project implements:

- SHA-256 source integrity verification.
- Schema validation.
- Business key uniqueness checks.
- Missing value preservation.
- Record reconciliation.
- Invalid record quarantine.
- Primary and foreign key constraints.
- Independent analytical KPI validation.
- Cross-engine result validation.
- Automated warehouse testing.

The recorded end-to-end pipeline completed all seven execution stages successfully, including 17 automated warehouse tests.

## 11. Project Structure

    eurogrid-intelligence/
    |-- config/
    |-- dashboard/
    |-- data/
    |   |-- bronze/
    |   |-- silver/
    |   |-- gold/
    |   |-- quarantine/
    |-- docs/
    |-- evidence/
    |-- infrastructure/
    |   |-- mongodb/
    |-- reports/
    |   |-- figures/
    |-- sql/
    |-- src/
    |   |-- ingestion/
    |   |-- transformation/
    |   |-- warehouse/
    |   |-- metadata/
    |   |-- benchmark/
    |-- tests/
    |-- run_pipeline.py
    |-- pyproject.toml
    |-- uv.lock
    |-- README.md

## 12. Reproducing the Core Pipeline

### Prerequisites

- Python 3.12 and uv
- Git
- Docker for MongoDB and Spark
- Power BI Desktop for interactive reporting
- Original validated source dataset snapshots

### Clone the Repository

    git clone https://github.com/hidella-sand/eurogrid-intelligence.git
    cd eurogrid-intelligence
    uv sync --locked

### Restore the Bronze Source Data

Place the following original source files inside data/bronze/:

- ember_electricity_yearly.csv
- world_bank_population.json
- world_bank_countries.json

Raw and generated datasets are excluded from Git.

The original source snapshots must match the SHA-256 checksums recorded in config/bronze_baseline.json.

Missing World Bank datasets may be downloaded using:

    uv run python src/ingestion/run_bronze.py --fetch-missing

Newly downloaded datasets may differ from the original snapshots. The integrity checks intentionally reject unexpected source versions.

### Execute the Core Pipeline

    uv run python run_pipeline.py

The pipeline performs Bronze verification, Silver transformation, Gold warehouse construction, KPI calculation, anomaly auditing and automated warehouse testing.

### Execute Independent Warehouse Tests

    uv run python -m pytest tests/test_warehouse.py -v

### Generate Synthetic Benchmark Workloads

    uv run python src/benchmark/generate_scaled_data.py

After the DuckDB and Spark benchmark runs have completed, compare and visualise the results using:

    uv run python src/benchmark/compare_engines.py
    uv run python src/benchmark/visualize_benchmark.py

### Open the Power BI Report

Open dashboard/EuroGrid_Intelligence.pbix using Power BI Desktop.

The imported report can be viewed using its saved data. Refreshing the report on another computer may require updating its local Parquet and CSV source paths.

AWS S3 integration, MongoDB and Spark benchmarking are separate from the core pipeline orchestration.

## 13. Security and Governance

The implementation follows principles of source traceability, credential protection, data integrity and reproducibility.

MongoDB uses authenticated access and local loopback port binding.

Cloud credentials and environment-specific configuration must not be committed to GitHub.

Original source values are preserved rather than silently modified to conceal analytical discrepancies.

## 14. Known Limitations

- Historical electricity data coverage varies across countries and years.
- Germany's electricity records before 1990 have incomplete energy-source coverage.
- Three minor generation-share discrepancies require further source-level investigation.
- Synthetic benchmark records have limited data diversity.
- Spark benchmarking uses local execution rather than a distributed cluster.
- DuckDB and Spark results are specific to the tested workloads and execution environment.
- Power BI uses imported data rather than a live cloud connection.
- Plain Parquet storage does not provide transactional lakehouse capabilities.

See the [Final Technical Review](docs/final_technical_review.md) for detailed findings.

## 15. Documentation

- [Implemented Architecture](docs/implemented_architecture.md)
- [Final Technical Review](docs/final_technical_review.md)
- [Initial System Architecture](docs/system_architecture.md)
- [Architecture Decision Records](docs/architecture_decisions.md)
- [Data Warehouse Design](docs/data_warehouse_design.md)
- [Business Requirements and KPIs](docs/business_requirements_and_kpis.md)
- [Data Quality Rules](docs/data_quality_rules.md)
- [Risk Register](docs/risk_register.md)

Initial planning documents are retained for historical traceability. The implemented architecture document takes precedence where earlier design decisions differ.

## 16. Author

Sandeep Hidellarachchi

MSc Computer Science — Big Data and Artificial Intelligence

SRH University, Leipzig, Germany

Module: Big Data and Business Intelligence