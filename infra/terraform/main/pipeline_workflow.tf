# 매일 작업 워크플로 (MWAA Serverless), 실패 알림, 대시보드 (ADR-003, ADR-024).
#
# 순서 (사람이 실행, orchestration/mwaa/README.md):
#   1. python orchestration/mwaa/build_bundle.py  → orchestration/mwaa/dist/mwaa_code.zip
#   2. zip을 s3://<mwaa 버킷>/code/mwaa_code.zip 에 올린다 (버전 관리 버킷이라 올릴 때마다 새 버전)
#   3. terraform apply → 정의 YAML 업로드 + 워크플로를 최신 zip 버전으로 만들거나 바꾼다
# zip이 버킷에 없으면 plan이 실패한다 (아래 data 소스). 처음 한 번은 2번을 apply 전에 한다.
#
# hashicorp/aws에 MWAA Serverless 리소스가 없어서 CloudFormation 스택 하나로 만든다.

locals {
  daily_workflow_name = "gh-archive-daily"
  daily_log_group     = "/aws/mwaa-serverless/${local.daily_workflow_name}"
  daily_code_key      = "code/mwaa_code.zip"
  daily_def_key       = "dags/gh_archive_daily.yaml"
  daily_def_source    = "${path.module}/../../../orchestration/mwaa/daily.yaml"
}

# ---------- 코드와 정의 ----------

# 정의 YAML은 저장소 파일을 Terraform이 올린다. 파일이 바뀌면 새 버전이 생기고 워크플로도 바뀐다.
# 줄바꿈이 달라지면 etag가 바뀌므로 .gitattributes에서 LF로 고정한다.
resource "aws_s3_object" "daily_definition" {
  bucket       = aws_s3_bucket.mwaa.id
  key          = local.daily_def_key
  source       = local.daily_def_source
  etag         = filemd5(local.daily_def_source)
  content_type = "application/yaml"

  depends_on = [aws_s3_bucket_versioning.mwaa]
}

# 코드 zip은 사람이 만들어 올린다 (CI에는 빌드 결과가 없다). 지금 버킷의 최신 버전을 쓴다.
data "aws_s3_object" "daily_code" {
  bucket = aws_s3_bucket.mwaa.id
  key    = local.daily_code_key
}

resource "aws_cloudwatch_log_group" "daily" {
  name              = local.daily_log_group
  retention_in_days = 30
}

# ---------- 워크플로 ----------

resource "aws_cloudformation_stack" "daily_workflow" {
  name = local.daily_workflow_name

  template_body = jsonencode({
    AWSTemplateFormatVersion = "2010-09-09"
    Description              = "gh-archive daily pipeline (MWAA Serverless). Managed by Terraform: infra/terraform/main/pipeline_workflow.tf"
    Resources = {
      Workflow = {
        Type = "AWS::MWAAServerless::Workflow"
        Properties = {
          Name        = local.daily_workflow_name
          Description = "dbt build (raw -> bronze -> silver -> gold), Iceberg VACUUM, Claude insight, gold export for Streamlit, daily 03:30 UTC"
          RoleArn     = aws_iam_role.mwaa.arn
          DefinitionS3Location = {
            Bucket    = aws_s3_bucket.mwaa.id
            ObjectKey = aws_s3_object.daily_definition.key
            VersionId = aws_s3_object.daily_definition.version_id
          }
          Code = {
            S3Location = {
              Bucket    = aws_s3_bucket.mwaa.id
              ObjectKey = local.daily_code_key
              VersionId = data.aws_s3_object.daily_code.version_id
            }
          }
          NetworkConfiguration = {
            SubnetIds        = aws_subnet.pipeline_private[*].id
            SecurityGroupIds = [aws_security_group.pipeline_workers.id]
          }
          LoggingConfiguration = {
            LogGroupName = aws_cloudwatch_log_group.daily.name
          }
          # LAKE_BUCKET: dbt profile(env_var('LAKE_BUCKET'))과 인사이트 저장 위치.
          # CLAUDE_MODEL, ANTHROPIC_API_KEY_PARAMETER: 인사이트 (ADR-025)
          Environment = {
            Variables = {
              LAKE_BUCKET                 = aws_s3_bucket.lake.bucket
              CLAUDE_MODEL                = var.claude_model
              ANTHROPIC_API_KEY_PARAMETER = local.anthropic_key_parameter
            }
          }
        }
      }
    }
    Outputs = {
      WorkflowArn = { Value = { Ref = "Workflow" } }
    }
  })
}

# ---------- 실행 결과 알림 ----------
# MWAA Serverless는 실행 상태를 EventBridge 기본 버스로 보낸다 (source aws.airflow-serverless).
# 이 계정에 예약 워크플로는 이것 하나라 워크플로 ARN으로 거르지 않는다.

resource "aws_cloudwatch_event_rule" "daily_failed" {
  name        = "gh-archive-daily-failed"
  description = "MWAA Serverless workflow run failed or timed out -> email"
  event_pattern = jsonencode({
    source        = ["aws.airflow-serverless"]
    "detail-type" = ["MWAA Serverless Workflow Run Failed", "MWAA Serverless Workflow Run Timeout"]
  })
}

resource "aws_cloudwatch_event_target" "daily_failed_email" {
  rule = aws_cloudwatch_event_rule.daily_failed.name
  arn  = aws_sns_topic.ingest_alerts.arn
}

# 성공 기록. 로그 그룹에 남기고, 이 규칙의 실행 횟수로 "26시간 동안 성공 없음" 알람을 건다.
resource "aws_cloudwatch_event_rule" "daily_succeeded" {
  name        = "gh-archive-daily-succeeded"
  description = "MWAA Serverless workflow run succeeded -> log group (for the missed-run alarm)"
  event_pattern = jsonencode({
    source        = ["aws.airflow-serverless"]
    "detail-type" = ["MWAA Serverless Workflow Run Succeeded"]
  })
}

resource "aws_cloudwatch_log_group" "daily_runs" {
  name              = "/aws/events/gh-archive-daily-runs"
  retention_in_days = 90
}

resource "aws_cloudwatch_event_target" "daily_succeeded_log" {
  rule = aws_cloudwatch_event_rule.daily_succeeded.name
  arn  = aws_cloudwatch_log_group.daily_runs.arn
}

# EventBridge가 로그 그룹에 쓰려면 로그 쪽 리소스 정책이 필요하다.
data "aws_iam_policy_document" "events_to_logs" {
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.daily_runs.arn}:*"]

    # EventBridge 문서의 예시대로 두 주체를 모두 넣는다
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com", "delivery.logs.amazonaws.com"]
    }
  }
}

resource "aws_cloudwatch_log_resource_policy" "events_to_logs" {
  policy_name     = "gh-archive-events-to-logs"
  policy_document = data.aws_iam_policy_document.events_to_logs.json
}

# 알림 주제에 EventBridge가 발행할 수 있게 한다.
# 주제 정책을 새로 쓰면 기본 정책이 대체되므로 기본 정책(계정 소유자, CloudWatch 알람이 쓰는 경로)을 그대로 넣는다.
data "aws_iam_policy_document" "alerts_topic" {
  statement {
    sid = "DefaultOwnerAccess"
    actions = [
      "SNS:GetTopicAttributes",
      "SNS:SetTopicAttributes",
      "SNS:AddPermission",
      "SNS:RemovePermission",
      "SNS:DeleteTopic",
      "SNS:Subscribe",
      "SNS:ListSubscriptionsByTopic",
      "SNS:Publish",
    ]
    resources = [aws_sns_topic.ingest_alerts.arn]

    principals {
      type        = "AWS"
      identifiers = ["*"]
    }

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceOwner"
      values   = [local.account_id]
    }
  }

  statement {
    sid       = "EventBridgePublish"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.ingest_alerts.arn]

    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_cloudwatch_event_rule.daily_failed.arn]
    }
  }
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.ingest_alerts.arn
  policy = data.aws_iam_policy_document.alerts_topic.json
}

# 일정이 아예 돌지 않거나(일정 꺼짐, 워크플로 오류) 실패 이벤트가 오지 않는 경우를 잡는다.
# 성공 규칙이 26시간(매일 03:30 + 여유 2시간) 동안 한 번도 실행되지 않으면 메일.
# 주의: 첫 성공 전에는 알람 상태다. apply 직후 손으로 한 번 실행한다 (README.md).
resource "aws_cloudwatch_metric_alarm" "daily_missed" {
  alarm_name          = "gh-archive-daily-missed"
  alarm_description   = "매일 작업이 26시간 동안 한 번도 성공하지 않았다. MWAA Serverless 실행 기록과 /aws/mwaa-serverless/gh-archive-daily 로그를 본다."
  namespace           = "AWS/Events"
  metric_name         = "TriggeredRules"
  dimensions          = { RuleName = aws_cloudwatch_event_rule.daily_succeeded.name }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 26
  datapoints_to_alarm = 26
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.ingest_alerts.arn]
  ok_actions          = [aws_sns_topic.ingest_alerts.arn]
}

# ---------- 대시보드 ----------
# 콘솔 CloudWatch → 대시보드 → gh-archive 에서 파이프라인 전체를 한 화면에 본다.

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = "gh-archive"

  dashboard_body = jsonencode({
    widgets = [
      {
        type   = "text"
        x      = 0
        y      = 0
        width  = 24
        height = 2
        properties = {
          markdown = "## gh-archive 파이프라인\n매시 15분 수집 Lambda → raw (S3) · 매일 03:30 UTC MWAA Serverless `gh-archive-daily` (dbt build → VACUUM · 인사이트 · Streamlit용 내보내기) · 실패하면 SNS `gh-archive-ingest-alerts` 메일"
        }
      },
      {
        type   = "alarm"
        x      = 0
        y      = 2
        width  = 24
        height = 3
        properties = {
          title = "알람"
          alarms = [
            aws_cloudwatch_metric_alarm.ingest_failed.arn,
            aws_cloudwatch_metric_alarm.ingest_stopped.arn,
            aws_cloudwatch_metric_alarm.daily_missed.arn,
            aws_cloudwatch_metric_alarm.nat_recover.arn,
            aws_cloudwatch_metric_alarm.nat_reboot.arn,
          ]
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 5
        width  = 8
        height = 6
        properties = {
          title  = "매일 작업 실행 (일별)"
          region = var.region
          stat   = "Sum"
          period = 86400
          view   = "bar"
          metrics = [
            ["AWS/Events", "TriggeredRules", "RuleName", aws_cloudwatch_event_rule.daily_succeeded.name, { label = "성공" }],
            ["AWS/Events", "TriggeredRules", "RuleName", aws_cloudwatch_event_rule.daily_failed.name, { label = "실패·시간 초과" }],
          ]
        }
      },
      {
        type   = "metric"
        x      = 8
        y      = 5
        width  = 8
        height = 6
        properties = {
          title  = "수집 Lambda (시간별)"
          region = var.region
          stat   = "Sum"
          period = 3600
          metrics = [
            ["AWS/Lambda", "Invocations", "FunctionName", aws_lambda_function.ingest.function_name, { label = "실행" }],
            ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.ingest.function_name, { label = "오류" }],
          ]
        }
      },
      {
        type   = "metric"
        x      = 16
        y      = 5
        width  = 8
        height = 6
        properties = {
          title  = "Athena 스캔량 (일별, workgroup gh-archive)"
          region = var.region
          stat   = "Sum"
          period = 86400
          view   = "bar"
          metrics = [
            ["AWS/Athena", "ProcessedBytes", "WorkGroup", aws_athena_workgroup.main.name, "QueryState", "SUCCEEDED", "QueryType", "DML", { label = "DML" }],
            ["AWS/Athena", "ProcessedBytes", "WorkGroup", aws_athena_workgroup.main.name, "QueryState", "SUCCEEDED", "QueryType", "DDL", { label = "DDL" }],
          ]
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 11
        width  = 8
        height = 6
        properties = {
          title  = "NAT 인스턴스"
          region = var.region
          period = 300
          metrics = [
            ["AWS/EC2", "CPUUtilization", "InstanceId", aws_instance.nat.id, { stat = "Average", label = "CPU %" }],
            ["AWS/EC2", "StatusCheckFailed", "InstanceId", aws_instance.nat.id, { stat = "Maximum", label = "상태 점검 실패", yAxis = "right" }],
          ]
        }
      },
      {
        type   = "log"
        x      = 8
        y      = 11
        width  = 16
        height = 6
        properties = {
          title  = "매일 작업 결과 (최근 20줄)"
          region = var.region
          view   = "table"
          query  = "SOURCE '${aws_cloudwatch_log_group.daily.name}' | fields @timestamp, @message | filter @message like /PIPELINE_[A-Z_]*RESULT|INSIGHT_RESULT/ | sort @timestamp desc | limit 20"
        }
      },
    ]
  })
}
