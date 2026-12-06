"""E5 bronze Q4가 v1 Q4와 같은 답을 내는지 작은 예시 데이터로 확인한다 (ADR-031 결정 2).

bronze Q4는 JSON을 그 자리에서 파싱하고, v1 Q4는 미리 펼친 silver_pr_labels를 읽는다.
같은 이벤트에서 두 쿼리의 결과 해시가 다르면 E5 측정은 무효다 (CLAUDE.md §5-7).
예시에는 같은 event_id 중복, labeled가 아닌 이벤트, 빈 라벨 배열, 다른 이벤트 종류를 넣는다.
DuckDB가 필요하다 (requirements-bench.txt). 없으면 건너뛴다 (CI는 requirements-dev.txt만 설치).
"""

import pytest
from common import query_path, result_fingerprint

duckdb = pytest.importorskip("duckdb")

BRONZE_ROWS = """
create table bronze_events as select * from (values
    ('1', 'PullRequestEvent', timestamp '2026-07-22 10:00:00', '{"id":7}', '{"id":100}',
     '{"action":"labeled","pull_request":{"number":5},"labels":[{"name":"bug"},{"name":"ui"}]}'),
    ('1', 'PullRequestEvent', timestamp '2026-07-22 10:00:00', '{"id":7}', '{"id":100}',
     '{"action":"labeled","pull_request":{"number":5},"labels":[{"name":"bug"},{"name":"ui"}]}'),
    ('2', 'PullRequestEvent', timestamp '2026-07-22 11:00:00', '{"id":8}', '{"id":100}',
     '{"action":"labeled","pull_request":{"number":5},"labels":[{"name":"bug"}]}'),
    ('3', 'PullRequestEvent', timestamp '2026-07-22 12:00:00', '{"id":8}', '{"id":200}',
     '{"action":"labeled","pull_request":{"number":9},"labels":[{"name":"bug"}]}'),
    ('4', 'PullRequestEvent', timestamp '2026-07-22 12:00:00', '{"id":8}', '{"id":200}',
     '{"action":"opened","pull_request":{"number":9},"labels":[{"name":"wip"}]}'),
    ('5', 'PullRequestEvent', timestamp '2026-07-23 01:00:00', '{"id":8}', '{"id":200}',
     '{"action":"labeled","pull_request":{"number":9},"labels":[]}'),
    ('6', 'PushEvent', timestamp '2026-07-23 01:00:00', '{"id":8}', '{"id":200}',
     '{"action":"labeled"}')
) as t (event_id, event_type, created_at, actor, repo, payload)
"""

# 위 bronze에서 silver_pr_labels 모델(models/silver/silver_pr_labels.sql)이 만드는 행을 손으로 적은 것.
# 중복 제거 후 labeled 이벤트 1·2·3의 라벨을 펼친다 (이벤트 5는 라벨이 없어 행이 없다).
SILVER_ROWS = """
create table silver_pr_labels as select * from (values
    ('1', timestamp '2026-07-22 10:00:00', 100::bigint, 7::bigint, 5, 'bug'),
    ('1', timestamp '2026-07-22 10:00:00', 100::bigint, 7::bigint, 5, 'ui'),
    ('2', timestamp '2026-07-22 11:00:00', 100::bigint, 8::bigint, 5, 'bug'),
    ('3', timestamp '2026-07-22 12:00:00', 200::bigint, 8::bigint, 9, 'bug')
) as t (event_id, created_at, repo_id, actor_id, pr_number, label_name)
"""


def run(setup_sql: str, layout: str) -> list[tuple]:
    con = duckdb.connect()
    con.execute(setup_sql)
    sql = query_path(layout, "duckdb", "q4_label_usage").read_text(encoding="utf-8")
    return con.execute(sql).fetchall()


def test_bronze_q4_counts_labeled_prs():
    rows = run(BRONZE_ROWS, "bronze_day")
    # bug: PR (100,5)와 (200,9) → 2개, 저장소 2개. ui: PR (100,5) → 1개
    assert sorted((str(r[0]), r[1], r[2], r[3], r[4]) for r in rows) == [
        ("2026-07-22", "bug", 2, 2, 1),
        ("2026-07-22", "ui", 1, 1, 2),
    ]


def test_bronze_q4_matches_v1_q4_on_silver():
    bronze = run(BRONZE_ROWS, "bronze_day")
    silver = run(SILVER_ROWS, "silver_day")
    assert result_fingerprint(bronze) == result_fingerprint(silver)
