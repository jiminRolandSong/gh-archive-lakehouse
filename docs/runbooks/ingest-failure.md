# 런북: 수집이 실패해 시간 파일이 빠졌을 때

한국어 · [English](ingest-failure.en.md)

매시 수집 Lambda `gh-archive-raw-ingest`가 재시도까지 실패했을 때 빠진 시간을 채우고, 그 시간이 들어가는 날짜를 다시 처리하는 절차다 (ADR-002, 022).
명령은 사람이 실행한다. Lambda와 Athena 비용이 조금 든다 (몇 센트). **아직 실제 수집 실패에 써 본 적은 없다.**

## 0. 알게 되는 경로
- SNS 메일: `gh-archive-ingest-failed` 알람. 한 시간 안에 Lambda 오류가 3번(처음 + 재시도 2회)이면 온다.
- SNS 메일: `gh-archive-ingest-stopped` 알람. Lambda가 3시간 연속 한 번도 실행되지 않으면 온다. 오류 로그가 없으므로 EventBridge Scheduler 일정 `gh-archive-hourly`가 켜져 있는지부터 본다. 다시 실행되면 OK 메일이 온다.
- Grafana `GH Archive Pipeline`의 `Files ingested (24 h)`가 23보다 작다.
- **매일 작업은 이 문제를 알려 주지 않는다.** 시간 파일이 빠져도 dbt는 있는 파일만 읽고 성공한다. 그날 건수만 적게 나온다.

## 1. 어느 시간이 왜 빠졌는지 본다
CloudWatch Logs `/aws/lambda/gh-archive-raw-ingest`에서 메일이 온 무렵의 오류를 연다. Lambda는 매시 15\~20분(UTC)에 **직전 시간** 파일을 받는다. 예: 07:15에 실패했으면 빠진 파일은 06시다.

그날 올라간 파일을 확인한다. 하루가 끝났으면 `hour=00`부터 `hour=23`까지 24개여야 한다.

```powershell
aws s3 ls "s3://<raw 버킷>/raw/year=YYYY/month=MM/day=DD/" --recursive
```

| 오류 | 뜻 | 할 일 |
|---|---|---|
| `HTTP Error 404` | GH Archive가 아직 그 시간 파일을 올리지 않았다 | 몇 시간 뒤 2번. 계속 404면 원본에 없는 시간이다 |
| 시간 초과, 연결 오류, `크기 불일치` | 받다가 끊겼다 | 바로 2번 |
| 오류 로그가 없음 (`ingest-stopped` 메일) | 일정이 꺼졌거나 Lambda를 부르지 못했다 | `aws scheduler get-schedule --region us-east-1 --name gh-archive-hourly`로 상태를 보고 Terraform으로 고친 뒤 2번 |
| `AccessDenied` 등 권한 오류 | 역할이나 버킷 설정이 바뀌었다 | Terraform으로 고친 뒤 2번 |

## 2. 빠진 시간을 채운다
```powershell
python ingestion/backfill.py YYYY-MM-DD              # 하루
python ingestion/backfill.py YYYY-MM-DD YYYY-MM-DD   # 시작일과 끝일 (둘 다 포함)
```

- 날짜(UTC) 단위로 24시간을 모두 다시 받는다. 이미 있는 시간은 같은 키에 덮어쓰므로 결과가 같다. 아직 끝나지 않은 시간은 건너뛴다.
- 마지막 줄이 `24/24 성공`이면 끝이다 (오늘 날짜면 끝난 시간 수만큼). `FAIL` 줄이 있으면 그 시간은 아직 비어 있다.
- 한 시간 안에 `FAIL`이 3번 이상 나면 `gh-archive-ingest-failed` 메일이 또 올 수 있다. 백필 때문이다.

## 3. 영향받은 날짜를 다시 처리한다
매일 작업은 03:30 UTC에 전날 파일 24개와 **그날 0\~2시 파일**을 읽는다 (늦게 실린 이벤트, `late_hours`). 그래서 다시 처리할 날짜는 빠진 시간에 따라 다르다.

| 빠진 시간 (UTC) | 다시 처리할 날짜 |
|---|---|
| D일 03\~23시 | D |
| D일 00\~02시 | D-1과 D |

- 그 날짜를 처리하는 예약 실행(다음 날 03:30 UTC) 전에 채웠으면 다시 돌리지 않아도 된다.
- 이미 처리한 날짜면 [매일 작업 실패 런북](daily-job-failure.md) 3번의 명령으로 START_DAY\~END_DAY를 넣어 돌린다. bronze·silver는 그 날짜만 바뀌고, gold와 내보내기 파일은 최근 90일을 다시 계산하므로 함께 맞춰진다.
- 인사이트는 gold의 가장 최근 날짜로 다시 쓴다. 지난 날짜의 인사이트는 고쳐지지 않는다.

## 4. 확인한다
- 1번의 `aws s3 ls`에 24개가 모두 있다.
- 다시 돌린 실행이 `SUCCESS`이고 로그에 `PIPELINE_DBT_RESULT ... "returncode": 0`이 있다.
- Streamlit이나 Grafana `GH Archive Activity`에서 그 날짜의 건수가 앞뒤 날짜와 비슷하다.
