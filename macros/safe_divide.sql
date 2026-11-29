{% macro safe_divide(numerator, denominator) %}
    case
        when {{ denominator }} = 0 or {{ denominator }} is null
        then null
        -- Athena(Trino)는 정수끼리 나누면 몫만 남긴다 (3 / 4 = 0). 실수로 바꿔 나눈다.
        else cast({{ numerator }} as double) / {{ denominator }}
    end
{% endmacro %}
