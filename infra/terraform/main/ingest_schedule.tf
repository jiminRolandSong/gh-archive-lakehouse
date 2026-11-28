# 매시 수집 일정 (ADR-002). EventBridge "규칙"이 아니라 EventBridge Scheduler 일정이다.
# v1 때 콘솔에서 만든 것을 가져오고(import), 2026-11-28 조회한 현재 설정을 그대로 옮긴다 (ADR-020 §3).
# 꺼진 상태를 유지한다. 켜는 건 3단계에서 Snowflake 코드를 뺀 새 Lambda를 배포한 뒤다 (ADR-019).
#
# 가져오는 것은 일정 하나뿐이다.
# - 대상 Lambda: 비밀값이 state에 남아 가져오지 않는다 (ADR-020 §2). ARN만 참조한다.
# - 실행 역할: 콘솔이 만든 역할이라 ARN만 참조한다. 3단계에서 새 Lambda와 함께 Terraform 역할로 바꾼다.
# ARN에 계정 ID가 들어가서 코드에 쓰지 않고 현재 계정에서 만든다 (data.aws_caller_identity는 lake.tf).

locals {
  account_id            = data.aws_caller_identity.current.account_id
  ingest_lambda_arn     = "arn:aws:lambda:${var.region}:${local.account_id}:function:gh-archive-ingestion"
  ingest_scheduler_role = "arn:aws:iam::${local.account_id}:role/service-role/Amazon_EventBridge_Scheduler_LAMBDA_4f7eed0a38"
}

import {
  to = aws_scheduler_schedule.ingest_hourly
  id = "default/gh-archive-hourly"
}

resource "aws_scheduler_schedule" "ingest_hourly" {
  name       = "gh-archive-hourly"
  group_name = "default"

  # 매시 정각. 시간대는 콘솔 기본값(뉴욕)이 그대로 남아 있다. 매시 실행이라 결과는 같다.
  schedule_expression          = "cron(0 * * * ? *)"
  schedule_expression_timezone = "America/New_York"

  state = "DISABLED"

  # 정각부터 최대 5분 안의 아무 때나 실행된다. 수집 지연은 dbt가 하루 1회라 문제없다.
  flexible_time_window {
    mode                      = "FLEXIBLE"
    maximum_window_in_minutes = 5
  }

  target {
    arn      = local.ingest_lambda_arn
    role_arn = local.ingest_scheduler_role

    # Lambda는 입력 없이 직전 시간 파일을 받는다. 빈 JSON을 넘긴다.
    input = jsonencode({})

    # 실패해도 다시 시도하지 않는다 (현재 설정). 빠진 시간대는 backfill.py로 채운다 (ADR-002).
    retry_policy {
      maximum_event_age_in_seconds = 86400
      maximum_retry_attempts       = 0
    }
  }
}
