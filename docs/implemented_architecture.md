# EuroGrid Intelligence — Implemented Architecture

## 1. Architecture Overview

EuroGrid Intelligence implements a hybrid local-cloud, batch-oriented Big Data and Business Intelligence architecture for European electricity generation and energy transition analytics.

The system separates data acquisition, storage, transformation, analytical processing, metadata management and business intelligence reporting.

## 2. Implemented Technology Stack

| Component | Technology |
|---|---|
| Development language | Python 3.12 |
| Dependency management | uv |
| Electricity data | Ember |
| Population and country metadata | World Bank |
| Data architecture | Medallion architecture |
| Analytical file format | Apache Parquet |
| Analytical database | DuckDB |
| Cloud object storage | AWS S3 |
| NoSQL database | MongoDB 8.0 |
| Containerisation | Docker |
| Parallel data processing | Apache Spark |
| Dimensional modelling | Fact constellation schema |
| Business intelligence | Microsoft Power BI |
| Version control | Git and GitHub |

## 3. Data Processing Architecture

The Bronze layer preserves acquired source data and ingestion metadata.

The Silver layer performs cleaning, standardisation, integration and data-quality validation. Invalid records can be separated into quarantine storage.

The Gold layer contains business-ready dimension tables, fact tables and derived country-year KPIs.

DuckDB supports analytical processing and warehouse construction.

AWS S3 provides cloud object storage, while MongoDB provides supporting document-oriented metadata storage.

Power BI imports local Gold-layer Parquet datasets and benchmark comparison results.

## 4. Dimensional Model

The implemented warehouse uses a fact constellation, also known as a galaxy schema.

Dimension tables:

- dim_country
- dim_year
- dim_energy_source

Fact and analytical tables:

- fact_generation
- fact_population
- agg_country_year_kpis

The generation and population fact tables share conformed country and year dimensions while retaining their individual levels of granularity.

The benchmark comparison table is maintained separately from the electricity analytical model.

## 5. Scalability Experiment

DuckDB and Apache Spark were evaluated using equivalent analytical workloads at four scale factors: 1x, 10x, 100x and 1000x.

The maximum synthetic workload contained 24,386,000 records.

Cross-engine validation confirmed 795 matching result groups per workload, with no detected count, generation or emissions mismatches under the implemented validation criteria.

Spark was executed in local mode inside Docker. Multi-node distributed execution was not implemented.

## 6. Business Intelligence Layer

The Power BI report contains five interactive pages:

1. Executive Overview
2. Renewable Energy Transition
3. Country Comparison
4. Emissions and Sustainability
5. Big Data Performance

The report uses dimensional relationships, DAX measures, interactive slicers, historical trends, country rankings and benchmark visualisations.

## 7. Changes from the Initial Architecture

The original architecture selected Microsoft Azure Data Lake Storage Gen2 as the proposed cloud storage technology.

During implementation, AWS S3 was selected instead. AWS S3 therefore supersedes the earlier Azure storage decision recorded in ADR-05.

The final Power BI implementation was expanded from three proposed report pages to five.

Power BI uses local analytical files rather than a direct Azure or AWS connection.

The original planning documents are retained to preserve the architectural decision history. This document describes the implemented system and takes precedence where earlier documents differ.

## 8. Architectural Limitations

- Processing is batch-oriented rather than real-time.
- Spark benchmarking uses single-machine parallel processing rather than a distributed cluster.
- Benchmark expansion uses replicated synthetic records.
- Parquet storage does not provide transactional lakehouse capabilities.
- Historical source coverage varies between countries and years.
- Power BI uses imported data rather than a live cloud connection.

Detailed data-quality findings and experimental limitations are documented in final_technical_review.md.


## 9. Overall System Architecture

```mermaid
flowchart TD
    A[Ember Electricity Data] --> D[Python Data Ingestion]
    B[World Bank Population] --> D
    C[World Bank Country Metadata] --> D

    D --> E[Bronze Layer]
    E --> F[Silver Layer]
    F --> G[Gold Layer - DuckDB Warehouse]
    F --> Q[Quarantine]
    G --> H[Gold Parquet Tables]

    H --> I[Power BI Desktop]
    H --> J[Synthetic Workloads]

    J --> K[DuckDB Benchmark]
    J --> L[Apache Spark - Local Docker]

    K --> M[Cross-Engine Validation]
    L --> M
    M --> N[Benchmark Comparison CSV]
    N --> I

    E -.-> S[AWS S3 Cloud Storage]
    F -.-> S
    G -.-> S
    D -.-> T[MongoDB Metadata Storage]

    I --> U[Five Interactive Report Pages]

    style E fill:#A56B42,color:#fff
    style F fill:#64748B,color:#fff
    style G fill:#D4AF37,color:#000
    style I fill:#F2C811,color:#000
    style S fill:#E07832,color:#fff
    style T fill:#16865D,color:#fff
```

## 10. Medallion Data Processing Pipeline

```mermaid
flowchart TD
    A[External Data Sources] --> B[Bronze - Raw Data]
    B --> C[Silver - Cleaning and Validation]
    C --> D[Quarantine Invalid Records]
    C --> E[Gold - Business Ready Data]
    E --> F[Dimensions and Fact Tables]
    F --> G[Country-Year KPIs]
    G --> H[Warehouse Validation]
    H --> I[Power BI Analytics]
    F --> J[Scalability Experiments]

    style B fill:#A56B42,color:#fff
    style C fill:#64748B,color:#fff
    style E fill:#D4AF37,color:#000
    style D fill:#B94B50,color:#fff
    style I fill:#F2C811,color:#000
```

## 11. Implemented Dimensional Model

![Power BI Dimensional Model](../evidence/13_powerbi_dimensional_model.png)

The implemented fact constellation uses shared country and year
dimensions, separate generation and population fact tables,
and a derived country-year KPI table.
