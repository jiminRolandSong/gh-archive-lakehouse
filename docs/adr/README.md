# Architecture Decision Records

Every design decision in this project, with the options that were rejected and why.
The Korean files are the source; the `.en.md` files are English translations.

이 프로젝트의 설계 결정과 버린 대안, 그 이유입니다. 한국어 파일이 원본이고 `.en.md`는 영어 번역입니다.

| ADR | Decision | English | 한국어 |
|---|---|---|---|
| ADR-001 | Write engine = Athena, catalog = Glue, compaction = Athena OPTIMIZE | [English](001-write-engine-athena.en.md) | [한국어](001-write-engine-athena.md) |
| ADR-002 | Ingestion trigger = EventBridge → Lambda (separated from Airflow) | [English](002-ingestion-eventbridge.en.md) | [한국어](002-ingestion-eventbridge.md) |
| ADR-003 | Transform orchestration = MWAA Serverless + private VPC + NAT instance | [English](003-transform-orchestration-mwaa-serverless.en.md) | [한국어](003-transform-orchestration-mwaa-serverless.md) |
| ADR-004 | Table layers = bronze + silver (+ existing marts as gold) | [English](004-schema-bronze-silver.en.md) | [한국어](004-schema-bronze-silver.md) |
| ADR-005 | Benchmark query source = 4 existing marts + mechanism queries | [English](005-benchmark-query-source.en.md) | [한국어](005-benchmark-query-source.md) |
| ADR-006 | silver schema, PR label table, partition key | [English](006-silver-schema-and-partition.en.md) | [한국어](006-silver-schema-and-partition.md) |
| ADR-007 | Sorting, compaction, snapshot retention, incremental method | [English](007-sort-compaction-snapshots.en.md) | [한국어](007-sort-compaction-snapshots.md) |
| ADR-008 | Engines compared = DuckDB + Athena + PostgreSQL | [English](008-engine-scope.en.md) | [한국어](008-engine-scope.md) |
| ADR-009 | Four data scales, fixed period = October 2026 (partly superseded by ADR-016) | [English](009-data-scale-and-period.en.md) | [한국어](009-data-scale-and-period.md) |
| ADR-010 | Measurement method (caches, repetitions, representative value) | [English](010-measurement-method.en.md) | [한국어](010-measurement-method.md) |
| ADR-011 | Data location per engine (separating the network variable) (partly superseded by ADR-017) | [English](011-data-location.en.md) | [한국어](011-data-location.md) |
| ADR-012 | Laptop engine cost = shown as converted cloud cost (partly superseded by ADR-017) | [English](012-local-engine-cost.en.md) | [한국어](012-local-engine-cost.md) |
| ADR-013 | Layout experiment scope = E1–E5 (E6 excluded) | [English](013-experiment-scope.en.md) | [한국어](013-experiment-scope.md) |
| ADR-014 | Benchmark query set v1 = 7 queries | [English](014-query-set-v1.en.md) | [한국어](014-query-set-v1.md) |
| ADR-015 | External review changes (dbt frequency, PG indexes, Snowflake baseline, scope tiers) | [English](015-review-adjustments.en.md) | [한국어](015-review-adjustments.md) |
| ADR-016 | Fixed period changed to July 2026, Q4 definition changed to "PRs per label" | [English](016-period-july-and-q4-definition.en.md) | [한국어](016-period-july-and-q4-definition.md) |
| ADR-017 | Develop on the laptop, measure officially on EC2 (created only when measuring) | [English](017-benchmark-environment-ec2.en.md) | [한국어](017-benchmark-environment-ec2.md) |
| ADR-018 | The phase 1 AWS spike uses temporary Terraform | [English](018-spike-terraform.en.md) | [한국어](018-spike-terraform.md) |
| ADR-019 | The upgrade happens in a new repository, `gh-archive-lakehouse` | [English](019-new-repository.en.md) | [한국어](019-new-repository.md) |
| ADR-020 | Phase 2 Terraform baseline (state storage, scope of importing existing resources) | [English](020-phase2-terraform-baseline.en.md) | [한국어](020-phase2-terraform-baseline.md) |
| ADR-021 | Benchmark query adjustments (Q1 ranking, Q2 daily cohort, Q3 previous-day comparison), integer result columns only | [English](021-query-adjustments-m-scale.en.md) | [한국어](021-query-adjustments-m-scale.md) |
| ADR-022 | dbt-athena incremental implementation (replace a date range), raw external table, silver_pr_labels partitioning | [English](022-dbt-athena-incremental.en.md) | [한국어](022-dbt-athena-incremental.md) |
| ADR-023 | gold marts = latest 90 days, rules for porting the v1 marts to Athena | [English](023-gold-window.en.md) | [한국어](023-gold-window.md) |
| ADR-024 | Daily workflow (MWAA Serverless): tasks, deployment, alerts | [English](024-daily-workflow.en.md) | [한국어](024-daily-workflow.md) |
| ADR-025 | Daily insights = Athena gold → Claude API → S3 JSON, key in SSM | [English](025-daily-insights.en.md) | [한국어](025-daily-insights.md) |
| ADR-026 | Streamlit reads only the JSON the daily job exports to S3 (option B) | [English](026-streamlit-reads-exports.en.md) | [한국어](026-streamlit-reads-exports.md) |
| ADR-027 | Remove Snowflake (phase 3 step 7) | [English](027-remove-snowflake.en.md) | [한국어](027-remove-snowflake.md) |
| ADR-028 | Decisions before phase 4 (PostgreSQL settings, reproducibility thresholds, engine notation for layout experiments) | [English](028-phase4-pg-settings-and-reproducibility.en.md) | [한국어](028-phase4-pg-settings-and-reproducibility.md) |
| ADR-029 | Fixed benchmark tables per scale, runner file names, shape of Q5–Q7 | [English](029-benchmark-scale-tables.en.md) | [한국어](029-benchmark-scale-tables.md) |
| ADR-030 | Handling reproducibility results, PostgreSQL settings supplement, 5 cold runs (phase 4 wrap-up) | [English](030-reproducibility-and-pg-settings-revisited.en.md) | [한국어](030-reproducibility-and-pg-settings-revisited.md) |
| ADR-031 | Phase 5 layout experiment variant tables, E5 query location, DuckDB scan evidence | [English](031-phase5-layout-experiments.en.md) | [한국어](031-phase5-layout-experiments.md) |
| ADR-032 | A "direction confirmed" rule for unstable cells; reproducibility thresholds unchanged | [English](032-direction-only-conclusions.en.md) | [한국어](032-direction-only-conclusions.md) |
| ADR-033 | Second-round measurements start with judgment rules fixed in advance (pre-registration) | [English](033-second-round-preregistration.en.md) | [한국어](033-second-round-preregistration.md) |
| ADR-034 | Rename the gold mart `mart_language_trends` to `mart_activity_trends` (the Q3 query ID stays) | [English](034-rename-activity-trends-mart.en.md) | [한국어](034-rename-activity-trends-mart.md) |
| ADR-035 | Add a benchmark results tab to the dashboard, read from a JSON file in the repository | [English](035-benchmark-tab.en.md) | [한국어](035-benchmark-tab.md) |
| ADR-036 | Watch the pipeline and the gold marts in Grafana Cloud, through a read-only role without access keys | [English](036-grafana-dashboards.en.md) | [한국어](036-grafana-dashboards.md) |
| ADR-037 | Let the dashboard show insights from past dates with a date picker | [English](037-past-insights.en.md) | [한국어](037-past-insights.md) |
