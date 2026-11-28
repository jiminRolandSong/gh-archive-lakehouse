# Glue 데이터베이스: 계층마다 하나 (ADR-001, 004).
# dbt 기본 규칙(<target schema>_<custom schema>)에 맞춰, target schema를 gh_archive로 두면
# 모델의 schema 설정(bronze/silver/gold)이 그대로 아래 이름이 된다.
# raw는 S3 raw 경로를 읽는 Athena 외부 테이블용이다.

locals {
  glue_databases = {
    raw    = "S3 raw JSON을 읽는 Athena 외부 테이블"
    bronze = "bronze_events (Iceberg, payload JSON 문자열)"
    silver = "silver_events, silver_pr_labels (Iceberg)"
    gold   = "기존 마트 4개 + daily_insights (Iceberg)"
  }
}

resource "aws_glue_catalog_database" "layer" {
  for_each = local.glue_databases

  name        = "gh_archive_${each.key}"
  description = each.value
}
