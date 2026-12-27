# ADR-035: Add a benchmark results tab to the dashboard

[한국어](035-benchmark-tab.md) · English (translation; the Korean version is the source)

- Status: Proposed (2026-12-27, accepted when this PR is merged)
- Supplements: ADR-026 (Streamlit reads only S3 `exports/`). Makes one exception to "no new Streamlit features" in CLAUDE.md §7
- Related: ADR-032 (direction confirmed), ADR-033 (second round)

## Background
The benchmark is the main subject of this project, but the live dashboard only shows the pipeline's output. Someone who opens the link can't see the measurements.

## Decision
1. **Add one `Benchmark` tab, in first position.** It shows only the second-round results (2026-12-26): 4 key results, the engine comparison and 6 layout experiments. It runs no new measurements or queries.
2. **It reads one JSON file in the repository.** `bench/report/dashboard_data.py` builds `bench/report/output/second_round/dashboard.json` from the result files, using the same calculation functions as the phase 5 and 6 reports. A test fails if the committed file differs from the result files.
3. **The screen follows the same judgment rules as the reports.** A fastest engine is named only if it led by more than 1.3× in both rounds. For unstable cells, ratios are given only as a range over the rounds, or the cell says "Not confirmed" (ADR-032).
4. This tab is the only exception. Other new Streamlit features stay out of scope.

| Option | Why rejected |
|---|---|
| The daily job also writes it to S3 `exports/` | Measurements don't change daily, and it would tie the daily job to the benchmark |
| The app calculates from `bench/results/` | Puts report calculations in the app and rereads the result files on every visit |
| Show the report PNGs as they are | No way to choose scale and cache state, and they don't fit a dark screen |

## Consequences
- AWS permissions, costs and the daily job don't change. The tab works even if S3 can't be read.
- The engine chart uses dots, because a log axis has no zero and bar length would mean nothing. The report PNGs don't change.
- After a new measurement, change the session constants in `dashboard_data.py` and rebuild the file. The cause explanations in `streamlit_benchmark_text.py` are written by hand, so update them too if a conclusion changes.
