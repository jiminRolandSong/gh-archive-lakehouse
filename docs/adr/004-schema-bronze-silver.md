# ADR-004: 테이블 계층 = bronze + silver (+ 기존 마트는 gold)

한국어 · [English](004-schema-bronze-silver.en.md)

- 상태: 승인 (2026-11-16)
- 해결한 질문: Q2-1, Q2-2, Q2-3

## 결정
- 흐름: `S3 raw JSON → bronze → silver → gold(기존 dbt 마트)`
- **bronze**: 공통 컬럼(event_id, event_type, created_at, actor, repo) + `payload`는 JSON 문자열 그대로. 원본 보존용.
- **silver**: 공통 컬럼 + 자주 쓰는 payload 필드를 타입 컬럼으로 추출. **원본 JSON 컬럼은 두지 않는다.**
- silver로 추출할 payload 필드는 **벤치마크 쿼리가 실제로 쓰는 것만** 고른다 (ADR-005 쿼리 세트에서 역산).
- 벤치마크 대상은 기본적으로 silver. bronze는 "JSON vs 타입 컬럼" 실험(E5)에서만 쓴다.

## 검토한 선택지
| 안 | 탈락 이유 |
|---|---|
| 단일 와이드 테이블 (payload JSON) | payload 분석마다 JSON 파싱. silver가 할 일을 쿼리가 매번 하게 됨 |
| 이벤트 타입별 테이블 | 테이블이 15개 가까이 되고 dbt 모델과 벤치마크 대상이 늘어남. 주 5~8시간으로 감당 불가 |

## 근거
- 같은 질문을 bronze(JSON 파싱)와 silver(타입 컬럼)로 답하게 해서, 반정형 저장의 비용을 같은 데이터로 증명할 수 있다.
- bronze가 원본을 보존하므로, silver 필드를 바꿀 때 GH Archive를 다시 내려받지 않아도 된다.

## 대가
- 저장량이 약 2배가 된다 (수십 GB 기준으로 월 1~2달러).
- bronze JSON을 Athena로 풀스캔하면 비용이 몇 배로 튄다. bronze 대상 실험은 DuckDB 로컬 사본으로 돌리는 것을 기본으로 한다.
