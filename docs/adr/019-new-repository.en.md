# ADR-019: The upgrade happens in a new repository, `gh-archive-lakehouse`

[한국어](019-new-repository.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-22)
- Related: design §3 "what changes from the current architecture", ADR-008, 015 (Snowflake removal and baseline)

## Decision
- Lakehouse and benchmark work happens in a new repository, **`gh-archive-lakehouse`**.
- The existing repository **`gh-archive-dbt` stays as v1 (the Snowflake pipeline).** It is not overwritten.
- The new repository **starts fresh with only the files it needs**. The old commit history is not brought over.
  - The first commit contains the files from v1 **unchanged**, with the v1 commit SHA in the commit message, so later changes show up as diffs.

## Brought over / not brought over (as of v1 commit `f60c448`)

| Brought over (unchanged) | Why |
|---|---|
| `ingestion/lambda_function.py`, `Dockerfile`, `requirements.txt`, `backfill.py` | In phase 3 the Snowflake part is removed and a new Lambda is deployed with Terraform (no import in phase 2, ADR-020) |
| `models/`, `macros/`, `dbt_project.yml`, `packages.yml`, `package-lock.yml`, `profiles.yml.template` | Rewritten for dbt-athena in phase 3. The originals are needed to review the conversion diff |
| `airflow/` | Kept for local development and backfills (ADR-003). **Deleted 2026-11-29** (the daily job runs on MWAA Serverless, ADR-027) |
| `streamlit_app.py`, `insights/` | Only the data source connection changes (no new features) |
| `requirements.txt`, `.gitignore` | Base dependencies. Snowflake dependencies removed in phase 3 |

| Not brought over | Why |
|---|---|
| `analyses/snowlake_setup/` | Snowflake experiment code slated for removal (ADR-008) |
| `docs/screenshots/`, `docs/lineage_graph.png`, v1 README | v1 deliverables. They stay in the v1 repository. The new README only links to v1 |
| `.gitkeep` files for empty folders (`analyses/`, `seeds/`, `snapshots/`, `tests/`, `docs/`) | Created when needed |

## Rationale
- With v1 left intact, "before (Snowflake) and after (Iceberg)" can be shown at the repository level.
- The new repository's history contains only this project's decisions and changes from the start. Easier for reviewers to follow.

## Watch out
- **AWS resources are shared by both repositories.** There is one production Lambda, EventBridge rule and raw S3 bucket.
  - Deploying the new repository's Lambda (S3 upload only) in phase 3 stops v1's Snowflake loading. It is deployed **after measuring the Snowflake baseline (Q1–Q4)** (ADR-015, same order as design §6 phase 3).
  - At that point, add "archived after this date" to the v1 README and consider archiving it on GitHub.
- Scripts and documents created during the phase 1 spike on a local branch of the v1 repository (`phase1-spike`) move to the new repository and are not kept in v1.
