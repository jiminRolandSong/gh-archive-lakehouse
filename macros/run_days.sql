{#
  매일 증분의 "날짜 범위 교체" (ADR-007 §2, ADR-022).

  처리할 날짜(UTC)는 dbt 변수로 받는다. 둘 다 포함한다.
    dbt build --vars "{start_day: 2026-07-20, end_day: 2026-07-26}"
  변수가 없으면 어제 하루다 (매일 작업의 기본값).

  모델은 이 범위의 행만 만들고, 대상 테이블에서 같은 범위를 먼저 지운 뒤 붙인다.
  그래서 같은 범위를 다시 돌려도 중복이 없다 (멱등).
#}

{# 처리할 날짜 목록 (date 객체). 시작보다 끝이 앞이면 멈춘다. #}
{% macro run_days() %}
    {%- set yesterday = (run_started_at - modules.datetime.timedelta(days=1)).date() -%}
    {%- set start = modules.datetime.date.fromisoformat(var('start_day', yesterday) | string) -%}
    {%- set end = modules.datetime.date.fromisoformat(var('end_day', start) | string) -%}
    {%- if end < start -%}
        {%- set message = 'end_day(' ~ end ~ ')가 start_day(' ~ start ~ ')보다 앞입니다' -%}
        {%- do exceptions.raise_compiler_error(message) -%}
    {%- endif -%}
    {%- set days = [] -%}
    {%- for offset in range((end - start).days + 1) -%}
        {%- do days.append(start + modules.datetime.timedelta(days=offset)) -%}
    {%- endfor -%}
    {{ return(days) }}
{% endmacro %}


{#
  created_at이 처리 범위 안인 행만 고르는 조건.
  Iceberg day 파티션은 created_at 조건으로 해당 날짜 파일만 읽는다.
#}
{% macro created_at_in_run_days(column='created_at') %}
    {%- set days = run_days() -%}
    {%- set next_day = days[-1] + modules.datetime.timedelta(days=1) -%}
    {{ column }} >= timestamp '{{ days[0] }} 00:00:00'
    and {{ column }} < timestamp '{{ next_day }} 00:00:00'
{%- endmacro %}


{#
  raw 외부 테이블에서 읽을 시간 파일 (파티션 year/month/day/hour).
  처리 범위의 날짜 파일 전부 + 다음 날 0시~late_hours시 파일.
  이벤트가 다음 시간 파일에 늦게 실리는 경우가 있어서다 (M에서 날짜 경계 중복 12건).
  늦게 실린 행도 created_at으로 걸러 원래 날짜에 넣는다.
#}
{% macro raw_partitions_for_run_days() %}
    {%- set days = run_days() -%}
    {%- set next_day = days[-1] + modules.datetime.timedelta(days=1) -%}
    (
    {%- for day in days %}
        (year = {{ day.year }} and month = {{ day.month }} and day = {{ day.day }}) or
    {%- endfor %}
        (
            year = {{ next_day.year }} and month = {{ next_day.month }}
            and day = {{ next_day.day }} and hour <= {{ var('late_hours') }}
        )
    )
{%- endmacro %}


{#
  pre_hook: 대상 테이블에서 처리 범위를 지운다. 날짜 파티션을 통째로 지우므로
  Athena가 삭제 파일 없이 메타데이터만 바꾼다 (스파이크 #6, ADR-007 §2).
  테이블이 아직 없는 첫 실행에서는 빈 문자열이라 dbt가 건너뛴다.
#}
{% macro delete_run_days() %}
    {%- if is_incremental() -%}
        delete from {{ this }} where {{ created_at_in_run_days() }}
    {%- endif -%}
{% endmacro %}
