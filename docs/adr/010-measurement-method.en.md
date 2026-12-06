# ADR-010: Measurement method (caches, repetitions, representative value)

[한국어](010-measurement-method.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16)
- Questions resolved: Q3-4, Q3-5

## Decision
- **Measure both cold and warm.**
  - Cold: the first run with engine and OS caches empty ("opening the dashboard for the first time")
  - Warm: repeated runs in the same session ("looking at the same screen again")
- **Repetitions**: 3 cold / warm discards 1 warm-up run, then 5 runs
- **Representative value**: median. Min and max are recorded too.
- **Query order**: shuffled randomly each round (removes the effect of one query warming up the next).
- Engines never run at the same time.

## Rules (no exceptions)
- **Result caches are off in every measurement.** (A feature that reuses the query's answer itself. With it on, the engine answers without reading anything and the measurement is meaningless.)
- How to create a cold state for each engine is checked in phase 1 and recorded in `bench/CACHES.md`.
  - Expected: DuckDB a new process, PostgreSQL a container restart + dropping the OS page cache, Athena turning off result reuse (Athena has almost no user-controllable data cache)

## Rationale
- Measuring only warm runs would favor the laptop engines over Athena, which has almost no cache, and distort the comparison.
- The median is robust to temporary spikes such as interference from other processes.
