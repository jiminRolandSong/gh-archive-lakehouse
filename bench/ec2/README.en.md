# Benchmark EC2: phase 5 layout experiments + phase 6 engine comparison, second round (one session)

[한국어](README.md) · English

ADR-017, 028, 029, 030, 031, 033. **Three rounds** are measured with the same settings. Round 1 is a warm-up and isn't used for the check or the tables, rounds 2 and 3 are used for the reproducibility check, and the tables use round 3 (ADR-033 decision 2).
The procedure used for the first round (2026-12-06) is this file at git commit `ffd386d`.
This is a translation of the Korean original; if the two differ, the Korean version is the source.

| Step | What | Expected time |
|---|---|---|
| Setup `setup.sh` | Python environment, local copies (6 layouts × S, M, and silver_day L), PG settings, PG M and L load | about 1 h |
| Rounds 1–3 `run_round.sh` | DuckDB 6 layouts × S, M + silver_day L; Athena silver_day, silver_nopart × S, M + silver_day L; PG heap and index × (all queries at M, Q1, Q5, Q6 at L) | about 4 h per round |
| Reproducibility check `check_repro.py` | Compare rounds 2 and 3 | 1 min |
| Evidence `evidence.sh` | File structure, DuckDB profiles, PG execution plans (EXPLAIN) and column statistics | 30–60 min |

- Total about 14–15 hours, cost about $5 (EC2 and disk about $3 + Athena about $1.7). These are rough estimates from the first-round M results and may be wrong.
- PG at L takes the longest. A query that exceeds 10 minutes is stopped and recorded as "over 10 minutes" (ADR-033 decision 8).
- `run_session.sh` runs the three rounds, the check and the evidence step in a row. Nobody has to watch it once it has started.

## 0. By the day before (laptop)
- The **pre-registration file** `bench/preregistration/<session date>.md` must be merged into main (ADR-033 decision 1).
- The code used for measuring must be **merged into main**. The EC2 pulls main from GitHub. `--official` refuses to run if there are uncommitted code changes.
- All second-round tables must exist: `silver_day_rg24` and `silver_day_sorted` at S and M, `silver_day` at L.
- Check that the laptop's results folder has no uncommitted official results (`git status bench/results`).
- Session Manager plugin: `winget install --id Amazon.SessionManagerPlugin -e`

## 1. Start the EC2 (laptop PowerShell)
```powershell
cd C:\Users\aanga\gh-archive-lakehouse
git checkout main; git pull
terraform -chdir=infra/terraform/main plan  -var create_bench_ec2=true -var auto_shutdown_minutes=1080
terraform -chdir=infra/terraform/main apply -var create_bench_ec2=true -var auto_shutdown_minutes=1080
terraform -chdir=infra/terraform/main output -raw lake_bucket        # used in step 3. Not written in the repository
aws ssm start-session --target (terraform -chdir=infra/terraform/main output -raw bench_instance_id)
```
- The `plan` should add only the benchmark EC2, its network and its role.
- Automatic shutdown is set to 18 hours (1080 min). If that is not enough, reschedule inside the EC2, e.g. `sudo shutdown -h +120` (a new schedule replaces the old one).
  `shutdown -c` alone removes the schedule. Check: `sudo cat /run/systemd/shutdown/scheduled`
- Automatic shutdown only stops the instance. The disk is billed until it is deleted in step 7.
- Do not run any other `terraform apply` while the benchmark EC2 is up.

## 2. Setup (inside the EC2)
An SSM session disconnects after about 20 minutes without input, and commands running in that window stop with it (this happened on 2026-12-05). So the setup also runs in the background, followed through its log.
```bash
cd ~
git clone https://github.com/jiminRolandSong/gh-archive-lakehouse.git
cd gh-archive-lakehouse
git log --oneline -1                       # same commit as main on the laptop?
setsid nohup bash bench/ec2/setup.sh > ~/setup.log 2>&1 < /dev/null &
tail -f ~/setup.log                        # Ctrl+C only stops watching
```
Check:
- The first line shows the instance as `m7i.xlarge`
- The 7 PG settings match the ADR-028 values (no "← 기대와 다름", "differs from expected")
- 13 local copies (6 layouts × S, M, and silver_day L) and 4 PG load records (M, L × heap, index)
- If "PG L 적재 중단" (PG L load stopped) appears, only PG L is left out (a schema took over 60 minutes or the disk ran out). Everything else continues
- The last line is "준비 끝" (setup done)

## 3. Measure (inside the EC2)
Put the bucket name from step 1 in place of `<name>`.
```bash
export LAKE_BUCKET=<name>
setsid nohup bash bench/ec2/run_session.sh > ~/session.log 2>&1 < /dev/null &
cat ~/session.log                          # which step it is on
tail -f bench/results/ec2_session_*/r1.log # progress within a round
```
- The 3 rounds, the reproducibility check and the evidence step run in a row. Results are uploaded to S3 `bench-results/` after each step, so whatever was measured survives an interruption.
- It stops if the consistency check at the end of a round finds cells with different answers. Don't re-run; investigate the cause.
- Change nothing between rounds.

## 4. Check that it finished (inside the EC2)
```bash
cat ~/session.log                          # the last line is "끝" (done)
```
"재현성 실패 칸 있음" (some cells failed the check) is no reason to stop. Do not re-run failed cells to overwrite them. The report reads the check file and marks them "unstable" (ADR-030 decision 1).

## 5. Fetch the results (laptop PowerShell)
```powershell
$bucket = terraform -chdir=infra/terraform/main output -raw lake_bucket
$pick = @("--exclude", "*", "--include", "*<start date>*", "--include", "*<end date>*", "--exclude", "logs/*")   # UTC, e.g. 20261225 and 20261226
aws s3 sync s3://$bucket/bench-results/ bench/results/ $pick --dryrun   # first check that only this session's files appear
aws s3 sync s3://$bucket/bench-results/ bench/results/ $pick
git status --short bench/results           # no existing file may be modified (M)
```
Without the date filter, the command tries to download past results again: git on Windows changes line endings, so files with the same content have a different size (found on 2026-12-26).

## 6. Report
The agent commits the new result files and builds the tables and charts, in a separate folder so the first-round report isn't overwritten.
```bash
S=bench/results/ec2_session_<date>
make report ARGS="--since <first run_id of round 1> --rounds $S/r2.txt $S/r3.txt --out bench/report/output/second_round"
```

## 7. Delete the EC2 (laptop PowerShell)
Do this after confirming the results arrived in step 5.
```powershell
terraform -chdir=infra/terraform/main apply -var create_bench_ec2=false   # deletes the instance, disk and network
```
