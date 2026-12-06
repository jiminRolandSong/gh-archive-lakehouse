# 런북: 매일 작업이 실패했을 때

한국어 · [English](daily-job-failure.en.md)

매일 작업 `gh-archive-daily`(MWAA Serverless, 03:30 UTC = 한국 12:30)가 실패했을 때 무엇을 어떤 순서로 하는지 적은 절차다 (ADR-024).
명령은 사람이 실행한다. 다시 돌리면 Athena·Claude API 비용이 조금 든다 (몇 센트).

## 0. 알게 되는 경로
- SNS 메일: 실행 실패·시간 초과, 또는 26시간 동안 성공이 없을 때 (`gh-archive-daily-missed` 알람)
- CloudWatch 대시보드 `gh-archive`

## 1. 어느 작업이 실패했는지 본다
작업 4개는 `dbt_build` → (`maintain_tables`, `export_gold`, `generate_insights` 나란히) 순서다. 각 작업은 실패하면 5분 뒤 한 번 다시 시도한다.

```powershell
$ARN = terraform "-chdir=infra/terraform/main" output -raw daily_workflow_arn
aws mwaa-serverless list-workflow-runs --region us-east-1 --workflow-arn $ARN
```

CloudWatch Logs `/aws/mwaa-serverless/gh-archive-daily`에서 실패한 실행의 `run_id=<RunId>` 로그 스트림을 연다. 작업마다 스트림이 따로 있다 (`task_id=<작업>/attempt=<n>.log`).
결과 줄로 어디까지 성공했는지 확인한다.

| 작업 | 성공했으면 나오는 줄 | 실패하면 영향 |
|---|---|---|
| `dbt_build` | `PIPELINE_DBT_RESULT ... "returncode": 0` | 그날 bronze·silver·gold가 갱신되지 않음. 나머지 세 작업도 돌지 않음 |
| `maintain_tables` | `PIPELINE_MAINTAIN_RESULT` | 오래된 스냅샷 정리가 하루 밀림. 데이터에는 영향 없음 |
| `export_gold` | `PIPELINE_EXPORT_RESULT` | Streamlit이 전날 파일을 보여 줌 |
| `generate_insights` | `INSIGHT_RESULT` | 그날 인사이트 파일이 없음. `latest.json`은 전날 것 |

## 2. 원인을 고친다
- 코드 문제면 PR로 고치고 머지한 뒤 [MWAA 배포 절차](../../orchestration/mwaa/README.md) 1\~3(zip 빌드 → 업로드 → apply)으로 배포한다.
- **apply 직후에는 `gh-archive-daily-missed` 알람이 울린 상태가 된다.** 3번에서 한 번 실행해야 꺼진다.
- 일시적인 문제(네트워크, API 일시 오류)로 보이면 고치지 않고 3번으로 간다.

## 3. 그날을 다시 돌린다
모든 작업은 다시 돌려도 결과가 같다. dbt는 그 날짜 범위를 지우고 다시 넣고(ADR-022), 내보내기·인사이트는 같은 파일을 덮어쓴다.
실패한 실행이 처리하던 날짜(로그의 `PIPELINE_DBT_START days=`)를 넣어 돌린다.

```powershell
@{ START_DAY = "YYYY-MM-DD"; END_DAY = "YYYY-MM-DD" } | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$env:TEMP\params.json"
aws mwaa-serverless start-workflow-run --region us-east-1 --workflow-arn $ARN --override-parameters "file://$env:TEMP\params.json"
aws mwaa-serverless get-workflow-run --region us-east-1 --workflow-arn $ARN --run-id "<RunId>"   # SUCCESS가 될 때까지 몇 번
```

- 며칠이 밀렸으면 START_DAY\~END_DAY로 한 번에 돌린다 (최대 31일). 그보다 길면 노트북에서 `dbt build --vars "{start_day: ..., end_day: ...}"`.
- 인사이트·내보내기는 gold의 가장 최근 날짜를 기준으로 만든다. 지난 날짜의 인사이트를 나중에 다시 만들 수는 없으니, 다음 예약 실행 전에 돌린다.

## 4. 확인한다
- 실행 상태 `SUCCESS`, 1번 표의 결과 줄 4개가 모두 있음
- `aws s3 ls s3://<lake 버킷>/exports/insights/` 에 `date=<그날>/insight.json`이 생기고 `latest.json` 시각이 바뀜
- `gh-archive-daily-missed` 알람이 `OK`로 돌아옴 (알람이 1시간 단위로 지표를 보므로 성공 뒤 최대 1시간 남짓 걸린다)

## 사례: 2026-12-06 인사이트 실패
- **무엇이:** 03:30 UTC 예약 실행(RunId `m0uyzyHD46LgeWs`, 2026-12-05 처리)이 FAILED. `dbt_build`(PASS=29 WARN=1 ERROR=0), `maintain_tables`, `export_gold`는 성공했고 `generate_insights`만 두 번 모두 `RuntimeError: Claude API returned no text: stop_reason=max_tokens`로 실패했다.
- **영향:** 데이터와 Streamlit 내보내기는 정상. 2026-12-05 인사이트 파일이 없고 `latest.json`은 12-04 것.
- **원인과 수정:** 응답이 `max_tokens` 1024에서 글 없이 끝났다. `max_tokens`를 4096으로 올리고, 글 없이 끝나면 블록 종류·사용량을 남기게 고쳤다 (PR #43). 08:20 UTC에 새 코드 zip이 올라가고 워크플로가 갱신됐다 (S3 코드 버전·워크플로 수정 시각 기준. PR #43이 들어간 배포로 보이며, 3번 실행이 성공하면 확인된다).
- **apply 뒤:** `gh-archive-daily-missed`가 08:22 UTC부터 ALARM (2번의 예상된 상태).
- **다시 돌림 (3번):** 09:42 UTC에 2026-12-05로 손 실행 (RunId `GQNKTWofqHLMQLp`). 200초 뒤 SUCCESS.
- **확인 (4번):** 결과 줄 4개 모두 있음 (`PIPELINE_DBT_RESULT` returncode 0, `PIPELINE_EXPORT_RESULT`, `INSIGHT_RESULT` insight_date 2026-12-05, `PIPELINE_MAINTAIN_RESULT`). `exports/insights/date=2026-12-05/insight.json`과 `latest.json`이 09:45:57 UTC에 생김. 같은 코드로 인사이트가 성공했으므로 PR #43 배포도 확인됨.
- **알람:** `gh-archive-daily-missed`는 10:22 UTC에 OK로 돌아왔다. 성공(09:46) 뒤 약 36분. 성공 지표가 09:00\~10:00 한 시간 칸에 들어갔고, 그 칸이 끝난 뒤에 알람이 평가했기 때문이다.
- **배운 것:** 배포(apply) 뒤 바로 한 번 실행했으면 알람이 울리지 않고 인사이트도 같은 날 복구됐다. 2번의 "apply 직후 한 번 실행"을 배포 절차의 마지막 단계로 지킨다.
