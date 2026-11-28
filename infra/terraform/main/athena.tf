# 모든 Athena 쿼리(dbt, 벤치마크)는 이 workgroup에서 실행한다.
# 쿼리당 스캔 상한을 넘으면 쿼리가 취소된다 (CLAUDE.md §6).
# enforce를 켜서 클라이언트가 결과 위치나 상한을 바꿀 수 없게 한다.

resource "aws_athena_workgroup" "main" {
  name = "gh-archive"

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = var.athena_scan_limit_bytes

    engine_version {
      selected_engine_version = "Athena engine version 3"
    }

    result_configuration {
      output_location = "s3://${aws_s3_bucket.lake.bucket}/athena-results/"

      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}
