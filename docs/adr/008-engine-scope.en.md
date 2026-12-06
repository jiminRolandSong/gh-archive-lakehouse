# ADR-008: Engines compared = DuckDB + Athena + PostgreSQL

[한국어](008-engine-scope.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16)
- Questions resolved: Q5-1, Q5-2, Q5-3

## Decision
| Engine | Role | Runs on | Cost |
|---|---|---|---|
| DuckDB | Main engine for layout experiments, single-node embedded engine | Laptop | 0 |
| Athena | Pipeline write engine, serverless distributed engine | AWS | $5/TB scanned |
| PostgreSQL | **Row-store baseline**. The same data loaded into ordinary PG (heap) tables for comparison | Laptop (docker) | 0 |

- PostgreSQL **loads the data into native tables** rather than reading Iceberg through pg_lake. pg_lake hands execution to a DuckDB-based server, so the results would effectively be DuckDB's.

## Excluded
- **Trino**: Athena is based on Trino, so the comparison would tell the same story twice.
- **Snowflake**: as the existing pipeline engine it has "before and after" value. But external Iceberg setup (catalog integration, external volume, IAM), credit costs and managing the 60-second minimum billing are too much for the scope, so it is excluded. Snowflake is removed entirely from both the pipeline and the benchmark.

## Consequences
- Snowflake code (`analyses/snowlake_setup/`, the Lambda's `copy_into_snowflake`, the DAG's Snowflake profile, the dbt-snowflake dependency) is removed during the migration phase.
- Benchmark scripts are split into one file per engine, so adding an engine later doesn't change existing code.
