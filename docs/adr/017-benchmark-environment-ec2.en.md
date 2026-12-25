# ADR-017: Develop on the laptop, measure officially on EC2 (created only when measuring)

[한국어](017-benchmark-environment-ec2.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-22)
- Supersedes: ADR-011's "DuckDB and PG use a local copy on the laptop", ADR-012's "convert laptop run time to EC2 prices"
- Evidence: `docs/spike/phase1-results.md` §2-3, §2-4

## Decision

| Purpose | Environment | Scale |
|---|---|---|
| Development and functional checks (does the query run, do engines agree) | Laptop (Windows, Core Ultra 5 125H, 16 GB) | XS, S |
| **Official measurement** (every run kept in `bench/results/`) | **EC2 m7i.xlarge On-Demand** (4 vCPU, 16 GB), us-east-1 (same region as S3), Linux | XS–L |

- Times measured on the laptop are not kept in `bench/results/`. Only EC2 runs count as official results.
- Disk: gp3 50 GB (100 GB from the second round, ADR-033 Decision 8), baseline performance (3,000 IOPS, 125 MB/s). This setting is recorded in the hardware column of results, because cold run times depend on disk throughput.
- No Spot. If an instance is interrupted mid-measurement, that round becomes invalid.

### Operating rules (on only while measuring)
1. Create with `terraform apply`. The creation script (user data) schedules an automatic shutdown (by default `shutdown -h` after 3 hours).
2. Download data from S3 (same region, no transfer charge). Load into PostgreSQL.
3. Run the measurements and save the result JSONL to S3 and git.
4. Delete the instance and disk with `terraform destroy`.
- `apply`/`destroy` are run by a person (CLAUDE.md §6).
- AWS Budgets alerts catch accidents (set at $20 a month in phase 2).

### Cost calculation (changes ADR-012)
- Per-query cost for DuckDB and PostgreSQL = `EC2 run time (s) × m7i.xlarge hourly price / 3600`. Not a conversion but the price of the instance actually used.
- The price is kept in `bench/config/` with the date checked (checked 2026-11-22: us-east-1 On-Demand $0.2016/hour).
- The "local copy transfer cost" is 0 because it is same-region S3 → EC2. That fact is recorded in the results.

### Data location (changes ADR-011)
- DuckDB: a copy downloaded to the EC2 local disk (EBS) + one "direct S3 read" comparison. The comparison runs over the AWS in-region network, not home internet.
- PostgreSQL: installed on the EC2 and loaded onto the same disk.
- Athena: S3 as before.
- The local copy is read the way spike #8 found (file copy + `allow_moved_paths` + specifying `version`).

## Plan per phase

| Phase | What EC2 does | Time on (estimate) |
|---|---|---|
| 1 Spike | #10 PG load time, #11 how to create a cold state → `bench/CACHES.md` (spike Terraform from ADR-018) | 1–2 hours, once |
| 2 Cloud + CI | Define the benchmark EC2 as a Terraform module. Not created normally | 0 |
| 3 Pipeline | Not used | 0 |
| 4 Benchmark harness | Run the same settings twice to check reproducibility | a few hours |
| 5, 6 Experiments, engine comparison | Official measurements (most of the usage) | tens of hours, in pieces |
| 7 Wrap-up | Reproduce on a clean EC2 using only the README | a few hours |

## Cost estimate (prices checked 2026-11-22, usage hours estimated)

| Scenario | Total |
|---|---|
| First-round measurements once (about 10 hours) | about $3–6 |
| Including loading, re-runs and debugging (about 40 hours) | about $12 |
| Accident: m7i.xlarge left on for a month | about $150 → prevented by auto shutdown and Budgets |

- gp3 50 GB costs about $4 even if attached all month ($0.08/GB-month). $0 after `destroy`.

## Rationale
- **Cold state:** Windows has no simple way to clear the OS file cache. Linux can with `drop_caches` (#11).
- **Measurement noise:** on the laptop, background apps, heat, power modes, antivirus scans and mixed performance/efficiency cores make conditions vary from run to run.
- **Reproducibility:** the README can give reproduction steps as "this instance, this AMI, these commands".
- **Same memory:** m7i.xlarge has the same 16 GB as the laptop, so the "silver is too small" judgment (§5) carries over.
- The reasons ADR-011 rejected EC2 (hourly charges, operational burden) are reduced by "created only when measuring + auto shutdown + destroy". The same reasons keep development on the laptop.

## Limitations
- Someone reproducing on a laptop will get different numbers. The README states the measurement environment.
- Cold runs are bound by EBS performance. Changing the disk settings changes results, so they are not changed.
