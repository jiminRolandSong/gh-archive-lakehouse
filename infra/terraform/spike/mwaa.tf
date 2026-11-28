# 스파이크 #1~3: MWAA Serverless 실행 역할과 버킷 버전 관리 (ADR-003, ADR-018).
# create_mwaa = true일 때만 만든다. 워크플로 자체는 Terraform이 아니라 사람이
# `aws mwaa-serverless create-workflow`로 만든다 (bench/spike/mwaa/README.md).
# 워크플로는 실행할 때만 과금되고, 스파이크가 끝나면 delete-workflow로 지운다.

# MWAA Serverless는 정의·코드 버킷에 버전 관리를 요구한다.
# force_destroy = true라 destroy할 때 이전 버전까지 지워진다.
resource "aws_s3_bucket_versioning" "spike" {
  count = var.create_mwaa ? 1 : 0

  bucket = aws_s3_bucket.spike.id

  versioning_configuration {
    status = "Enabled"
  }
}

data "aws_iam_policy_document" "mwaa_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["airflow-serverless.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "mwaa" {
  count = var.create_mwaa ? 1 : 0

  name               = "gh-archive-spike-mwaa"
  assume_role_policy = data.aws_iam_policy_document.mwaa_assume.json
}

locals {
  acct    = data.aws_caller_identity.current.account_id
  glue_db = aws_glue_catalog_database.spike.name
}

data "aws_iam_policy_document" "mwaa" {
  statement {
    sid       = "TaskLogs"
    actions   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:${var.region}:${local.acct}:log-group:/aws/mwaa-serverless/*"]
  }

  # 문서: "CloudWatchLogsAccess and VPCAccess are required". 워커를 VPC에 띄울 때 ENI를 다룬다.
  statement {
    sid = "VpcAccess"
    actions = [
      "ec2:CreateNetworkInterface", "ec2:DeleteNetworkInterface",
      "ec2:DescribeNetworkInterfaces", "ec2:DescribeSubnets",
      "ec2:DescribeSecurityGroups", "ec2:DescribeVpcs",
      "ec2:AssignPrivateIpAddresses", "ec2:UnassignPrivateIpAddresses",
    ]
    resources = ["*"]
  }

  # 정의(dags/)·코드(code/) 읽기, Athena 결과와 dbt 테이블 데이터 쓰기
  statement {
    sid = "SpikeBucket"
    actions = [
      "s3:GetObject", "s3:GetObjectVersion", "s3:PutObject", "s3:DeleteObject",
      "s3:ListBucket", "s3:GetBucketLocation", "s3:AbortMultipartUpload",
    ]
    resources = [aws_s3_bucket.spike.arn, "${aws_s3_bucket.spike.arn}/*"]
  }

  statement {
    sid       = "ReadRaw"
    actions   = ["s3:GetObject", "s3:ListBucket", "s3:GetBucketLocation"]
    resources = [data.aws_s3_bucket.raw.arn, "${data.aws_s3_bucket.raw.arn}/*"]
  }

  statement {
    sid = "Athena"
    actions = [
      "athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults",
      "athena:StopQueryExecution", "athena:GetWorkGroup", "athena:GetDataCatalog",
      "athena:ListQueryExecutions",
    ]
    resources = [
      aws_athena_workgroup.spike.arn,
      "arn:aws:athena:${var.region}:${local.acct}:datacatalog/AwsDataCatalog",
    ]
  }

  # dbt-athena가 Iceberg 테이블을 만들고 바꾸는 데 쓰는 Glue 권한. 스파이크 DB로만 한정한다.
  statement {
    sid = "Glue"
    actions = [
      "glue:GetDatabase", "glue:GetDatabases",
      "glue:GetTable", "glue:GetTables", "glue:CreateTable", "glue:UpdateTable",
      "glue:DeleteTable", "glue:BatchDeleteTable", "glue:GetTableVersions",
      "glue:GetPartition", "glue:GetPartitions", "glue:BatchGetPartition",
      "glue:BatchCreatePartition", "glue:BatchDeletePartition",
    ]
    resources = [
      "arn:aws:glue:${var.region}:${local.acct}:catalog",
      "arn:aws:glue:${var.region}:${local.acct}:database/${local.glue_db}",
      "arn:aws:glue:${var.region}:${local.acct}:table/${local.glue_db}/*",
    ]
  }
}

resource "aws_iam_role_policy" "mwaa" {
  count = var.create_mwaa ? 1 : 0

  name   = "gh-archive-spike-mwaa"
  role   = aws_iam_role.mwaa[0].id
  policy = data.aws_iam_policy_document.mwaa.json
}
