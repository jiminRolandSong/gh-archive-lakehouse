# ADR-034: gold 마트 이름을 mart_language_trends에서 mart_activity_trends로 바꾼다

한국어 · [English](034-rename-activity-trends-mart.en.md)

- 상태: 승인 (2026-12-25)
- 관련: ADR-005·014·021 (Q3와 마트), ADR-023 (gold 마트), ADR-026 (Streamlit용 내보내기)

## 배경
이 마트는 이벤트 카테고리(code, star, issue 등)별 일 집계와 7일 전 비교다. 프로그래밍 언어 데이터는 없어서 이름이 오해를 준다.

## 결정
- 마트 이름을 `mart_activity_trends`로 바꾼다. 계산 로직과 칸은 그대로다.
- 내보내기 파일은 처음부터 `exports/gold/activity_trends.json`이라 바꾸지 않는다. Streamlit은 이 파일만 읽으므로 배포 순서와 상관없이 계속 동작한다.
- 벤치마크 쿼리 ID `q3_language_trends`는 바꾸지 않는다. SQL 파일이 `FROZEN.json`으로 동결되어 있고 지난 결과 행이 이 이름을 쓴다. 문서에서는 Q3를 "활동 추세(이벤트 카테고리별)"로 설명한다.
- 이전 ADR의 본문은 고치지 않는다. 거기 나오는 `mart_language_trends`는 이 마트의 옛 이름이다.

## 결과
- 배포하면 dbt가 새 테이블을 만든다. 옛 Glue 테이블 `gh_archive_gold.mart_language_trends`는 dbt가 지우지 않으며, 더 갱신되지 않는 채로 남는다.
- 옛 테이블 삭제는 새 마트로 매일 작업이 성공하는 것을 본 뒤 사람이 결정한다.
