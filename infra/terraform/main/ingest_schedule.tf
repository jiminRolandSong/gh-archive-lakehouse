# 매시 수집 일정 (ADR-002). EventBridge "규칙"이 아니라 EventBridge Scheduler 일정이다.
# v1 때 콘솔에서 만든 것을 2단계에서 가져왔다(import, ADR-020 §3).
# 3단계(PR phase3-pr2-lambda): 대상을 새 수집 Lambda로, 실행 역할을 Terraform 역할로 바꾼다
# (ingest_lambda.tf). 시간대를 UTC로, 실행 시각을 매시 15분으로 바꾼다.
# ARN에 계정 ID가 들어가서 코드에 쓰지 않고 현재 계정에서 만든다 (data.aws_caller_identity는 lake.tf).

locals {
  account_id = data.aws_caller_identity.current.account_id
}

import {
  to = aws_scheduler_schedule.ingest_hourly
  id = "default/gh-archive-hourly"
}

resource "aws_scheduler_schedule" "ingest_hourly" {
  name       = "gh-archive-hourly"
  group_name = "default"

  # 매시 15분(UTC)에 직전 시간 파일을 받는다. GH Archive가 시간 파일을 올리는 데 몇 분 걸려서
  # 정각 직후에는 아직 없을 수 있다. 그래도 없으면 Lambda가 두 번 더 시도한다 (ingest_lambda.tf).
  # Lambda가 "직전 시간"을 UTC로 계산하므로 일정도 UTC로 둔다 (예전 값: 정각, America/New_York).
  schedule_expression          = "cron(15 * * * ? *)"
  schedule_expression_timezone = "UTC"

  # 2026-11-28 새 Lambda를 손으로 실행해 확인(2026-11-28-5, 4.8MB)한 뒤 켰다.
  state = "ENABLED"

  # 15분부터 최대 5분 안의 아무 때나 실행된다. 수집 지연은 dbt가 하루 1회라 문제없다.
  flexible_time_window {
    mode                      = "FLEXIBLE"
    maximum_window_in_minutes = 5
  }

  target {
    arn      = aws_lambda_function.ingest.arn
    role_arn = aws_iam_role.ingest_scheduler.arn

    # 입력이 비어 있으면 Lambda가 직전 시간 파일을 받는다.
    input = jsonencode({})

    # Lambda에 요청을 전달하지 못했을 때(일시적 오류)의 재시도. 함수 실행이 실패했을 때의
    # 재시도는 Lambda 쪽 설정이 맡는다 (aws_lambda_function_event_invoke_config).
    retry_policy {
      maximum_event_age_in_seconds = 3600
      maximum_retry_attempts       = 2
    }
  }
}
