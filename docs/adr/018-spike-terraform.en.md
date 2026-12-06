# ADR-018: The phase 1 AWS spike uses temporary Terraform

[한국어](018-spike-terraform.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-22)
- Related: CLAUDE.md §6 ("cloud resources only through Terraform"), design §7 #1–3, 6, 7, 10, 11, 12, ADR-017

## Problem
Some phase 1 spike items need AWS (MWAA Serverless, Athena MERGE and OPTIMIZE, CTAS sorting, checking S3 raw, EC2 cold state). But resources may only be created with Terraform, and Terraform is phase 2 work, so the two block each other.

## Decision
- In phase 1, create **minimal spike Terraform** in `infra/terraform/spike/`.
  - Scope: only what the spike needs. S3 bucket (or a reference to an existing one), Glue DB, Athena workgroup (per-query scan limit), benchmark EC2 (ADR-017 spec), required IAM, resources for checking MWAA Serverless.
  - `terraform destroy` once the checks are done. Existing production resources (Lambda, EventBridge, raw bucket) are not touched.
- When writing the official phase 2 Terraform, reusable parts are moved over and `spike/` is deleted.
  - Done (2026-11-28, phase 2 PR 3): EC2, network and user data moved to `infra/terraform/main/` (`create_bench_ec2`) and `spike/` deleted. The MWAA check code is reused in phase 3 (still in git history).
- `apply`/`destroy` are run by a person (CLAUDE.md §6).

## Options considered
| Option | Why rejected |
|---|---|
| Postpone AWS items until after phase 2 Terraform | ADR-003 (whether to adopt MWAA) would be settled late, and items would have to be dropped from the phase 1 completion criteria |
| Allow manual console creation for the spike only | Creates an exception to the rule and makes it hard to track what was created |

## Rationale
- Keeps the rules while keeping the phase 1 completion criteria (all §7 items, `bench/CACHES.md`).
- Part of the spike code (Athena workgroup scan limit, EC2 definition) is reused in phase 2.
