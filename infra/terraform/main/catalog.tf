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

# 벤치마크용 Glue 데이터베이스: 레이아웃 × 규모마다 하나 (ADR-029).
# 이름 = gh_archive_bench_<레이아웃>_<규모>. 안의 테이블 이름은 silver와 같다 (silver_events·silver_pr_labels,
# bronze_day는 bronze_events). 변형 테이블은 실험이 읽는 테이블만 담는다 (ADR-031).
# 벤치마크 SQL은 테이블 이름만 쓰고, 실행기가 어느 데이터베이스를 읽을지 고른다.
# 테이블은 bench/layouts/<레이아웃>/의 CTAS로 사람이 한 번 만들고 고정한다 (Terraform은 데이터베이스만).
# 위의 layer와 다른 리소스로 둔다: 매일 작업 역할(pipeline_mwaa.tf)이 이 데이터베이스에 권한을 받지 않고,
# 매일 VACUUM 대상도 아니어서 스냅샷이 바뀌지 않는다.
# 5단계 레이아웃 실험의 변형 테이블은 bench_layouts에 레이아웃을 추가해서 만든다. L 규모는 2차이고 silver_day만 만든다 (ADR-033).

locals {
  # silver_day = 규모별 고정 테이블 (ADR-029). 나머지는 5단계 레이아웃 실험 변형 테이블 (ADR-031):
  # silver_nopart = E1 파티션 없음, silver_hourly = E2 1시간씩 INSERT, bronze_day = E5 bronze 사본
  # 2차 (ADR-033): silver_day_rg24 = E2 행 그룹 통제, silver_day_sorted = E3 repo_id 정렬 (PyIceberg로 쓴다)
  bench_layouts = ["silver_day", "silver_nopart", "silver_hourly", "bronze_day", "silver_day_rg24", "silver_day_sorted"]
  bench_scales  = ["xs", "s", "m"]
  bench_databases = {
    for pair in concat(setproduct(local.bench_layouts, local.bench_scales), [["silver_day", "l"]]) :
    "${pair[0]}_${pair[1]}" => "벤치마크 고정 테이블: 레이아웃 ${pair[0]}, 규모 ${upper(pair[1])} (ADR-029)"
  }
}

resource "aws_glue_catalog_database" "bench" {
  for_each = local.bench_databases

  name        = "gh_archive_bench_${each.key}"
  description = each.value
}
