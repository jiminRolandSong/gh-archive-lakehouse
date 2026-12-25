"""5단계 레이아웃 실험 정의: 무엇을 무엇과 비교하나 (layout_calc.py와 layout_report.py가 쓴다).

layout_calc.py가 300줄을 넘어 나눴다 (CLAUDE.md §4). 로직 없이 데이터만 둔다.
"""

# 5단계 실험 (ADR-013·031·033). 1차는 기준이 모두 silver_day. 2차의 E2a·E2b·E3는 silver_day_rg24를 거쳐 비교한다.
E2_QUERIES = ["q1_trending_repos", "q2_contributor_retention", "q3_language_trends"]
EXPERIMENTS = [
    {
        "id": "E1",
        "title": "파티션 있음 vs 없음 (Q5 특정 하루)",
        "engines": ["duckdb", "athena"],
        "pairs": [(("silver_day", "q5_one_day"), ("silver_nopart", "q5_one_day"))],
    },
    {
        "id": "E2",
        "title": "파티션당 파일 1개 vs 1시간마다 쓴 작은 파일 (Q1~Q3)",
        "engines": ["duckdb"],
        "pairs": [(("silver_day", q), ("silver_hourly", q)) for q in E2_QUERIES],
    },
    {
        "id": "E2a",
        "title": "파일 수는 같고(하루 1개) 행 그룹 수만 다름: 1개 vs 약 24개 (Q1~Q3)",
        "engines": ["duckdb"],
        "pairs": [(("silver_day", q), ("silver_day_rg24", q)) for q in E2_QUERIES],
    },
    {
        "id": "E2b",
        "title": "행 그룹 수는 비슷하고 파일 수가 다름: 하루 1개 vs 24개 (Q1~Q3)",
        "engines": ["duckdb"],
        "pairs": [(("silver_day_rg24", q), ("silver_hourly", q)) for q in E2_QUERIES],
    },
    {
        "id": "E3",
        "title": "정렬 없음 vs 하루 안에서 repo_id 정렬 (Q6 저장소 하나)",
        "engines": ["duckdb"],
        "pairs": [
            (("silver_day_rg24", "q6_one_repo"), ("silver_day_sorted", "q6_one_repo"))
        ],
    },
    {
        "id": "E4",
        "title": "모든 칸 vs 두 칸 (Q7a vs Q7b, 같은 테이블)",
        "engines": ["duckdb", "athena"],
        "pairs": [
            (("silver_day", "q7a_all_columns"), ("silver_day", "q7b_two_columns"))
        ],
    },
    {
        "id": "E5",
        "title": "silver 타입 칸 vs bronze JSON 파싱 (Q4 라벨)",
        "engines": ["duckdb"],
        "pairs": [(("silver_day", "q4_label_usage"), ("bronze_day", "q4_label_usage"))],
    },
]
