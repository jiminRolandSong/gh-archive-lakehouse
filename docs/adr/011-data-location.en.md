# ADR-011: Data location per engine (separating the network variable)

[한국어](011-data-location.md) · English (translation; the Korean version is the source)

- Status: **Partly superseded (2026-11-22).** Per ADR-017, "local" for DuckDB and PostgreSQL means **the benchmark EC2's local disk**, not the laptop. The principle of separating the network variable, the one-time "local vs S3" comparison and recording the data location column remain valid.
- Questions resolved: Q3-6

## Decision
- **Default**: DuckDB and PostgreSQL read a local copy on ~~the laptop~~ **the benchmark EC2**. Athena reads S3.
  - PostgreSQL loads data onto its own disk, so it is always local.
- **One extra measurement**: run the same query in DuckDB against "the local copy" and "S3 directly" and report the share of latency taken by the network. (After ADR-017: in-region network)
- Every result records a **data location column** (local / s3 + region).

## Options considered
| Option | Why rejected |
|---|---|
| Local copy only | The difference in conditions versus the cloud engine can't be explained with numbers |
| Run local engines on EC2 | ~~Hourly charges and the operational burden of starting and stopping. Inefficient at 5–8 hours a week~~ → reconsidered and adopted on 2026-11-22 (ADR-017: created only when measuring + auto shutdown + destroy reduce the burden) |

## Rationale
- Comparing DuckDB reading S3 over home internet with Athena inside AWS would measure the network, not the engine.
- The question "how did you make it fair?" can be answered with the network share as a number.
