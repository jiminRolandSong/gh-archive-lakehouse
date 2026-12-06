# ADR-001: Write engine = Athena, catalog = Glue, compaction = Athena OPTIMIZE

[한국어](001-write-engine-athena.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16)
- Questions resolved: Q1-3 / Q2-6 (write engine), Q2-4 (catalog), Q2-7 (engine for compaction and snapshot expiry)

## Decision
- dbt writes Iceberg tables with **dbt-athena**.
- The catalog is the **AWS Glue Data Catalog**.
- Compaction runs with Athena `OPTIMIZE ... REWRITE DATA USING BIN_PACK`, and snapshot cleanup with Athena `VACUUM`.
- The "local first" principle **applies to the experiments**. The main engine for layout experiments is DuckDB, repeated for free on a local copy.

## Options considered
| Option | Pros | Why rejected |
|---|---|---|
| Trino (local docker) | Local and free, mature Iceberg support, can compact | JVM configuration and memory burden. More settings to explain in review |
| DuckDB | Lightest and simplest | Writing needs a REST catalog, dbt integration is dbt v2 only, and partitioned tables had DELETE/UPDATE limits (as of late 2025). Compaction support unconfirmed. Too much uncertainty while learning Iceberg for the first time |
| Athena | Most mature Iceberg support in dbt-athena. Compaction and snapshot cleanup in SQL. Glue settles the catalog decision too | Chosen |

## Rationale
1. This is my first time with Iceberg, so I limit the number of technologies learned at once. When something breaks, the cause should be easy to isolate.
2. The cost is negligible: $5/TB scanned with a 10 MB minimum per query. A daily increment costs about 1 cent per run, and a workgroup scan limit plus Budgets alerts guard against mistakes.
3. Athena, Snowflake and DuckDB can all read Glue, which fits the engine comparison.

## Costs
- Pipeline development and CI need AWS access (CI uses OIDC).
- The local development loop is slower. Mitigated by developing on XS-scale (one hour) data.

## When to revisit
- When reproducing without an AWS account becomes the top goal
- When the limits above are confirmed fixed in a newer DuckDB. Most dbt model SQL can be reused, so switching costs little.
