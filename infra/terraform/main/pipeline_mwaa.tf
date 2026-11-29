# 매일 작업(MWAA Serverless)의 코드 버킷과 실행 역할 (ADR-003).
# 워크플로 자체는 phase 3 PR 6에서 만든다. 이 PR에서는 네트워크 확인 워크플로를
# 사람이 CLI로 한 번 만들어 돌리고 지운다 (orchestration/mwaa/README.md).

# ---------- 코드·정의 버킷 ----------
# MWAA Serverless는 워크플로 정의(YAML)와 코드(zip) 버킷에 버전 관리를 요구한다 (스파이크).
# lake 버킷은 버전 관리를 일부러 끄므로(VACUUM 뒤 옛 파일이 남지 않게) 따로 둔다.

resource "aws_s3_bucket" "mwaa" {
  bucket = "gh-archive-mwaa-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_ownership_controls" "mwaa" {
  bucket = aws_s3_bucket.mwaa.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "mwaa" {
  bucket = aws_s3_bucket.mwaa.id

  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "mwaa" {
  bucket = aws_s3_bucket.mwaa.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "mwaa" {
  bucket = aws_s3_bucket.mwaa.id

  versioning_configuration {
    status = "Enabled"
  }
}

# 코드 zip(약 30MB)을 올릴 때마다 옛 버전이 쌓이므로 30일 뒤 지운다.
resource "aws_s3_bucket_lifecycle_configuration" "mwaa" {
  bucket = aws_s3_bucket.mwaa.id

  rule {
    id     = "expire-old-versions"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 30
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }

  depends_on = [aws_s3_bucket_versioning.mwaa]
}

# ---------- 실행 역할 ----------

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
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "mwaa" {
  name               = "gh-archive-pipeline-mwaa"
  assume_role_policy = data.aws_iam_policy_document.mwaa_assume.json
}

locals {
  glue_db_names = [for db in aws_glue_catalog_database.layer : db.name]
  # 값은 Terraform 밖에서 넣는다 (state에 키가 남지 않게): orchestration/mwaa/README.md
  anthropic_key_parameter = "/gh-archive/anthropic-api-key"
}

# 매일 작업에 필요한 것만 준다 (스파이크 역할을 운영 리소스에 맞춘 것).
data "aws_iam_policy_document" "mwaa" {
  statement {
    sid       = "TaskLogs"
    actions   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:${var.region}:${local.account_id}:log-group:/aws/mwaa-serverless/*"]
  }

  # 문서: 워커를 VPC에 띄울 때 네트워크 카드를 다룬다
  statement {
    sid = "VpcAccess"
    actions = [
      "ec2:CreateNetworkInterface",
      "ec2:DeleteNetworkInterface",
      "ec2:DescribeNetworkInterfaces",
      "ec2:DescribeSubnets",
      "ec2:DescribeSecurityGroups",
      "ec2:DescribeVpcs",
      "ec2:AssignPrivateIpAddresses",
      "ec2:UnassignPrivateIpAddresses",
    ]
    resources = ["*"]
  }

  # 워크플로 정의와 코드 zip 읽기
  statement {
    sid       = "ReadCode"
    actions   = ["s3:GetObject", "s3:GetObjectVersion", "s3:ListBucket", "s3:GetBucketLocation"]
    resources = [aws_s3_bucket.mwaa.arn, "${aws_s3_bucket.mwaa.arn}/*"]
  }

  statement {
    sid       = "ReadRaw"
    actions   = ["s3:GetObject", "s3:ListBucket", "s3:GetBucketLocation"]
    resources = [aws_s3_bucket.raw.arn, "${aws_s3_bucket.raw.arn}/*"]
  }

  # Iceberg 테이블(warehouse/)과 Athena 결과(athena-results/). VACUUM이 옛 파일을 지운다.
  statement {
    sid = "ReadWriteLake"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
      "s3:ListBucket",
      "s3:GetBucketLocation",
      "s3:AbortMultipartUpload",
    ]
    resources = [aws_s3_bucket.lake.arn, "${aws_s3_bucket.lake.arn}/*"]
  }

  statement {
    sid = "Athena"
    actions = [
      "athena:StartQueryExecution",
      "athena:GetQueryExecution",
      "athena:GetQueryResults",
      "athena:StopQueryExecution",
      "athena:GetWorkGroup",
      "athena:GetDataCatalog",
      "athena:ListQueryExecutions",
    ]
    resources = [
      aws_athena_workgroup.main.arn,
      "arn:aws:athena:${var.region}:${local.account_id}:datacatalog/AwsDataCatalog",
    ]
  }

  # 인사이트의 Claude API 키 (SSM SecureString, 사람이 CLI로 넣는다, ADR-025)
  statement {
    sid       = "ReadApiKey"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.region}:${local.account_id}:parameter${local.anthropic_key_parameter}"]
  }

  # SecureString은 AWS 관리 키(aws/ssm)로 암호화된다. SSM을 거친 복호화만 허용한다.
  statement {
    sid       = "DecryptApiKey"
    actions   = ["kms:Decrypt"]
    resources = ["arn:aws:kms:${var.region}:${local.account_id}:key/*"]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.${var.region}.amazonaws.com"]
    }
  }

  # dbt-athena가 Iceberg 테이블을 만들고 바꾼다. gh_archive_* DB로만 한정한다.
  statement {
    sid = "Glue"
    actions = [
      "glue:GetDatabase",
      "glue:GetDatabases",
      "glue:GetTable",
      "glue:GetTables",
      "glue:CreateTable",
      "glue:UpdateTable",
      "glue:DeleteTable",
      "glue:BatchDeleteTable",
      "glue:GetTableVersions",
      "glue:GetPartition",
      "glue:GetPartitions",
      "glue:BatchGetPartition",
      "glue:BatchCreatePartition",
      "glue:BatchDeletePartition",
    ]
    resources = concat(
      ["arn:aws:glue:${var.region}:${local.account_id}:catalog"],
      [for name in local.glue_db_names : "arn:aws:glue:${var.region}:${local.account_id}:database/${name}"],
      [for name in local.glue_db_names : "arn:aws:glue:${var.region}:${local.account_id}:table/${name}/*"],
    )
  }
}

resource "aws_iam_role_policy" "mwaa" {
  name   = "daily-pipeline"
  role   = aws_iam_role.mwaa.id
  policy = data.aws_iam_policy_document.mwaa.json
}
