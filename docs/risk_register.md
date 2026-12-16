> **Historical planning document:** This document records
> the initial design and planning decisions.
> For the final implemented system, refer to
> [Implemented Architecture](implemented_architecture.md)
> and [Final Technical Review](final_technical_review.md).
> AWS S3 supersedes the original Azure storage decision.

# EuroGrid Intelligence — Project Risk Register

## 1. Purpose

This register identifies technical, analytical,
operational and project management risks.

Likelihood and impact are assessed qualitatively
as Low, Medium or High.

The project author is responsible for monitoring
and managing all identified risks.

## 2. Risk Assessment

| ID | Risk | Likelihood | Impact | Detection | Mitigation | Status |
|---|---|---|---|---|---|---|
| R01 | Double-counting overlapping electricity categories | High | High | Compare category totals against published total generation | Explicit source selection and validated KPI calculations | Control planned |
| R02 | Population double-counting across energy sources | High | High | Grain and aggregation tests | Separate fact tables and country-year KPI table | Control planned |
| R03 | Missing optional emissions measurements | Medium | Medium | Missing-value profiling | Preserve nulls and report coverage | Observed |
| R04 | Missing or ambiguous integration keys | Medium | High | Key validation and join coverage reports | Quarantine invalid keys and preserve valid electricity records | Initial coverage verified |
| R05 | Incorrect removal of negative net imports | Medium | Medium | Source-specific negative-value analysis | Apply category-aware validation rules | Identified |
| R06 | Azure subscription or permission problems | Medium | High | Authentication and upload tests | Maintain local execution fallback | Pending |
| R07 | Incorrect Power BI aggregation or relationships | Medium | High | Compare DAX results against SQL calculations | Explicit measures and single-direction dimension relationships | Control planned |
| R08 | Source schema changes | Medium | High | Required-column and schema checks | Fail safely and update ingestion scripts | Control planned |
| R09 | Java, Spark or Docker compatibility issues | Medium | Medium | Runtime and import tests | Verify versions and isolate supporting components | Pending |
| R10 | Credential exposure in public GitHub repository | Low | High | Review staged files and secret scanning | Ignore secret files and use secure authentication | Initial controls applied |
| R11 | Insufficient implementation time | High | High | Milestone and deadline monitoring | Prioritise the complete local pipeline and dashboard | Active |
| R12 | Unfair processing performance comparison | Medium | Medium | Review benchmark configuration | Use equivalent workloads and document execution conditions | Control planned |
| R13 | Misinterpretation of historical country classifications | Low | Medium | Review metadata semantics | Label current classifications and avoid historical claims | Identified |
| R14 | Misleading historical trends due to changing country coverage | High | High | Report contributing countries by year | Use comparable country sets and disclose changing coverage | Control planned |

## 3. Observed Data Risks

Initial data profiling and integration analysis
established the following:

- 572 EU regional records contain no country ISO code.
- 521 negative values belong exclusively to Net imports.
- 14,342 electricity records are aggregated categories.
- 46 raw population measurements are missing.
- 205 population records have missing integration keys.
- 79 country metadata records represent aggregates.
- All 37 required country metadata keys matched.
- All 1,299 required country-year population keys
  have usable population measurements.

These observations inform the validation rules
and analytical model.

Evidence:

- evidence/01_data_profiling.txt
- evidence/02_integration_analysis.txt

## 4. Fallback Strategy

### Cloud Failure

Continue execution with local Bronze, Silver
and Gold directories.

Document Azure integration as incomplete
if cloud execution cannot be verified.

### MongoDB Failure

Continue the main analytical pipeline using
the original Bronze JSON files.

MongoDB is a supporting demonstration.

### Spark Failure

Retain the working DuckDB pipeline.

Document the actual Spark configuration
problem and any incomplete experiment.

Do not fabricate benchmark results.

### Power BI Cloud Connectivity Failure

Use validated local Gold files as the
Power BI reporting source.

Document the difference between the planned
and implemented connectivity architecture.

### Source Availability Failure

Retain the original downloaded Bronze snapshots.

Record source URLs, acquisition metadata
and file checksums.

## 5. Risk Review Milestones

Review this register after:

- Bronze ingestion implementation
- Silver validation and reconciliation
- Gold warehouse implementation
- Azure integration
- MongoDB demonstration
- Spark benchmark
- Power BI dashboard validation
- Final presentation preparation

## 6. Risk Management Principles

- Prioritise analytical correctness.
- Protect credentials and cloud resources.
- Preserve original data.
- Avoid unnecessary infrastructure.
- Maintain reproducible execution.
- Document actual limitations.
- Never fabricate implementation evidence.
- Distinguish planned and verified capabilities.
