# 스파이크용 공용 리소스: 결과 버킷, Glue DB, Athena workgroup (ADR-018).
# 기존 운영 리소스(raw 버킷, Lambda, EventBridge)는 만들거나 바꾸지 않는다.

data "aws_caller_identity" "current" {}

# 기존 raw 버킷: 읽기 권한을 주기 위해 ARN만 참조한다.
data "aws_s3_bucket" "raw" {
  bucket = var.raw_bucket_name
}

# 스파이크 전용 버킷: Athena 결과와 스파이크용 Iceberg 테이블을 둔다.
# destroy할 때 안의 파일까지 지우도록 force_destroy를 켠다.
resource "aws_s3_bucket" "spike" {
  bucket        = "gh-archive-spike-${data.aws_caller_identity.current.account_id}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "spike" {
  bucket                  = aws_s3_bucket.spike.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "spike" {
  bucket = aws_s3_bucket.spike.id

  rule {
    id     = "expire-athena-results"
    status = "Enabled"

    filter {
      prefix = "athena-results/"
    }

    expiration {
      days = 7
    }
  }
}

resource "aws_glue_catalog_database" "spike" {
  name = "gh_archive_spike"
}

# 스캔 상한이 걸린 workgroup. 모든 스파이크 쿼리는 여기서 실행한다.
resource "aws_athena_workgroup" "spike" {
  name          = "gh-archive-spike"
  force_destroy = true

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = var.athena_scan_limit_bytes

    engine_version {
      selected_engine_version = "Athena engine version 3"
    }

    result_configuration {
      output_location = "s3://${aws_s3_bucket.spike.bucket}/athena-results/"
    }
  }
}
