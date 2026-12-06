# ADR-015: External review changes (dbt frequency, PG indexes, Snowflake baseline, scope tiers)

[한국어](015-review-adjustments.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16)
- ADRs changed: 003, 007, 008, 009, 011, 013

## 1. dbt build = once a day (changes ADR-003, 007)
- The dashboard and the Claude insights are both daily, so hourly runs aren't needed.
- Gains: Athena cost, small files and MERGE delete files all go down. The MWAA Serverless spike item "does it finish within 60 minutes" disappears.
- Cost: small files no longer appear naturally, so **E2 builds a separate variant table written in hourly pieces** (changes ADR-013). Control actually becomes easier.
- Daily order: dbt build (incremental) → OPTIMIZE (yesterday's partition) → VACUUM (7 days) → Claude insights

## 2. Orchestration fallback (adds to ADR-003)
- The default stays MWAA Serverless (conditional). If the spike fails, the fallback is **scheduled GitHub Actions**.
- Alternative considered: Step Functions. Rejected because Step Functions can't run dbt itself, so another place to run it (ECS or Lambda) is needed.

## 3. Add a PostgreSQL index version (changes ADR-008)
- PG is measured with two layouts: **heap (no indexes)** and **index (`created_at` BRIN, `repo_id` B-tree)**.
- Index build time and size are recorded.
- Rationale: measuring only the heap makes PG look unfairly slow. BRIN records the value range per block and skips blocks, the same principle as Iceberg's per-file min/max statistics. "How far can a row store keep up with the same trick" becomes the core of the DBRE story.

## 4. Snowflake native baseline (changes ADR-008)
- **Before removing Snowflake**, measure Q1–Q4 once on the existing native tables and record it (engine=snowflake_native).
- Shown as a "previous architecture" baseline, separate from the engine comparison table.
- X-Small warehouse, measured in one session (60-second minimum billing). Result cache off.
- A comparison where Snowflake reads Iceberg directly (catalog integration) is postponed to the second round.
- To check in phase 1: account status (paid/trial), and whether October 2026 data is complete in Snowflake. If a range is missing, measure the S-scale baseline only on the available dates.

## 5. Risk that silver is too small (adds to ADR-009)
- With 7 columns, even L (30 days) may be 1–2 GB. Then every engine is similarly fast and there's no difference to explain.
- Judged from the phase 1 size measurements: "too small" if silver L is much smaller than laptop memory and engine time differences at M are at the level of measurement error.
- Alternatives (one or a combination): ① run the scale experiment on bronze ② extend the fixed period to several months ③ center the results on scan volume and cost differences instead of time
- **Judgment (2026-11-28, phase 1): not too small → no alternative needed.** ① silver L about 2.4 GB < 16 GB RAM (met). ② At M (07-20 to 26, silver 545 MB, 27.8M rows), temporary Q1–Q3 on EC2 m7i.xlarge: DuckDB warm 1.6–2.9 s, PostgreSQL (default settings, heap 3.1 GB) warm 9.8–61.3 s. 6–21× between engines (up to 74× cold), run-to-run variation within 2%, so not at the level of measurement error. Results of the two engines match. Evidence: `docs/spike/phase1-results.md` "silver criterion ②".

## 6. Record transfer costs (adds to ADR-011)
- The data transfer charge for downloading the local copy from S3 is included in the experiment cost.

## 7. First / second scope tiers (new)
| | First round (enough on its own for a portfolio) | Second round |
|---|---|---|
| Pipeline | Phase 3 complete | — |
| Layout experiments | E1, E2, E4, E5 × DuckDB, Athena × S, M | E3, L scale |
| Engine comparison | DuckDB, Athena × Q1–Q7 × S, M + PG (heap, index) × Q1–Q3 × M | PG all queries and scales, L |
| Baseline | Snowflake native × Q1–Q4 | Snowflake reading Iceberg |

- The reviewer's original proposal postponed the whole PG engine comparison to the second round. But the PG index comparison is the experiment closest to the target role (DBRE), so it is **included narrowly in the first round**.
- If silver is judged too small, the first-round scale range is adjusted to the chosen alternative.
- Second-round work doesn't start before the first round is complete.
