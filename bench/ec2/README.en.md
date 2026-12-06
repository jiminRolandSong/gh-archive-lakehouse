# Benchmark EC2: phase 5 layout experiments + phase 6 engine comparison, first round (one session)

[한국어](README.md) · English

ADR-017, 028, 029, 030, 031. This extends the procedure used in phase 4 (2026-12-05). Decision of 2026-12-06: phases 5 and 6 are measured together in one EC2 session.
**Two rounds** are measured with the same settings to re-check reproducibility (ADR-030 decision 1: 5 cold runs; cells that fail again are "unstable").
This is a translation of the Korean original; if the two differ, the Korean version is the source.

| Step | What | Expected time |
|---|---|---|
| Setup `setup.sh` | Python environment, local copies of 4 layouts × S, M, PG settings and M load | 25–30 min |
| Round 1 `run_round.sh r1` | DuckDB 4 layouts × S, M; Athena silver_day, silver_nopart × S, M; PG heap and index × Q1–Q3 × M | about 1 h 10 min |
| Round 2 `run_round.sh r2` | Same | about 1 h 10 min |
| Reproducibility check `check_repro.py` | Compare the two rounds | 1 min |
| PG defaults `pg_default.sh` | Default settings, heap and index × Q1–Q3 + EXPLAIN per query (defaults and ADR-028 settings) | 40–50 min |
| Evidence `evidence.sh` | M file structure, DuckDB profiles (4 layouts), PG column statistics (correlation) | 5 min |
| Local vs S3 `s3_compare.sh` | DuckDB reads silver_day S and M directly from S3, once (ADR-011) | 10–15 min |

Total about 4.5–5 hours. Cost about $1.5–2 (EC2 m7i.xlarge about $1 + Athena about $0.3 + disk).
The longest item is PG index Q1 cold (phase 4: about 214 s × 5 runs).

## 0. By the day before (laptop)
- The code used for measuring must be **merged into main**. The EC2 pulls main from GitHub. `--official` refuses to run if there are uncommitted code changes.
- Check that the laptop's results folder has no uncommitted official results (`git status bench/results`).
- Session Manager plugin: `winget install --id Amazon.SessionManagerPlugin -e`

## 1. Start the EC2 (laptop PowerShell)
```powershell
cd C:\Users\aanga\gh-archive-lakehouse
git checkout main; git pull
terraform -chdir=infra/terraform/main plan  -var create_bench_ec2=true -var auto_shutdown_minutes=360
terraform -chdir=infra/terraform/main apply -var create_bench_ec2=true -var auto_shutdown_minutes=360
aws ssm start-session --target (terraform -chdir=infra/terraform/main output -raw bench_instance_id)
```
- The `plan` should add only the benchmark EC2, its network and its role.
- Automatic shutdown is set to 6 hours (360 min). If that is not enough, reschedule inside the EC2, e.g. `sudo shutdown -h +120` (a new schedule replaces the old one).
  `shutdown -c` alone removes the schedule. Check: `sudo cat /run/systemd/shutdown/scheduled`
- Do not run any other `terraform apply` while the benchmark EC2 is up.

## 2. Setup (inside the EC2)
```bash
cd ~
git clone https://github.com/jiminRolandSong/gh-archive-lakehouse.git
cd gh-archive-lakehouse
git log --oneline -1                       # same commit as main on the laptop?
bash bench/ec2/setup.sh 2>&1 | tee ~/setup.log
```
Setup is fine when the first line shows the instance as `m7i.xlarge`, the 7 PG settings at the end match the ADR-028 values (no "← 기대와 다름", "differs from expected"), and it reports 8 local copies (4 layouts × S, M) plus the heap and index load records.

## 3. Rounds 1 and 2 (inside the EC2)
An SSM session disconnects after about 20 minutes without input, and commands running in that window stop with it (this happened on 2026-12-05).
Run the measurements detached from the session in the background, and follow progress in a log file.
```bash
export PYTHONUNBUFFERED=1
setsid nohup bash bench/ec2/run_round.sh r1 > ~/r1.log 2>&1 < /dev/null &
tail -f ~/r1.log                         # Ctrl+C only stops watching. The measurement keeps running
ps aux | grep -c "[r]un_round"           # 0 means finished
# after round 1 finishes, run r2 the same way
```
- The consistency check at the end of each round must report 0 invalid cells (E5: `duckdb/bronze_day` q4_label_usage appears on the same line). If there is a mismatch, stop → move the logs to the laptop and investigate.
- Change nothing between the two rounds.

## 4. Reproducibility check (inside the EC2)
```bash
source bench/ec2/env.sh
python bench/check_repro.py data/rounds/r1.txt data/rounds/r2.txt --write bench/results | tee ~/repro.log
```
Even if some cells fail, do not re-run them to overwrite. The report reads the check file and marks them "unstable" (ADR-030 decision 1).

## 5. PG defaults and execution plans (inside the EC2)
```bash
setsid nohup bash bench/ec2/pg_default.sh > ~/pg_default.log 2>&1 < /dev/null &
```
At the end it prints the values after switching back to the ADR-028 settings.

## 6. Evidence (inside the EC2)
```bash
setsid nohup bash bench/ec2/evidence.sh > ~/evidence.log 2>&1 < /dev/null &
```

## 7. Local vs S3 (inside the EC2)
```bash
setsid nohup bash bench/ec2/s3_compare.sh > ~/s3_compare.log 2>&1 < /dev/null &
```
In the final consistency check, `duckdb/silver_day/s3` must give the same answer (match) as the other runs.

## 8. Upload results and delete the EC2
First look up the bucket name in laptop PowerShell (`terraform output` isn't available inside the EC2; not written in the repository):
```powershell
terraform -chdir=infra/terraform/main output -raw lake_bucket
```
Inside the EC2 (put in the value above):
```bash
export LAKE_BUCKET=<name from above>
aws s3 cp bench/results/ s3://$LAKE_BUCKET/bench-results/ --recursive --exclude "snowflake_native_*"
aws s3 cp ~/ s3://$LAKE_BUCKET/bench-results/logs/ --recursive --exclude "*" --include "*.log"
```
Laptop PowerShell:
```powershell
aws s3 sync s3://<LAKE_BUCKET>/bench-results/ bench/results/ --exclude "logs/*"
terraform -chdir=infra/terraform/main apply -var create_bench_ec2=false   # deletes the instance, disk and network
```
`<LAKE_BUCKET>` on the laptop is the same name.
Then the agent takes the new result files from the laptop, commits them, and builds the phase 5 tables and charts with `make report`.
