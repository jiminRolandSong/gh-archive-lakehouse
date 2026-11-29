-- PG 인덱스 레이아웃 2/2: repo_id B-tree (CLAUDE.md §5-12). Q6(저장소 하나) 같은 점 조회용.
create index silver_events_btree_repo_id on silver_events (repo_id)
