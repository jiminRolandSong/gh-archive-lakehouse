# 0단계 설계: GH Archive 레이크하우스와 쿼리 엔진 벤치마크

한국어 · [English](phase0-design.en.md)

> 상태: **0단계 결정 완료 (2026-11-16), 외부 리뷰 반영 (ADR-015), 1단계 스파이크 완료 (2026-11-28: ADR-016 고정 기간 7월·Q4 정의, ADR-017 정식 측정은 EC2, ADR-018 스파이크용 Terraform, ADR-019 새 저장소, ADR-003 MWAA + NAT 인스턴스 승인, ADR-007 파티션 교체, ADR-013 E3 방법, ADR-015 silver 판단).** 2단계 완료 (ADR-020 Terraform 기준). 3단계 완료 (ADR-021\~027). 4단계 완료 (ADR-028 PG 설정·재현성 임계값, ADR-029 규모별 고정 테이블, ADR-030 재현성 결과 처리·콜드 5회). 5·6단계 1차 측정 완료 (2026-12-06 EC2 세션, ADR-031 변형 테이블·E5 쿼리 위치, ADR-032 방향 확정 규칙). 7단계 완료로 1차 완성선 끝 (2026-12-12, 깨끗한 EC2 재현 `docs/phase7-reproduction.md`). 5·6단계 2차 측정 완료 (2026-12-26, ADR-033, 결과 `docs/phase5-6-second-round-results.md`). 남은 결정은 §8 "작은 미결정"뿐이다.
> 결정마다 상세 근거는 `docs/adr/`에 있다. 이 문서는 전체 그림과 "왜 이렇게 했는지"의 요약이다. 스파이크 진행 상황은 `docs/spike/phase1-results.md`.

---

## 0. 프로젝트 한 줄 정의

**같은 GH Archive 데이터와 같은 쿼리를, Iceberg 테이블의 저장 방식과 쿼리 엔진만 바꿔 가며 측정하고, 차이가 왜 나는지 저장 구조로 설명한다.**

- 측정하는 숫자: **실행 시간, 읽은 데이터 양, 쿼리당 비용**
- 실험은 두 종류로 분리한다. 섞지 않는다.
  - **레이아웃 실험** (엔진 고정, 저장 방식만 변경): 통제 실험. 원인 분석의 중심.
  - **엔진 비교** (테이블 고정, 엔진만 변경): 실행 위치와 과금 방식이 엔진마다 달라서, 조건을 표에 함께 적는 맥락 비교.

---

## 1. 결정 요약

| # | 결정 | 한 줄 이유 | ADR |
|---|---|---|---|
| 1 | 쓰기 엔진 = **Athena**, 카탈로그 = **Glue**, 컴팩션 = Athena `OPTIMIZE` (2026-11-29 매일 작업에서 뺌, ADR-024) | Iceberg가 처음이라 불확실한 도구를 줄인다. dbt-athena가 가장 성숙했고 비용은 무시할 수준 | 001 |
| 2 | 수집 = **EventBridge → Lambda → S3** (Airflow에서 분리) | 노트북이 꺼져도 수집이 끊기지 않는다. 변환은 늦게 돌아도 따라잡는다 | 002 |
| 3 | 변환 오케스트레이션 = **MWAA Serverless + 사설 VPC + NAT 인스턴스** (스파이크 결과로 승인, 3단계에서 NAT 경로 확인 실패 시 GitHub Actions), dbt는 **하루 1회** | Airflow를 AWS 안에서 유지. 기본 네트워크로는 Athena·Glue에 닿지 않고 인사이트에 인터넷이 필요해 NAT 인스턴스(월 약 $7)를 둔다. 대시보드가 일 단위라 매시 실행은 불필요 | 003, 015 |
| 4 | 계층 = **bronze + silver + gold(기존 마트)** | 원본 보존 + "JSON vs 타입 컬럼" 실험이 공짜로 생긴다 | 004 |
| 5 | 쿼리 출처 = **기존 마트 4개 + 메커니즘 확인용 3개** | 실제 대시보드 쿼리로 이야기하고, 확인용 쿼리로 원인을 분리해 증명 | 005, 014 |
| 6 | silver = **silver_events + silver_pr_labels**, 쿼리가 쓰는 칸만. event_id는 string | 쓰지 않는 칸은 넣지 않는다. 라벨 리스트는 평평한 별도 테이블로 | 006 |
| 7 | 파티션 = **`day(created_at)`** | 모든 쿼리가 날짜 기준. 증분 merge가 최근 1\~2일만 건드림 | 006 |
| 8 | 정렬 = **없음** (실험 변수로만) | Athena 정렬 지원이 불확실. 측정한 뒤에 기본값으로 올릴지 결정 | 007 |
| 9 | 컴팩션 = **매일, 어제 파티션만** (2026-11-29 뺌: 파티션마다 이미 파일 1개, ADR-024) / 스냅샷 = **7일 보관** | 규칙이 단순하다. 7일이면 잘못된 dbt 실행을 되돌리는 장애 대응이 가능 | 007 |
| 10 | 엔진 = **DuckDB + Athena + PostgreSQL(힙 / 인덱스 두 버전)** + **Snowflake 네이티브 기준값(Q1\~Q4)**. Trino 제외, Snowflake의 Iceberg 읽기는 하지 않음 (Snowflake 제거, ADR-027) | PG 인덱스(BRIN·B-tree) = "행 저장소가 어디까지 따라오나" (DBRE 이야기). Snowflake 기준값 = "옮기기 전과 후" | 008, 015 |
| 11 | 규모 = **XS(1시간)/S(1일)/M(7일)/L(30일)**, 기간 = **2026년 7월 고정** (10월에서 변경), 엔진 3개 모두 4단계 | 재현성을 위해 과거 기간을 고정. L이 있어야 월 코호트와 규모 확장을 볼 수 있음. 8월 중순 이후 GH Archive 수집이 불안정 | 009, 016 |
| 12 | 측정 = **콜드 5회(처음 결정은 3회, ADR-030) + 웜 5회(웜업 1회 제외), 중앙값**, 쿼리 순서 섞기, 결과 캐시 항상 끔 | 웜만 재면 노트북 엔진이 유리하게 왜곡된다 | 010, 030 |
| 13 | 데이터 위치 = **DuckDB·PG는 측정용 EC2의 로컬 디스크 사본, Athena는 S3** + DuckDB로 "로컬 vs S3" 1회 비교 (리전 내부) | 엔진이 아니라 네트워크를 재는 일을 막고, 네트워크 비중을 숫자로 제시 | 011, 017 |
| 14 | DuckDB·PG 비용 = **측정에 실제로 쓴 EC2(m7i.xlarge) 요금 × 실행 시간** | 0원 표기는 "다 로컬로 하면 되지 않나"라는 반론에 답할 수 없다. 환산이 아니라 실제 요금 | 012, 017 |
| 15 | 실험 = **E1\~E5** (E6 스냅샷 누적 제외) | E1\~E5로 핵심 원리를 모두 다룬다. E6은 기다리는 시간이 길다 | 013 |
| 16 | **1차 / 2차 완성선** 분리 | 주 5\~8시간 기준으로 전체 범위가 길다. 1차만으로 포트폴리오가 성립하게 한다 | 015 |
| 17 | silver가 너무 작을 경우의 대안을 미리 정함 (bronze로 규모 실험 / 기간 확장 / 스캔량·비용 중심 서술) | 칸 7개라 30일도 1\~2GB일 가능성. 모든 엔진이 비슷하게 빠르면 설명할 차이가 없다 | 015 |
| 18 | Q4 = 라벨별 **"라벨이 붙은 PR 수"** (`count(distinct repo_id, pr_number)`) 일별 Top 20. `payload.labels` 펼치기는 유지 | `payload.labels`는 PR의 현재 라벨 전체라 기존 `count(*)`는 중복 집계. 배열 펼치기를 남겨 E5를 지킨다 | 016 |
| 19 | **개발은 노트북(XS·S), 정식 측정은 EC2 m7i.xlarge On-Demand** (us-east-1, 측정할 때만 생성하고 끝나면 destroy, 자동 종료 예약) | Linux에서 콜드 상태를 만들 수 있고, 노트북 잡음(발열·백그라운드·코어 혼합)이 없다. 1차 전체 약 10\~15달러 추정 | 017 |
| 20 | 1단계 AWS 스파이크는 **`infra/terraform/spike/` 임시 Terraform**으로, 끝나면 destroy | "Terraform으로만" 규칙과 "Terraform은 2단계" 순서 충돌 해결 | 018 |
| 21 | 업그레이드는 **새 저장소 `gh-archive-lakehouse`**에서. v1 `gh-archive-dbt`는 그대로 두고, 필요한 파일만 수정 없이 가져와 시작 | v1이 "옮기기 전"으로 남고, 새 이력이 이 프로젝트의 변경만 담는다. AWS 리소스는 공유하므로 새 Lambda 배포는 기준값 측정 뒤 | 019 |

---

## 2. 아키텍처

```
GH Archive (hourly .json.gz)
   │  EventBridge (매시) → Lambda: 파일을 받아 S3에 올리기만 함
   ▼
S3 raw/year=/month=/day=/hour=/*.json.gz        ← 기존 경로 유지
   │  Athena 외부 테이블
   ▼
bronze_events (Iceberg)         payload = JSON 문자열 그대로
   │  dbt-athena
   ▼
silver_events (Iceberg, day 파티션)      silver_pr_labels (Iceberg, 라벨 1개 = 1행)
   │  dbt-athena
   ▼
gold: 기존 마트 4개 (trending, retention, activity_trends, label_usage) + daily_insights. 최근 90일만 계산 (ADR-023)
   │
   ▼
Streamlit + Claude 인사이트 (기능 추가 없음, 데이터 소스 연결만 변경)

카탈로그: AWS Glue
오케스트레이션: MWAA Serverless (사설 VPC + NAT 인스턴스, ADR-003)
  - 매일 1회: dbt build (증분) → VACUUM(7일)·gold 내보내기·Claude 인사이트를 나란히 (ADR-024~026)
벤치마크: bench/ → DuckDB(EC2 로컬 사본), Athena(S3), PostgreSQL(EC2에 적재, 힙 / 인덱스)
  - 정식 측정 환경: EC2 m7i.xlarge (측정할 때만 생성), 개발은 노트북 (ADR-017)
기준값: Snowflake 네이티브 테이블 (제거 전 1회 측정)
```

---

## 3. 현재 구조에서 바뀌는 부분 (코드 확인 기준)

> 작업은 새 저장소 `gh-archive-lakehouse`에서 한다 (ADR-019). 아래 "현재"는 v1 저장소 `gh-archive-dbt`(커밋 `f60c448`)의 상태이고, 새 저장소의 첫 커밋은 이 파일들을 수정 없이 가져온 것이다.

| 영역 | 현재 | 이후 |
|---|---|---|
| 수집 트리거 | 로컬 Airflow DAG가 Lambda 호출 (EventBridge 규칙은 꺼져 있음) | EventBridge 규칙 활성화 |
| Lambda | S3 업로드 + Snowflake `COPY INTO` | **S3 업로드만** (`copy_into_snowflake` 제거) |
| S3 raw 경로 | `raw/year=/month=/day=/hour=/` | 유지 |
| 저장소 | Snowflake RAW.raw_events | Iceberg bronze / silver / gold |
| dbt | dbt-snowflake, `payload:...::` VARIANT 문법, `lateral flatten`, `qualify`, `cluster_by` | dbt-athena, Athena JSON 함수와 `UNNEST`로 재작성. `int_pr_labels` → `silver_pr_labels` 테이블로 승격. `mart_label_usage`는 Q4 새 정의로 수정 (ADR-016) |
| 오케스트레이션 | 로컬 docker compose Airflow, 매시 실행, DAG 안에 Snowflake profile 직접 작성 | MWAA Serverless (YAML DAG, 사설 VPC + NAT 인스턴스), **하루 1회**. NAT 경로 확인 실패 시 GitHub Actions. 로컬 Airflow는 개발·백필 용도로만 |
| Snowflake 실험 코드 | `analyses/snowlake_setup/` (Stream/Task) | 새 저장소로 가져오지 않음 |
| 저장소 | `gh-archive-dbt` (v1) | `gh-archive-lakehouse` (새 저장소). v1은 기준값 측정 뒤 보관 처리 검토 |
| Streamlit | Snowflake 연결 | 매일 작업이 S3에 내보낸 JSON을 읽음 (ADR-026) |
| 인프라 | 수동 생성 | Terraform (S3, Glue, Athena workgroup, Lambda, EventBridge, IAM, Budgets, 측정용 EC2) |
| CI | 없음 | GitHub Actions (lint, pytest, XS 규모 dbt build) |
| 벤치마크 | 없음 | `bench/` 신규 |

---

## 4. 테이블 설계

### bronze_events
- 공통 컬럼(event_id, event_type, created_at, actor, repo) + `payload` JSON 문자열
- 원본 보존, E5 실험의 "JSON" 쪽

### silver_events (`day(created_at)` 파티션, 정렬 없음)
| 칸 | 타입 |
|---|---|
| event_id | string |
| event_type | string |
| created_at | timestamp |
| actor_id | bigint |
| actor_login | string |
| repo_id | bigint |
| repo_name | string |

### silver_pr_labels (`day(created_at)` 파티션, ADR-022)
| 칸 | 타입 |
|---|---|
| event_id, created_at, repo_id, repo_name, actor_id | silver_events와 동일 |
| pr_number | int |
| label_name, label_color | string |

- 원천: `PullRequestEvent` 중 `action = 'labeled'`의 `payload.labels`를 펼친다. `payload.labels`는 그 시점 PR의 라벨 전체다 (ADR-016).

### 유지 관리
- 매일: `VACUUM` (스냅샷 7일 보관). `OPTIMIZE`는 합칠 파일이 없어서 2026-11-29에 뺐다 (ADR-024)
- 목표 파일 크기: Iceberg 기본값 512MB (실측 후 조정)

---

## 5. 벤치마크 설계

### 엔진
| 엔진 | 데이터 위치 | 비용 계산 |
|---|---|---|
| DuckDB | EC2 로컬 디스크 사본 (+ S3 직접 읽기 1회 비교) | 실행 초 × m7i.xlarge 시간당 요금 / 3600 |
| Athena | S3 | 스캔 TB × $5, 쿼리당 최소 10MB |
| PostgreSQL (힙) | EC2의 PostgreSQL 일반 테이블에 적재, 인덱스 없음 | 위와 같음 |
| PostgreSQL (인덱스) | 같은 테이블 + `created_at` BRIN, `repo_id` B-tree. 인덱스 생성 시간과 크기도 기록 | 위와 같음 |
| Snowflake (기준값) | 기존 네이티브 테이블. **Q1\~Q4만, 제거 전 1회**. 엔진 비교 표와 분리해 "이전 구조"로 표시 | X-Small 크레딧 × 실행 시간 (60초 최소 과금 반영) |

> PG BRIN은 블록별 값 범위를 기록해 건너뛰는 방식으로, Iceberg 파일별 min/max 통계와 같은 원리다. "행 저장소도 같은 트릭으로 어디까지 따라오나"를 E1·E3와 나란히 비교한다.

### 쿼리 세트 v1 (7개)
| # | 쿼리 | 주로 쓰는 곳 |
|---|---|---|
| Q1 | trending_repos: 저장소별 일 집계 → 7일 이동합 → Top 100 (순위 = 고유 기여자, ADR-021) | 엔진 비교, E2 |
| Q2 | contributor_retention: 첫 활동 날 코호트 → 0\~6일 뒤 잔존 (마트는 월 코호트, ADR-021) | 엔진 비교, E2 |
| Q3 | 활동 추세(이벤트 카테고리별): 일별 카테고리 집계 → 전날 비교 (마트는 7일 전 비교, ADR-021) | 엔진 비교, E2 |
| Q4 | label_usage: PR 라벨별 "라벨이 붙은 PR 수" 일별 Top 20 (ADR-016) | 엔진 비교, **E5** (bronze vs silver) |
| Q5 | 특정 하루 조회 | **E1** (파티션 프루닝) |
| Q6 | 특정 저장소 하나 조회 | **E3** (정렬과 min/max 통계) |
| Q7 | `SELECT *` vs 필요한 칸만 | **E4** (컬럼 저장) |

Q3의 쿼리 ID는 `q3_language_trends` 그대로다. SQL 파일과 지난 결과가 이 이름으로 동결되어 있다 (마트 이름만 바꿈, ADR-034).

### 레이아웃 실험 (고정 엔진: DuckDB, E1·E4는 Athena에서도 측정)
| ID | 비교 | 증명하는 것 |
|---|---|---|
| E1 | 파티션 없음 vs `day` | 날짜 조건이 있으면 나머지 날짜 파일을 열지 않는다 |
| E2 | 시간 단위로 잘게 쓴 변형 테이블 vs 컴팩션 후 | 데이터 양이 같아도 파일 수가 많으면 느리다 (dbt가 하루 1회라 작은 파일이 자연히 생기지 않으므로 변형 테이블을 따로 만든다). 2차: 행 그룹 수만 늘린 `silver_day_rg24`로 파일 수와 행 그룹 수의 효과를 나눈다 (ADR-033) |
| E3 | 정렬 없음 vs `repo_id` 정렬 | 정렬하면 특정 저장소 조회 때 파일을 건너뛴다 |
| E4 | `SELECT *` vs 필요한 칸 | 컬럼 저장은 안 쓰는 칸을 읽지 않는다 |
| E5 | bronze JSON vs silver 칸 | JSON 파싱과 배열 펼치기는 비싸다 |

### 데이터 규모 (2026년 7월 고정, ADR-016)
| 규모 | 구간 (UTC) |
|---|---|
| XS | 2026-07-22 14시 |
| S | 2026-07-22 |
| M | 2026-07-20 \~ 07-26 |
| L | 2026-07-01 \~ 07-30 (07-16 22·23시 두 시간이 작음) |

2차까지 엔진 3개 모두 4단계 측정 (1차 범위는 §6). PG 적재가 비현실적으로 길면 중단하고 그 사실을 결과로 기록.

**silver가 너무 작을 위험:** S(07-22) 실측 silver 78.5MB, bronze 348MB → 추정 silver M 약 550MB / L 약 2.4GB, bronze M 약 2.4GB / L 약 10.4GB. 기준 ①(메모리보다 훨씬 작음)은 충족. **② 확인 결과 (2026-11-28): 너무 작지 않음.** M 실측 silver 545MB(27.8M행), bronze 2,431MB. 임시 Q1\~Q3에서 DuckDB 웜 1.6\~2.9초 vs PostgreSQL 웜 9.8\~61.3초로 차이가 측정 오차보다 훨씬 크다 (ADR-015 §5). 대안은 쓰지 않는다.
- 기준: silver L이 노트북 메모리보다 훨씬 작고, M에서 엔진 간 시간 차이가 측정 오차 수준이면 "너무 작음"
- 대안 (택1 또는 조합): ① 규모 실험을 bronze로 수행 ② 고정 기간을 몇 달로 확장 ③ 시간 대신 **스캔량과 비용 차이**를 결과의 중심으로 서술

**전송 비용:** 측정용 EC2가 S3와 같은 리전이라 로컬 사본 전송 요금은 0이다. 그 사실을 결과에 기록한다 (ADR-017).

**이벤트 구성:** 2026년 7월은 PushEvent가 93.7%, WatchEvent(별)는 하루 약 1,300건이다 (상류 수집 감소 영향으로 추정). Q1 순위 기준은 별 수 대신 7일 고유 기여자 합으로 바꿨다 (ADR-021).

### 측정 규칙
- 콜드 5회(2026-12-05 결과까지는 3회, ADR-030), 웜 5회(웜업 1회 제외), **중앙값** + 최소·최대
- 쿼리 순서는 라운드마다 섞고, 엔진은 동시에 실행하지 않는다
- **결과 캐시는 항상 끈다**
- 수집 지표: 클라이언트 측 실행 시간, 엔진 보고 실행 시간, 스캔 바이트, 스캔·건너뛴 파일 수(가능한 엔진만)
- 엔진 간 결과(행 수 + 정렬 후 해시)가 다르면 그 측정은 무효
- 결과마다 자동 기록: 엔진·버전, 하드웨어, 데이터 위치, Iceberg 스냅샷 ID, 레이아웃 ID, 규모, 콜드/웜, 반복 번호, git SHA
- 결과 파일(`bench/results/*.jsonl`)은 추가만 하고 수정하지 않는다. 표와 그래프는 이 파일에서만 만든다

---

## 6. 단계별 완료 기준 (Definition of Done)

> 기간은 적지 않는다. 각 단계는 완료 기준을 모두 충족해야 다음 단계로 넘어간다.

### 1차 / 2차 완성선 (ADR-015)
| | 1차 완성 (이것만으로 포트폴리오 성립) | 2차 확장 |
|---|---|---|
| 파이프라인 | 3단계 완료 | — |
| 레이아웃 실험 | E1·E2·E4·E5 × DuckDB, E1·E4 × Athena (S·M) (ADR-013, 028) | E3, E2 행 그룹 통제 (`silver_day_rg24`, ADR-033), L 규모 |
| 엔진 비교 | DuckDB·Athena × Q1\~Q7 × S·M + **PG(힙·인덱스) × Q1\~Q3 × M** | PG 전 쿼리 (L은 Q1·Q5·Q6만, ADR-033), L 규모 |
| 기준값 | **Snowflake 네이티브 × Q1\~Q4** (제거 전) | ~~Snowflake가 Iceberg를 직접 읽는 비교~~ 하지 않음 (2026-11-29 Snowflake 제거, ADR-027) |
| 문서 | README 1차판 (숫자, 원인 분석, 비용) | 2차 결과 추가 |

- 1차에 PG를 좁게 넣는 이유: 목표 직무(DBRE)와 가장 가까운 비교라서 2차로 미루면 1차 결과물이 약해진다.
- silver가 너무 작다고 판단되면(§5) 1차 규모 범위를 그 대안에 맞춰 조정한다.

### 0단계: 설계 고정 ✅
- [x] 결정 질문 해결 및 ADR 001\~015 작성 (015 = 외부 리뷰 반영)
- [x] 쿼리 세트 v1 목록 확정 (SQL 작성은 4단계)
- [x] CLAUDE.md 업데이트

### 1단계: 스파이크 (불확실한 것 먼저 확인) ✅
- [x] §7 체크리스트 전 항목에 "됨 / 안 됨 / 대안" 기록 (#9 Glue 연동은 선택 항목이라 건너뜀)
- [x] GH Archive 2026년 7월 실제 크기표 (시간·일 단위 gz 크기, S·M 행 수, 이벤트 타입 분포, Parquet 크기)
- [x] `bench/CACHES.md`: 엔진별 캐시와 콜드 상태 만드는 방법 (실제 확인한 내용만)
- [x] silver S·M·L 예상 크기로 "너무 작음" 여부 판단, 필요 시 대안 선택 (§5) → 너무 작지 않음, 대안 불필요
- [x] 결과에 따라 ADR 상태 갱신 (003 승인, 007·013·015 개정)
- [x] 10월 데이터 불완전 대응: 기간 7월로 변경, S/M/XS/L 날짜 확정, Q4 정의 변경 (ADR-016)
- [x] 측정 환경 결정: 개발 노트북 / 정식 측정 EC2 (ADR-017), 스파이크용 Terraform (ADR-018)
- [x] 새 저장소 `gh-archive-lakehouse` 시작: v1 파일 가져오기 → 설계 문서·ADR·CLAUDE.md → 스파이크 도구와 결과 (ADR-019)
- [x] `infra/terraform/spike/` 작성 → 사람이 apply → AWS 항목(#1\~3·6·7·12)과 EC2 항목(#10·#11) 확인 → destroy

### 2단계: 클라우드 기반 + CI ✅
- [x] Terraform state: S3 버킷 + 네이티브 잠금(`use_lockfile`), `infra/terraform/bootstrap/`으로 한 번 생성 (ADR-020)
- [x] Terraform: S3(raw 버킷 import, lake 버킷 신규), Glue DB, Athena workgroup(**쿼리당 스캔 상한**), IAM(최소 권한), AWS Budgets 알림(월 20달러)
- [x] 측정용 EC2 모듈 (m7i.xlarge, gp3 50GB, 자동 종료 user data). 평소엔 만들지 않고 측정 때만 apply (ADR-017). `infra/terraform/main/`의 `create_bench_ec2` 스위치
- [x] `infra/terraform/spike/`에서 재사용할 부분(EC2·네트워크·user data)을 옮기고 `spike/` 삭제 (ADR-018)
- [x] 기존 EventBridge 일정을 Terraform으로 가져오기 (꺼진 상태 유지, 켜는 건 3단계). 기존 Lambda는 비밀값이 state에 남아 가져오지 않고, 3단계에서 Snowflake 코드를 뺀 새 Lambda를 Terraform으로 만든다 (ADR-020). Scheduler 일정 `gh-archive-hourly`, `infra/terraform/main/ingest_schedule.tf`
- [x] GitHub Actions: ruff, sqlfluff, pytest, `terraform fmt`/`validate`/`plan`. AWS 접근은 OIDC (plan 읽기 전용, `-lock=false`, ADR-020 §5). v1 dbt 모델은 Snowflake 문법이라 3단계 재작성 전까지 sqlfluff에서 제외
- [x] `apply`/`destroy`는 사람이 수동 실행

### 3단계: 파이프라인 마이그레이션
- [x] **Snowflake 제거 전에** 네이티브 테이블로 Q1\~Q4 기준값 측정 완료 (`bench/results/`에 저장, engine=snowflake_native) (2026-11-28, PR #6)
  - Snowflake에는 7월이 없다(6월 15\~30일만). 7월 M을 v1 스테이지에서 별도 테이블에 1회 적재한 뒤 잰다 (1단계 스파이크 #4 결정)
- [x] Lambda에서 Snowflake 코드 제거, EventBridge로 매시간 S3 적재 (2026-11-28, 새 Lambda `gh-archive-raw-ingest`, ADR-002 개정)
- [x] Athena 외부 테이블 → bronze → silver_events / silver_pr_labels → gold 마트 4개 (2026-11-28, ADR-022·023. 7월 전체 백필, gold는 최근 90일)
- [x] dbt tests 통과 (unique·not_null·accepted_values, raw 대비 행 수 조정) (2026-11-28, 30개. repo_id null은 원본 문제라 warn)
- [x] 같은 시간대를 두 번 처리해도 중복 없음 (멱등성 테스트) (2026-11-28: 07-22 재실행 행 수 동일, 삭제 파일 0, ADR-022)
- [x] 오케스트레이션: 매일 dbt build → VACUUM → 인사이트가 노트북 없이 동작 (2026-11-29, MWAA Serverless `gh-archive-daily`, OPTIMIZE는 뺌, ADR-024·025)
- [x] Streamlit 기존 화면이 새 소스로 동일하게 동작 (기능 추가 없음. 라벨 화면 숫자는 Q4 정의 수정으로 바뀜) (2026-11-29, S3 내보내기 파일, 생성 버튼 제거, ADR-026)
- [x] Snowflake 관련 코드와 의존성 전부 제거 (새 저장소 기준) (2026-11-29, ADR-027. 기준값 측정 코드·결과는 보관용으로 남김)
- [x] 새 Lambda 배포 후 v1 저장소 README에 보관 날짜 표기 (ADR-019) — 2026-11-29 보관으로 표기 (gh-archive-dbt PR #1)
- [x] 2026년 7월 raw 데이터가 S3에 빠짐없이 있음 확인 (필요 시 backfill) (2026-11-28: 7월 전체 bronze 적재, M 행 수가 스파이크와 같음)

### 4단계: 벤치마크 하네스 ✅
- [x] 규모별 고정 테이블 XS·S·M (`gh_archive_bench_silver_day_<규모>`, ADR-029)
- [x] 쿼리 v1 SQL 7개 작성·동결 (`bench/queries/v1/`, 엔진별 방언 분리) (2026-11-29, `FROZEN.json`, ADR-014. M Q1\~Q4가 Snowflake 기준값과 같은 해시)
- [x] `make bench ENGINE=duckdb LAYOUT=silver_day SCALE=M` 형태로 실행
- [x] 콜드/웜, 반복, 순서 섞기를 설정 파일로 제어
- [x] 결과 메타데이터 자동 기록, 엔진 간 정합성 검사 자동화
- [x] 같은 설정으로 두 번 돌렸을 때 중앙값 편차가 임계값 안 (로컬 5%, Athena 15%, 짧은 쿼리 예외, ADR-028). **EC2에서 확인** — 2026-12-05 실행: 44칸 중 38칸 통과 (PG 12/12, DuckDB 14/16, Athena 12/16, `docs/phase4-repro-results.md`). 콜드 5회로 보완해 6단계 첫 측정에서 재확인 (ADR-030)
- [x] 노트북에서는 XS·S로 기능·정합성만 확인하고, 노트북 실행 결과는 `bench/results/`에 남기지 않는다

### 5단계: 레이아웃 실험 (1차: E1·E2·E4·E5 / 2차: E3) — 1·2차 ✅
- [x] 변형 테이블 생성 (파티션 없음, 시간 단위로 잘게 쓴 테이블, 2차: repo_id 정렬) — 1차 완료 (ADR-031), 정렬과 행 그룹 통제는 2차 완료 (2026-12-26, ADR-033)
- [x] 실험별 결과 표와 그래프 (`bench/report/output/phase5_layout.md`)
- [x] 실험별 원인 분석 1단락 + 근거 (실행 계획, 스캔 바이트, 파일 수)
- [x] 예상과 다른 결과는 별도 섹션에 숨기지 않고 정리

### 6단계: 엔진 비교 — 1·2차 ✅
- [x] 1차: DuckDB·Athena × Q1\~Q7 × S·M, PG(힙·인덱스) × Q1\~Q3 × M / 2차: 전 엔진 × 전 쿼리 × XS\~L — 1차 완료 (2026-12-06). 2차 완료 (2026-12-26): ADR-033에서 좁힌 범위대로 DuckDB·Athena는 S·M·L 전 쿼리, PG는 M 전 쿼리와 L의 Q1·Q5·Q6. XS는 정식 측정에서 재지 않음
- [x] 정합성 통과 (Snowflake 기준값 포함)
- [x] 첫 EC2 측정을 두 회차로 해서 재현성 재확인 (콜드 5회, ADR-030). 다시 실패한 칸은 "불안정" 표시
- [x] PG 기본값 × Q1\~Q3 × 힙·인덱스 × M + 쿼리별 EXPLAIN ("설정이 실행 계획을 바꾼 사례", ADR-030)
- [x] DuckDB "로컬 vs S3" 비교로 네트워크 비중 제시
- [x] 엔진별 시간·스캔량·쿼리당 비용 표 (조건 칸 포함: 하드웨어, 데이터 위치, 비용 환산 기준, 전송 비용). 계속 켜 둔 EC2와의 손익분기 표 추가
- [x] PG 적재 시간·디스크 사용량, 인덱스 생성 시간·크기 기록
- [x] PG 힙 vs 인덱스 vs Iceberg 비교: BRIN과 Iceberg min/max 통계의 원리 비교 서술
- [x] "어떤 상황에 어떤 엔진" 트레이드오프 정리

### 7단계: 마무리
- [x] README: 아키텍처 다이어그램, 핵심 숫자 표, 트레이드오프, 월 비용(운영 / 실험) — PR #47\~#52, 월 운영 비용 약 $10 (2026-12-12 Cost Explorer)
- [x] 깨끗한 EC2에서 README만 보고 벤치마크 재현 성공 (2026-12-06, 준비 + 1회차, 무효 0개, `docs/phase7-reproduction.md`)
- [x] 실험용 클라우드 리소스 정리, 잔여 과금 확인 — 측정용 EC2 삭제 확인 (2026-12-06), 2026-12-07 이후 매일 작업 과금만 남음 (2026-12-12 Cost Explorer)

---

## 7. 1단계 스파이크에서 확인할 것

> 진행 결과는 `docs/spike/phase1-results.md`에 기록한다.

| # | 확인 항목 | 안 될 때 대안 | 관련 ADR |
|---|---|---|---|
| 1 | MWAA Serverless: dbt-core + dbt-athena가 코드 250MB 안에 들어가는가 | GitHub Actions 예약 실행 | 003 |
| 2 | MWAA Serverless: 인터넷 없이 Athena·Glue·S3 호출이 되는가 | 〃 | 003 |
| 3 | MWAA Serverless: dbt_utils를 미리 포함해 `dbt deps` 없이 실행되는가 | 〃 | 003 |
| 4 | Snowflake 계정 상태(유료/트라이얼)와 2026년 7월 데이터가 Snowflake에 빠짐없이 있는가 | 있는 날짜만으로 S 규모 기준값 측정 | 015, 016 |
| 5 | PR 라벨 위치: `payload.labels`인가 `payload.pull_request.labels`인가 | 모델 경로 수정 | 006, 016 |
| 6 | Athena MERGE가 삭제 표시 파일(merge-on-read)을 만드는가, OPTIMIZE가 이를 정리하는가 | 컴팩션 주기 재검토 | 007 |
| 7 | Athena CTAS `ORDER BY`로 파일별 repo_id 범위가 좁아지는가 | DuckDB 정렬 → PyIceberg로 쓰기 | 013 |
| 8 | **로컬 사본 방식**: Iceberg 메타데이터는 S3 절대 경로를 담고 있어서 파일만 복사하면 경로가 맞지 않는다. 로컬 MinIO에 같은 버킷 이름으로 미러링하고 DuckDB의 S3 엔드포인트를 MinIO로 돌리는 방식, 또는 DuckDB의 경로 이동 허용 옵션 중 동작하는 것 확인 | 다른 방식 조사 | 011 |
| 9 | DuckDB가 Glue 카탈로그 또는 메타데이터 파일 경로로 silver를 읽는가 (Glue 연동은 문서상 experimental) | 메타데이터 파일 경로 직접 지정 | 011 |
| 10 | PostgreSQL 적재 방법 (DuckDB로 내보내 COPY 등)과 S 규모 적재 시간, 인덱스 생성 시간 (**시간은 EC2에서**) | 적재 도구 변경 | 008, 009, 015, 017 |
| 11 | 엔진별 콜드 상태 만드는 방법과 결과 캐시 끄는 방법 (**EC2 Linux에서**) | — | 010, 017 |
| 12 | 2026년 7월 raw 파일 누락 여부 (GH Archive·S3 모두 744/744 ✅) | backfill | 009, 016 |

---

## 8. 작은 미결정 (해당 단계에서 결정)

| 항목 | 결정 시점 |
|---|---|
| ~~Streamlit이 gold를 읽는 방법 (Athena 직접 조회 vs 다른 방식)~~ | ✅ 결정: 매일 작업이 S3에 내보낸 JSON만 읽는다 (ADR-026) |
| ~~Lambda 리전 (현재 us-east-1, 서울 이전 여부)~~ | ✅ 결정: us-east-1 유지 (ADR-020) |
| ~~silver_pr_labels 파티션 (월 단위 vs 없음)~~ | ✅ 결정: day(created_at). 날짜 범위 교체가 삭제 파일 없이 처리되게 (ADR-022) |
| ~~노트북 엔진 비용 환산 기준 인스턴스~~ | ✅ 결정: 측정용 EC2 m7i.xlarge 실제 요금 (ADR-017) |
| ~~Q1 순위 기준 (별 수 유지 vs 전체 이벤트·고유 기여자)~~ | ✅ 결정: 7일 고유 기여자 합 (ADR-021) |
| ~~재현성 검증 임계값 (중앙값 편차 몇 % 이내)~~ | ✅ 결정: 로컬 5% / Athena 15%, 짧은 쿼리는 차이 0.05초 / 0.5초 이하면 통과. 해시·행 수·스캔 바이트는 같아야 함 (ADR-028) |
| ~~PG L 규모 중단 임계값 (적재 시간·디스크)~~ | ✅ 결정: 스키마마다 적재 60분 또는 디스크 부족이면 PG L을 뺀다, 쿼리당 10분 (`bench/preregistration/2026-12-26.md`, ADR-033 결정 8). M 실측: COPY 53.7초, 힙 3.28GB → L 약 4분·14GB 추정 |
| ~~PG 설정 (기본값 vs 튜닝)~~ | ✅ 결정: 서버 크기 기준 설정 한 벌(`shared_buffers` 4GB, `work_mem` 256MB 등), 쿼리별 조정 없음. 기본값은 Q1만 기록용 1회 (ADR-028). 보완: 기본값이 Q1에서 더 빨라(직렬 정렬 vs 병렬 정렬) 6단계에서 기본값도 Q1\~Q3 × 힙·인덱스로 함께 잼 (ADR-030) |
| ~~silver "너무 작음" 시 대안 선택~~ | ✅ 결정: 너무 작지 않음, 대안 불필요 (ADR-015 §5) |
