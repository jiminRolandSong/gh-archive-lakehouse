# 기존 raw 버킷 (v1 Lambda가 GH Archive 파일을 올리는 곳). 새로 만들지 않고 가져온다(import).
# 2026-11-28 조회한 현재 설정을 그대로 코드로 옮긴다 (ADR-020 §3).
# - 버전 관리: 꺼짐. 같은 키에 덮어쓰는 구조라 켜면 옛 사본만 쌓인다. 그래서 versioning 리소스를 두지 않는다.
# - 수명 주기 규칙: 없음. 7월 raw는 벤치마크 원본이라 자동으로 지우지 않는다.

import {
  to = aws_s3_bucket.raw
  id = var.raw_bucket_name
}

import {
  to = aws_s3_bucket_public_access_block.raw
  id = var.raw_bucket_name
}

import {
  to = aws_s3_bucket_server_side_encryption_configuration.raw
  id = var.raw_bucket_name
}

resource "aws_s3_bucket" "raw" {
  bucket = var.raw_bucket_name

  # 운영 중인 원본 데이터. Terraform 실수로 지워지지 않게 막는다.
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "raw" {
  bucket = aws_s3_bucket.raw.id

  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "raw" {
  bucket = aws_s3_bucket.raw.id

  rule {
    # 현재 설정에 켜져 있다 (import plan에서 확인). 요청 수를 줄이는 S3 기능이라 그대로 둔다.
    bucket_key_enabled = true

    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
