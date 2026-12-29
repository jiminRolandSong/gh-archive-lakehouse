# 매시 수집 Lambda (ADR-002): GH Archive 시간 파일을 받아 S3 raw에 올리기만 한다.
# v1 Lambda `gh-archive-ingestion`(컨테이너 이미지, Snowflake 비밀값 포함)은 가져오지 않고
# 이름이 다른 새 함수를 만들었다 (ADR-020 §2). v1 Lambda·ECR 저장소·콘솔이 만든 역할은
# 3단계 7번(Snowflake 제거, ADR-027)에서 CLI로 지웠다.
#
# 패키징: ingestion/lambda_function.py 하나를 zip으로 묶는다. 외부 패키지가 없어서
# docker 빌드나 ECR이 필요 없다 (urllib + 런타임에 있는 boto3).

locals {
  ingest_function_name = "gh-archive-raw-ingest"
}

data "archive_file" "ingest" {
  type        = "zip"
  source_file = "${path.module}/../../../ingestion/lambda_function.py"
  output_path = "${path.module}/.build/ingest_lambda.zip"

  # zip에는 파일 권한도 들어가고, 기본값은 Windows(0666)와 Linux(0644)가 다르다. 정해 두지 않으면
  # 코드가 같아도 해시가 달라 CI plan에 Lambda 변경이 늘 나온다. 0666은 지금 배포된 zip의 값이다.
  output_file_mode = "0666"
}

# ---------- 실행 역할: raw 버킷의 raw/ 아래에 쓰기와 로그만 ----------

data "aws_iam_policy_document" "ingest_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ingest_lambda" {
  name               = "gh-archive-raw-ingest-lambda"
  assume_role_policy = data.aws_iam_policy_document.ingest_assume.json
}

data "aws_iam_policy_document" "ingest_lambda" {
  # 올리기(큰 파일은 나눠 올리고, 실패하면 조각을 지운다)와 올린 크기 확인(head_object = GetObject 권한).
  # 지우기 권한은 주지 않는다. raw 버킷은 버전 관리가 없어 7월 벤치마크 원본을 잃을 수 있다.
  statement {
    sid = "WriteRaw"
    actions = [
      "s3:PutObject",
      "s3:AbortMultipartUpload",
      "s3:GetObject",
    ]
    resources = ["${aws_s3_bucket.raw.arn}/raw/*"]
  }

  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.ingest.arn}:*"]
  }
}

resource "aws_iam_role_policy" "ingest_lambda" {
  name   = "write-raw-and-logs"
  role   = aws_iam_role.ingest_lambda.id
  policy = data.aws_iam_policy_document.ingest_lambda.json
}

resource "aws_cloudwatch_log_group" "ingest" {
  name              = "/aws/lambda/${local.ingest_function_name}"
  retention_in_days = 30
}

# ---------- 함수 ----------

resource "aws_lambda_function" "ingest" {
  function_name    = local.ingest_function_name
  role             = aws_iam_role.ingest_lambda.arn
  handler          = "lambda_function.lambda_handler"
  runtime          = "python3.12"
  architectures    = ["arm64"] # 네이티브 패키지가 없어 x86과 결과가 같고 요금이 약 20% 싸다
  filename         = data.archive_file.ingest.output_path
  source_code_hash = data.archive_file.ingest.output_base64sha256

  # 시간 파일은 보통 20~30MB(gz). 받으면서 바로 올리므로 메모리는 버퍼만큼만 쓴다.
  memory_size = 512
  timeout     = 300

  environment {
    variables = {
      RAW_BUCKET = aws_s3_bucket.raw.bucket
    }
  }

  depends_on = [aws_cloudwatch_log_group.ingest, aws_iam_role_policy.ingest_lambda]
}

# 일정(Scheduler)은 Lambda를 비동기로 부른다. 함수가 실패하면(파일이 아직 없음 등)
# Lambda가 약 1분, 2분 뒤 두 번 더 실행한다. 1시간이 지난 요청은 버린다.
resource "aws_lambda_function_event_invoke_config" "ingest" {
  function_name                = aws_lambda_function.ingest.function_name
  maximum_retry_attempts       = 2
  maximum_event_age_in_seconds = 3600
}

# ---------- 실패 알림: 재시도까지 모두 실패하면 메일 ----------

resource "aws_sns_topic" "ingest_alerts" {
  name = "gh-archive-ingest-alerts"
}

# apply 뒤 이 주소로 확인 메일이 온다. 링크를 눌러야 알림이 간다.
resource "aws_sns_topic_subscription" "ingest_alerts_email" {
  topic_arn = aws_sns_topic.ingest_alerts.arn
  protocol  = "email"
  endpoint  = var.budget_email
}

# 한 번 실행 = 처음 1회 + 재시도 2회. 한 시간 안에 오류가 3번이면 그 시간 파일을 끝내 못 받은 것이다.
# 파일이 늦게 올라와 첫 시도만 실패한 경우(오류 1~2번)는 알리지 않는다.
resource "aws_cloudwatch_metric_alarm" "ingest_failed" {
  alarm_name          = "gh-archive-ingest-failed"
  alarm_description   = "수집 Lambda가 재시도까지 실패했다. CloudWatch 로그를 보고 ingestion/backfill.py로 채운다."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.ingest.function_name }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 3
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ingest_alerts.arn]
}

# 일정이 멈춰 Lambda가 아예 불리지 않으면 오류도 없어서 위 알람이 울리지 않는다. 그 경우를 잡는다.
# 실행이 0번이면 지표가 기록되지 않으므로, 지표가 없는 시간을 "멈춤"으로 센다 (treat_missing_data).
resource "aws_cloudwatch_metric_alarm" "ingest_stopped" {
  alarm_name          = "gh-archive-ingest-stopped"
  alarm_description   = "수집 Lambda가 3시간 연속 한 번도 실행되지 않았다. EventBridge Scheduler 일정 gh-archive-hourly를 확인하고 docs/runbooks/ingest-failure.md대로 채운다."
  namespace           = "AWS/Lambda"
  metric_name         = "Invocations"
  dimensions          = { FunctionName = aws_lambda_function.ingest.function_name }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 3
  datapoints_to_alarm = 3
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.ingest_alerts.arn]
  ok_actions          = [aws_sns_topic.ingest_alerts.arn]
}

# ---------- 일정이 Lambda를 부를 때 쓰는 역할 ----------
# 콘솔이 만든 v1 역할(Amazon_EventBridge_Scheduler_LAMBDA_...) 대신 쓴다.

data "aws_iam_policy_document" "ingest_scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    # 이 계정의 일정만 이 역할을 쓸 수 있다.
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "ingest_scheduler" {
  name               = "gh-archive-ingest-scheduler"
  assume_role_policy = data.aws_iam_policy_document.ingest_scheduler_assume.json
}

data "aws_iam_policy_document" "ingest_scheduler" {
  statement {
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.ingest.arn, "${aws_lambda_function.ingest.arn}:*"]
  }
}

resource "aws_iam_role_policy" "ingest_scheduler" {
  name   = "invoke-ingest-lambda"
  role   = aws_iam_role.ingest_scheduler.id
  policy = data.aws_iam_policy_document.ingest_scheduler.json
}
