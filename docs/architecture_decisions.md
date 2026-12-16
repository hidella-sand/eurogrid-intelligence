> **Historical planning document:** This document records
> the initial design and planning decisions.
> For the final implemented system, refer to
> [Implemented Architecture](implemented_architecture.md)
> and [Final Technical Review](final_technical_review.md).
> AWS S3 supersedes the original Azure storage decision.

# EuroGrid Intelligence — Architecture Decision Records

## 1. Purpose

This document records the major architectural decisions,
considered alternatives, justifications and trade-offs
for EuroGrid Intelligence.

Accepted decisions describe the selected design.
They do not imply that implementation is complete.

## ADR-01 — Batch Processing

Status: Accepted

Context:
The source datasets contain historical annual
electricity and population observations.

Alternatives:
- Batch processing
- Micro-batch processing
- Real-time streaming

Decision:
Use batch processing.

Rationale:
The business questions do not require real-time
processing. Batch processing is simpler and
appropriate for the source update frequency.

Consequences:
- Reduced infrastructure complexity.
- Easier reproducibility and testing.
- No real-time analytical capabilities.

## ADR-02 — DuckDB as the Primary Processing Engine

Status: Accepted

Context:
The three raw datasets contain 38,743 records
with a combined volume of approximately 6.39 MB.

Alternatives:
- Pandas
- DuckDB
- Apache Spark
- Hadoop MapReduce

Decision:
Use DuckDB for analytical SQL processing, supported
by Python and Pandas.

Rationale:
The current workload does not require distributed
infrastructure. DuckDB provides efficient analytical
queries and native Parquet integration.

Consequences:
- Low operational overhead.
- Straightforward local execution.
- Limited to single-machine computational resources.
- Larger workloads may require different engines.

## ADR-03 — Medallion Architecture

Status: Accepted

Context:
Raw source data must be preserved while providing
validated and business-ready analytical outputs.

Alternatives:
- Single-layer data storage
- Direct source-to-dashboard integration
- Bronze-Silver-Gold architecture

Decision:
Implement Bronze, Silver and Gold layers with
a separate quarantine mechanism.

Rationale:
Layered storage improves traceability,
reproducibility and separation of responsibilities.

Consequences:
- Easier auditing and troubleshooting.
- Additional storage and transformation stages.
- Greater documentation requirements.

## ADR-04 — Parquet Analytical Storage

Status: Accepted

Context:
Validated datasets and analytical tables require
an efficient storage format.

Alternatives:
- CSV
- JSON
- Parquet
- Delta Lake
- Apache Iceberg

Decision:
Preserve original source formats in Bronze
and use Parquet in Silver and Gold.

Rationale:
Parquet supports columnar storage, compression,
typed schemas and efficient analytical reads.

Consequences:
- Efficient analytical storage and querying.
- Requires compatible processing tools.
- Plain Parquet does not provide transactional
  lakehouse capabilities.

## ADR-05 — Microsoft Azure Cloud Storage

Status: Accepted, deployment pending

Context:
The project should demonstrate cloud object storage
and separation of storage from computational processing.

Alternatives:
- Amazon S3
- Azure Blob Storage
- Azure Data Lake Storage Gen2
- Google Cloud Storage
- Microsoft Fabric

Decision:
Use Azure Data Lake Storage Gen2.

Rationale:
Azure provides suitable cloud storage capabilities,
potential student subscription benefits and
integration with Microsoft Power BI.

Consequences:
- Authenticated cloud storage integration.
- Independent storage scalability.
- Subscription and permissions must be configured.
- Cloud operations may incur costs.
- Local files provide a fallback execution path.

## ADR-06 — MongoDB for Document Storage

Status: Accepted, implementation pending

Context:
World Bank source data is provided as
semi-structured JSON documents.

Alternatives:
- MongoDB
- Redis
- Cassandra
- Relational database
- File-based JSON storage only

Decision:
Use MongoDB as a supporting NoSQL demonstration.

Rationale:
A document database naturally represents nested
JSON-like structures and supports document queries.

Consequences:
- Demonstrates document-oriented data modelling.
- Introduces an additional database service.
- The small source dataset does not inherently
  require a NoSQL database.
- The main analytical pipeline remains independent
  of MongoDB.

## ADR-07 — Fact Constellation Schema

Status: Accepted

Context:
Electricity and population data have
different levels of granularity.

Alternatives:
- Single denormalised table
- Single fact table
- Separate fact tables with shared dimensions

Decision:
Use separate generation and population fact
tables with conformed country and year dimensions.

Create a derived country-year KPI table for
dashboard reporting.

Rationale:
This preserves the correct grain of each source
and prevents population double-counting.

Consequences:
- Clear analytical relationships.
- Consistent business metric definitions.
- Additional tables and relationship management.

## ADR-08 — Natural Keys

Status: Accepted

Context:
Integration analysis confirmed uniqueness
of the required valid business keys.

Alternatives:
- Natural keys
- Generated surrogate keys

Decision:
Use country code, year and electricity source
as the relevant natural keys.

Rationale:
Natural keys simplify integration and are
sufficient for the current modelling requirements.

Consequences:
- Transparent source-to-warehouse mapping.
- Reduced implementation complexity.
- Historical dimension versioning may require
  surrogate keys in future.

## ADR-09 — Microsoft Power BI

Status: Accepted, implementation pending

Context:
The project requires an interactive analytical
dashboard and consistent business metrics.

Alternatives:
- Power BI
- Tableau
- Looker Studio
- Streamlit

Decision:
Use Microsoft Power BI Desktop.

Rationale:
Power BI supports dimensional modelling,
DAX measures, interactive visualisations and
connectivity to analytical data sources.

Consequences:
- Professional Business Intelligence reporting.
- Requires a suitable Power BI environment.
- Online sharing may have licensing requirements.
- Local Gold files provide a reporting fallback.

## ADR-10 — Separate Apache Spark Experiment

Status: Accepted, implementation pending

Context:
Distributed processing is an important module topic,
but the operational dataset is relatively small.

Alternatives:
- Spark-only pipeline
- Full Hadoop cluster
- DuckDB pipeline with a separate Spark benchmark

Decision:
Use DuckDB for the core pipeline and Apache Spark
for a controlled scalability experiment.

Rationale:
This allows distributed processing concepts to
be demonstrated without unnecessarily increasing
the complexity of the main pipeline.

Consequences:
- Clear comparison of processing approaches.
- Spark startup and coordination overhead may
  outweigh benefits for small datasets.
- Local Spark execution must not be described
  as a multi-node distributed cluster.

## ADR-11 — Hybrid Local-Cloud Architecture

Status: Accepted, deployment pending

Context:
Cloud integration is desirable, but cloud compute
is not necessary for the current workload.

Alternatives:
- Fully local execution
- Fully cloud-based execution
- Hybrid local-cloud execution

Decision:
Execute processing locally and integrate
Azure for cloud data storage.

Rationale:
This separates storage and compute while
minimising infrastructure costs and complexity.

Consequences:
- Reduced dependence on cloud compute services.
- Requires controlled file synchronisation.
- Cloud connectivity may be unavailable.
- The local pipeline remains independently executable.

## ADR-12 — Reproducible Development Environment

Status: Accepted, initial setup implemented

Context:
The project must be reproducible and maintain
a traceable development history.

Alternatives:
- Manual Python package installation
- pip and requirements.txt
- Conda
- uv with dependency locking

Decision:
Use Python 3.12, uv, VS Code and GitHub.

Rationale:
Dependency locking supports consistent environment
recreation, while Git provides version control.

Consequences:
- Reproducible dependency management.
- Clear project history.
- External runtime requirements such as Java
  and Docker must be documented separately.

## 2. Decision Review Policy

Architectural decisions may be revised when:

- New data quality problems are discovered.
- Dataset volume increases.
- Business requirements change.
- Technology compatibility issues arise.
- Cloud subscription or cost constraints change.

Any significant revision should be documented
with its reasoning and consequences.
