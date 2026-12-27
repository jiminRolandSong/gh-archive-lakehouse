# Grafana Cloud가 파이프라인 상태(CloudWatch)와 gold 마트(Athena)를 읽을 때 쓰는 역할 (ADR-036).
# Grafana의 AWS 계정이 이 역할을 잠깐 빌린다(Grafana Assume Role). 접근 키를 만들지 않는다.
# 대시보드 정의는 grafana/dashboards/*.json에 있고, Terraform이 아니라 Grafana API로 올린다.

data "aws_iam_policy_document" "grafana_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${var.grafana_aws_account_id}:root"]
    }

    # 외부 ID는 Grafana Cloud 스택마다 다르다. 이 조건이 없으면 다른 Grafana 고객도 역할을 빌릴 수 있다.
    condition {
      test     = "StringEquals"
      variable = "sts:ExternalId"
      values   = [var.grafana_external_id]
    }
  }
}

resource "aws_iam_role" "grafana" {
  name               = "gh-archive-grafana"
  description        = "Read-only access for Grafana Cloud dashboards (ADR-036)"
  assume_role_policy = data.aws_iam_policy_document.grafana_assume.json
}

# ---------- 파이프라인 상태: CloudWatch ----------

data "aws_iam_policy_document" "grafana_cloudwatch" {
  # 지표와 EC2 목록 읽기는 리소스 단위로 좁힐 수 없다 (AWS 제약).
  # EC2는 NAT 인스턴스를 이름 태그로 찾는 데 쓴다 (다시 만들어도 대시보드가 따라간다).
  statement {
    sid = "ReadMetrics"
    actions = [
      "cloudwatch:GetMetricData",
      "cloudwatch:ListMetrics",
      "ec2:DescribeInstances",
      "logs:DescribeLogGroups",
      "logs:GetQueryResults",
      "logs:StopQuery",
    ]
    resources = ["*"]
  }

  # 로그 내용은 이 파이프라인의 로그 그룹 두 개만 읽는다.
  statement {
    sid     = "QueryPipelineLogs"
    actions = ["logs:StartQuery", "logs:GetLogGroupFields"]
    resources = [
      "${aws_cloudwatch_log_group.ingest.arn}:*",
      "${aws_cloudwatch_log_group.daily.arn}:*",
    ]
  }
}

resource "aws_iam_role_policy" "grafana_cloudwatch" {
  name   = "read-pipeline-status"
  role   = aws_iam_role.grafana.id
  policy = data.aws_iam_policy_document.grafana_cloudwatch.json
}

# ---------- GH Archive 데이터: Athena (gold 마트만) ----------

# 대시보드를 열 때마다 쿼리가 돌기 때문에 workgroup을 따로 두고 상한을 낮게 잡는다.
# 매일 작업의 스캔량 지표(workgroup gh-archive)와도 섞이지 않는다.
resource "aws_athena_workgroup" "grafana" {
  name = "gh-archive-grafana"

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = 104857600 # 100MB, 쿼리 하나에 최대 약 0.0005달러

    engine_version {
      selected_engine_version = "Athena engine version 3"
    }

    result_configuration {
      # athena-results/ 아래라서 7일 뒤 지우는 규칙(lake.tf)이 그대로 적용된다
      output_location = "s3://${aws_s3_bucket.lake.bucket}/athena-results/grafana/"

      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}

locals {
  glue_arn_prefix = "arn:aws:glue:${var.region}:${local.account_id}"
  gold_database   = aws_glue_catalog_database.layer["gold"].name
}

data "aws_iam_policy_document" "grafana_athena" {
  statement {
    sid       = "ListForSettingsPage"
    actions   = ["athena:ListDataCatalogs", "athena:ListWorkGroups"]
    resources = ["*"]
  }

  statement {
    sid = "RunQueries"
    actions = [
      "athena:GetWorkGroup",
      "athena:StartQueryExecution",
      "athena:StopQueryExecution",
      "athena:GetQueryExecution",
      "athena:GetQueryResults",
    ]
    resources = [aws_athena_workgroup.grafana.arn]
  }

  statement {
    sid = "ReadAthenaCatalog"
    actions = [
      "athena:GetDataCatalog",
      "athena:GetDatabase",
      "athena:GetTableMetadata",
      "athena:ListDatabases",
      "athena:ListTableMetadata",
    ]
    resources = ["arn:aws:athena:${var.region}:${local.account_id}:datacatalog/AwsDataCatalog"]
  }

  # 데이터베이스 이름은 모두 보이지만, 테이블은 gold만 읽는다.
  # Glue 쓰기 권한이 없어서 Iceberg 테이블을 바꾸는 쿼리(INSERT, DELETE)는 실패한다.
  statement {
    sid       = "ReadGlueDatabases"
    actions   = ["glue:GetDatabase", "glue:GetDatabases"]
    resources = ["${local.glue_arn_prefix}:catalog", "${local.glue_arn_prefix}:database/*"]
  }

  statement {
    sid     = "ReadGoldTables"
    actions = ["glue:GetTable", "glue:GetTables", "glue:GetPartitions"]
    resources = [
      "${local.glue_arn_prefix}:catalog",
      "${local.glue_arn_prefix}:database/${local.gold_database}",
      "${local.glue_arn_prefix}:table/${local.gold_database}/*",
    ]
  }

  statement {
    sid       = "ReadGoldFiles"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.lake.arn}/warehouse/${local.gold_database}/*"]
  }

  statement {
    sid       = "WriteQueryResults"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload"]
    resources = ["${aws_s3_bucket.lake.arn}/athena-results/grafana/*"]
  }

  statement {
    sid       = "ListLakeBucket"
    actions   = ["s3:GetBucketLocation", "s3:ListBucket"]
    resources = [aws_s3_bucket.lake.arn]
  }
}

resource "aws_iam_role_policy" "grafana_athena" {
  name   = "query-gold-marts"
  role   = aws_iam_role.grafana.id
  policy = data.aws_iam_policy_document.grafana_athena.json
}
