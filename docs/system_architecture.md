> **Historical planning document:** This document records
> the initial design and planning decisions.
> For the final implemented system, refer to
> [Implemented Architecture](implemented_architecture.md)
> and [Final Technical Review](final_technical_review.md).
> AWS S3 supersedes the original Azure storage decision.

# EuroGrid Intelligence — System Architecture

## 1. Project Overview

EuroGrid Intelligence is an end-to-end Big Data and
Business Intelligence platform for analysing electricity
generation and renewable energy transition across
37 European countries and economies.

The observed source period is 1985–2025, although
historical coverage varies between countries.

The platform integrates three datasets from two
independent data providers: Ember and the World Bank.

## 2. Business Objective

The platform supports energy analysts and policymakers
in comparing electricity generation patterns,
renewable energy adoption, fossil fuel dependence,
generation per capita and carbon emissions.

## 3. Architecture Status

This document describes the target architecture.

Completed components:

- GitHub repository and development environment
- Initial source data acquisition
- Exploratory data profiling
- Integration feasibility analysis
- Formal data quality contract

Remaining components are proposed until their
implementation and execution have been verified.

## 4. Architecture Diagram

```mermaid
flowchart TD

    subgraph Sources["External Data Sources"]
        A["Ember Electricity - CSV"]
        B["World Bank Population - REST API"]
        C["World Bank Countries - REST API"]
    end

    D["Python Batch Data Ingestion"]

    A --> D
    B --> D
    C --> D

    E["Local Bronze - Original Source Files"]
    D --> E

    subgraph Cloud["Microsoft Azure ADLS Gen2"]
        F["Cloud Bronze"]
        G["Cloud Silver"]
        H["Cloud Gold"]
        I["Cloud Quarantine"]
        J["Metadata and Quality Reports"]
    end

    E -->|Authenticated Upload| F

    subgraph Local["Local Processing Environment"]
        K["DuckDB and Python"]
        L["Data Quality Validation"]
        M["Local Silver - Parquet"]
        N["Quarantined Records"]
        O["SQL Dimensional Modelling"]
        P["Local Gold - Analytical Tables"]
        Q["MongoDB - Raw JSON Documents"]
        R["Apache Spark - Benchmark"]
        S["Data Quality Report"]
    end

    F -->|Authenticated Read or Download| K
    E -->|Local Execution Path| K
    E -->|World Bank JSON| Q
    K --> L

    L -->|Accepted| M
    L -->|Rejected| N
    L -->|Quality and Scope Counts| S

    M --> G
    N --> I
    S --> J

    M --> O
    O --> P
    P --> H

    M -.-> R

    T["Power BI Semantic Model"]
    U["Interactive BI Dashboard"]
    V["Business Insights"]

    H -->|Authenticated Read| T
    T --> U
    U --> V

    classDef bronze fill:#f3dcc3,stroke:#b87333,color:#333
    classDef silver fill:#e5e7eb,stroke:#9ca3af,color:#333
    classDef gold fill:#f5e8b0,stroke:#b39532,color:#333
    classDef reject fill:#fce0e0,stroke:#c65b51,color:#333
    classDef cloud fill:#dceeff,stroke:#0078d4,color:#333

    class E,F bronze
    class G,M silver
    class H,P gold
    class I,N reject
    class J cloud
```

## 5. Architecture Layers

### 5.1 Data Sources

Ember provides historical electricity measurements.

World Bank provides population observations and
country reference metadata.

The initial source inventory contains:

| Dataset | Records | Format |
|---|---:|---|
| Ember electricity | 27,541 | CSV |
| World Bank population | 10,906 | JSON |
| World Bank countries | 296 | JSON |
| Total | 38,743 | Mixed |

The combined raw source volume is approximately
6.39 MB.

### 5.2 Data Ingestion

Python is used for batch-based data acquisition
and ingestion.

The World Bank datasets are retrieved through
public REST APIs.

HTTP responses and record counts are validated
before the original JSON is stored.

The Ember dataset is initially acquired from
the official source as a CSV file.

### 5.3 Bronze Layer

Bronze preserves original source files without
applying business transformations.

Local Bronze files provide a reproducible local
execution path.

The proposed cloud Bronze layer will store copies
of the original datasets in Azure.

### 5.4 Processing Engine

DuckDB is the primary analytical processing engine.

Python and Pandas support data profiling, JSON
normalisation and pipeline automation.

The dataset is sufficiently small for single-machine
processing.

A full distributed cluster is not justified for
the current production workload.

### 5.5 Silver Layer

Silver contains cleaned, standardised and
validated analytical data.

Parquet is selected as the analytical file format.

Transformation and validation follow the rules
defined in docs/data_quality_rules.md.

### 5.6 Quarantine and Scope Exclusions

Invalid records are separated into quarantine
with validation failure reasons.

Valid records outside the analytical scope are
classified separately as scope exclusions.

Each source record receives one final status.

Input = Accepted + Excluded + Quarantined

### 5.7 Gold Layer

Gold contains business-ready analytical tables.

The proposed dimensional model includes:

- fact_generation
- fact_population
- dim_country
- dim_year
- dim_energy_source

Additional country-year KPI tables may be created
to simplify reporting and prevent double-counting.

The final table grains and relationships will be
defined in the data warehouse design document.

### 5.8 Cloud Storage

Microsoft Azure Data Lake Storage Gen2 is the
selected cloud storage solution.

Proposed storage areas:

- bronze
- silver
- gold
- quarantine
- metadata

Cloud storage will use authenticated access.

Public anonymous data access will be disabled.

The primary processing workload remains local.

Azure deployment depends on subscription
availability and successful configuration.

### 5.9 NoSQL Integration

MongoDB will demonstrate document-oriented
storage of semi-structured World Bank data.

It is a supporting component rather than the
primary analytical database.

MongoDB is planned to run locally using Docker.

### 5.10 Apache Spark

Apache Spark will demonstrate parallel data
processing and scalability concepts.

Equivalent analytical workloads will be compared
between DuckDB and Spark.

Execution results, dataset sizes, hardware and
timings will be documented.

Local Spark execution will not be represented
as a multi-node distributed cluster.

### 5.11 Business Intelligence

Microsoft Power BI will consume business-ready
Gold datasets.

The proposed reporting pages are:

- European electricity overview
- Country comparison
- Renewable energy transition analysis

KPI definitions will be documented separately.

Authenticated Azure connectivity will be tested.
Local Gold files provide a fallback reporting source.

## 6. Cross-Cutting Concerns

The system incorporates:

- Data quality
- Data governance
- Data lineage
- Security
- Source attribution
- Reproducibility
- Automated testing
- Version control
- Documentation
- Performance evaluation

## 7. Architecture Classification

The proposed system is a hybrid local-cloud,
batch-oriented analytical architecture.

Cloud storage and computational processing
are separated.

The project implements a Medallion-style data
lake architecture.

Plain Parquet storage does not provide the full
transactional capabilities of a Delta Lake or
Apache Iceberg lakehouse.

## 8. Scalability Strategy

The current dataset is suitable for single-machine
analytical processing.

Future scalability options include:

- Partitioned datasets
- Additional historical and monthly data
- Distributed Apache Spark processing
- Cloud-managed compute
- Transactional lakehouse table formats

These are potential extensions, not implemented
capabilities of the current system.

## 9. Design Principles

1. Prefer simple and justified technology choices.
2. Preserve original source data.
3. Validate data before analytical processing.
4. Prevent silent record loss and double-counting.
5. Define analytical table grain explicitly.
6. Separate storage from computation.
7. Protect credentials and cloud resources.
8. Prioritise reproducibility and business value.
9. Document limitations and architectural trade-offs.
10. Distinguish planned and implemented capabilities.
