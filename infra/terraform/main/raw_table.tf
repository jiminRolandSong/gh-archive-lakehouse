# S3 raw 버킷의 GH Archive 시간 파일(JSON, gzip)을 그대로 읽는 Athena 외부 테이블 (ADR-022).
# dbt bronze_events의 원천이다 (models/bronze/sources.yml).
#
# - 파티션 프로젝션: S3 경로 raw/year=/month=/day=/hour=/에서 파티션을 계산한다.
#   새 시간 파일이 올라와도 파티션을 등록(MSCK, Glue 크롤러)할 필요가 없다.
# - actor·repo·payload는 문자열로 선언한다. OpenX JSON SerDe는 객체를 원본 JSON 문자열로 돌려준다.
#   bronze가 원본을 그대로 보존하고, silver가 필요한 칸만 꺼낸다 (ADR-004).
# - created_at도 문자열('2026-07-22T14:00:01Z')로 읽고 dbt에서 timestamp로 바꾼다.
# 1단계 스파이크(bench/spike/athena/01_raw_events_external.sql)와 같은 구조다.

locals {
  raw_location = "s3://${aws_s3_bucket.raw.bucket}/raw/"
}

resource "aws_glue_catalog_table" "raw_events" {
  name          = "raw_events"
  database_name = aws_glue_catalog_database.layer["raw"].name
  description   = "GH Archive 시간 파일 (S3 raw, JSON gzip). 파티션 = 파일이 올라온 시간(UTC)"
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    EXTERNAL       = "TRUE"
    classification = "json"

    "projection.enabled" = "true"

    # raw는 2026-06부터 있다. 2030년이 되면 범위를 늘린다.
    "projection.year.type"   = "integer"
    "projection.year.range"  = "2026,2030"
    "projection.month.type"  = "integer"
    "projection.month.range" = "1,12"

    # 경로가 month=07, day=05, hour=09처럼 두 자리다 (ingestion/lambda_function.py build_s3_key)
    "projection.month.digits" = "2"
    "projection.day.type"     = "integer"
    "projection.day.range"    = "1,31"
    "projection.day.digits"   = "2"
    "projection.hour.type"    = "integer"
    "projection.hour.range"   = "0,23"
    "projection.hour.digits"  = "2"

    "storage.location.template" = "${local.raw_location}year=$${year}/month=$${month}/day=$${day}/hour=$${hour}/"
  }

  partition_keys {
    name = "year"
    type = "int"
  }
  partition_keys {
    name = "month"
    type = "int"
  }
  partition_keys {
    name = "day"
    type = "int"
  }
  partition_keys {
    name = "hour"
    type = "int"
  }

  storage_descriptor {
    location      = local.raw_location
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
    }

    columns {
      name = "id"
      type = "string"
    }
    columns {
      name = "type"
      type = "string"
    }
    columns {
      name    = "actor"
      type    = "string"
      comment = "원본 JSON 객체 문자열"
    }
    columns {
      name    = "repo"
      type    = "string"
      comment = "원본 JSON 객체 문자열 (빈 객체 {}인 이벤트가 있다)"
    }
    columns {
      name    = "payload"
      type    = "string"
      comment = "이벤트 타입별 내용, 원본 JSON 객체 문자열"
    }
    columns {
      name    = "created_at"
      type    = "string"
      comment = "ISO 8601 UTC 문자열"
    }
  }
}
