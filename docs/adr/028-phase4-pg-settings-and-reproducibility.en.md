# ADR-028: Decisions before phase 4 (PostgreSQL settings, reproducibility thresholds, engine notation for layout experiments)

[한국어](028-phase4-pg-settings-and-reproducibility.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-29), supplemented by ADR-030 (2026-12-05: 5 cold runs, PG defaults also measured in phase 6, and Decision 1's premise "the defaults spill to temporary files" didn't hold for Q1)
- Questions resolved: design §8 "PG settings (defaults vs tuned)", "reproducibility check threshold", "PG L-scale stop threshold" (postponed to the second round)
- Related: ADR-008, 015 (PG heap and index), ADR-010 (measurement method), ADR-013 (layout experiment engines), ADR-017 (EC2 measurement environment)
- Evidence: `docs/spike/phase1-results.md` §2-3b, `bench/CACHES.md` "not yet resolved", `bench/results/snowflake_native_M_20261128T063423Z.jsonl`

## Decision 1: PostgreSQL is measured with one configuration sized to the server

Values fit the benchmark EC2 (m7i.xlarge: 4 vCPU, 16 GB, gp3) and the condition "one user runs one query at a time". Settings not listed stay at PostgreSQL 16 defaults (including `jit`).

| Setting | Default | Measured | Why |
|---|---|---|---|
| `shared_buffers` | 128MB | **4GB** | 25% of RAM, a common starting value. Full scans of large tables use only a ring buffer (CACHES.md), so this mostly affects indexes |
| `effective_cache_size` | 4GB | **12GB** | 75% of RAM. Only a hint for choosing plans; it allocates no memory |
| `work_mem` | 4MB | **256MB** | With the default, sorts and aggregates spilled to temporary files (S `count(distinct)` about 90 MB). With one session it can be large. 5 parallel workers × hash multiplier 2 × 256 MB ≈ 2.5 GB, within 16 GB |
| `maintenance_work_mem` | 64MB | **1GB** | Index build time is recorded (CLAUDE.md §5-12), so index build memory is sized to the server |
| `max_parallel_workers_per_gather` | 2 | **4** | Uses all 4 vCPUs. DuckDB also uses as many threads as cores by default |
| `random_page_cost` | 4.0 | **1.1** | gp3 is SSD, so random reads aren't much more expensive than sequential reads |
| `effective_io_concurrency` | 1 | **200** | Lets bitmap heap scans prefetch on SSD |

Rules
- **Settings are not changed per query.** The values come from the server size and are not re-picked after seeing results (CLAUDE.md §7 forbids "performance optimization of the code under measurement").
- Values live in `bench/config/postgres.toml` (phase 4 PG runner PR). Each result row records the **actual values** read from `pg_settings` — what the server reports, not the config file.
- DuckDB's defaults (memory limit 80% of RAM, threads = cores) are already sized to the server, so they aren't changed. The actual values (`memory_limit`, `threads`) are recorded in results.
- **The comparison with defaults is done once, for the record.** During the phase 4 EC2 reproducibility check, PG heap × Q1 × M is also run with defaults, and the temporary file reads and writes from `EXPLAIN (ANALYZE, BUFFERS)` are kept. This checks the cause of Q1 cold being about 179 s longer than warm in the spike (`work_mem` suspected). Result rows carry a settings ID (`pg_settings_id = "default"`) and are not put in the engine comparison table.

Rationale
- The defaults (`shared_buffers` 128MB, `work_mem` 4MB) assume a tiny server. Measuring with them would capture **insufficient settings** (spilling to temporary files) rather than storage structure (row heap vs columnar), against this project's goal (explaining differences through storage structure).
- DuckDB uses a lot of memory by default. "Both on defaults" is not an equal condition.
- Officially measuring both defaults and tuned would double the first-round PG measurements (ADR-015 first-round scope).

What we accept
- It isn't the best setting for every query. PG numbers are tied to this configuration, so the settings ID is written in the conditions column of the result tables.
- The effect versus defaults is shown with Q1 only.

## Decision 2: Reproducibility thresholds = local engines 5%, Athena 15% (with a short-query exception)

How it's judged
- Run twice with the same settings (engine, layout, scale, config file). For each (engine, layout, query, cold/warm), compute the median client run time and then `|median1 − median2| ÷ mean of the two medians`.
- It passes if either of the following holds.

| Engine | Allowed deviation | Short-query exception (difference of the two medians) |
|---|---|---|
| DuckDB, PostgreSQL (EC2 local) | **within 5%** | **0.05 s or less** |
| Athena (S3) | **within 15%** | **0.5 s or less** |

- Apart from time, the two runs' **row counts, result hashes and bytes scanned must be identical.** These have no reason to vary, so any difference is a failure regardless of time (bytes scanned only where the engine reports it).

Process rules
- The two runs are on the same EC2, one after the other finishes (not interleaved). "Reproduce on a new EC2" is covered by the phase 7 completion criteria.
- Scope: M scale of the first-round engine comparison (DuckDB, Athena × Q1–Q7, PG heap, index × Q1–Q3).
- Failed cells are not re-run until they pass. The cause is investigated, and failed runs stay in `bench/results/` as they are (CLAUDE.md §5-2).
- A script judges from the result files (CLAUDE.md §5-8). No hand calculations.

Rationale
- In the EC2 spike (DuckDB, PG, M), min and max within one run were within ±2% of the median in every cell. 5% is more generous, yet far smaller than the differences between engines (6–21×).
- Cloud engines vary more because of queues and shared resources. In the Snowflake baseline, variation within the same run was 9–76% warm and 15–119% cold (queries of 0.3–2 s). Athena is also cloud, so the same threshold would keep failing on noise.
- Queries around 0.1 s like Q5 and Q6 jump in % with only tens of ms of variation. Without an absolute-difference exception, the verdict would be driven by noise.

## Decision 3: Align the engine notation for layout experiments with ADR-013

- The design §6 first-round table and CLAUDE.md §9 said "E1, E2, E4, E5 × DuckDB, Athena × S, M". That doesn't match ADR-013 ("the fixed engine is DuckDB; E1 and E4 are also measured on Athena") or CLAUDE.md §6 ("bronze experiments on a DuckDB local copy").
- Following ADR-013, it is corrected to **"E1, E2, E4, E5 × DuckDB, E1, E4 × Athena (S, M)"**. The decision didn't change; the summary notation is corrected.

## Decision 4: The PG L-scale stop threshold is set when the second round starts

- In the first round PG measures only M (ADR-015). Loading L only matters in the second round, so it's decided then from M measurements (COPY 53.7 s, heap 3.1 GB → L estimated at about 4 minutes and 13 GB).
