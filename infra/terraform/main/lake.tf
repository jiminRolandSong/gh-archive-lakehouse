# 레이크 버킷: Iceberg 테이블(warehouse/)과 Athena 쿼리 결과(athena-results/)를 둔다.
# raw에서 언제든 다시 만들 수 있는 데이터라 prevent_destroy는 걸지 않는다.

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "lake" {
  bucket = "gh-archive-lake-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_ownership_controls" "lake" {
  bucket = aws_s3_bucket.lake.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "lake" {
  bucket = aws_s3_bucket.lake.id

  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# 버전 관리는 켜지 않는다. 되돌리기는 Iceberg 스냅샷(7일, ADR-007)이 맡고,
# 버전 관리를 켜면 VACUUM이 지운 파일이 이전 버전으로 남아 저장 요금이 계속 나간다.

resource "aws_s3_bucket_lifecycle_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id

  # Athena 결과 파일은 7일 뒤 지운다. 결과 캐시는 쓰지 않으므로(CLAUDE.md §5) 오래 둘 이유가 없다.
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

  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"

    filter {}

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}
