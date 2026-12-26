# GH Archive Lakehouse Benchmark

한국어 · [English](README.md)

GitHub 이벤트 데이터([GH Archive](https://www.gharchive.org/))를 S3 위 Apache Iceberg 테이블로 저장하고,
**같은 데이터와 같은 쿼리**를 테이블 저장 방식만, 또는 쿼리 엔진만 바꿔 가며 측정한 뒤,
결과가 **왜** 다른지를 데이터가 저장된 구조로 설명하는 프로젝트입니다.

프로젝트는 두 부분으로 나뉩니다.

| | 무엇인가 | 자세히 |
|---|---|---|
| **시험한 것** | 테이블 레이아웃 실험 4개와 엔진 비교(DuckDB, Athena, PostgreSQL), 결과마다 원인 설명 | [무엇을 시험했나](#무엇을-시험했나) |
| **설계한 것** | 측정할 데이터를 매일 만드는 AWS 레이크하우스 파이프라인, 숫자를 믿을 수 있게 만든 벤치마크 하네스 | [무엇을 설계했나](#무엇을-설계했나) |

## 핵심 발견

모든 숫자는 원본 결과에서 자동 생성한 리포트에서 왔습니다 ([레이아웃 리포트](bench/report/output/phase5_layout.md), [엔진 리포트](bench/report/output/phase6_engines.md)).
"S" = 하루(392만 행, 117MB), "M" = 일주일(2,785만 행, 795MB).
둘 다 측정 서버의 메모리 16GB 안에 들어가는 크기라서, 아래 결과는 이 규모의 데이터에 대한 것이고 메모리보다 큰 데이터에 대한 것은 아닙니다.

**테이블 레이아웃 (S3 위 Iceberg)**

1. **파티션을 없애도 Athena는 느려지지 않았고, 대신 비용이 10배가 됐습니다.**
   일주일 테이블에서 하루를 조회하는 시간은 비슷했지만(2.16초 → 2.38초) 스캔은 26.6MB → 262.6MB였습니다.
   Athena는 스캔한 바이트로 과금하므로 비용이 약 10배가 됩니다. *왜:* 메타데이터에 파티션 값이 없으니 모든 파일을 열어야 했고,
   파일마다 `created_at` 범위가 일주일 전체라 최소·최대 통계로도 건너뛸 수 없었습니다. Athena는 늘어난 바이트를 여러 서버로 나눠 읽어서 실행 시간에는 드러나지 않았습니다.
2. **7칸 대신 2칸만 읽으면 Athena 스캔이 정확히 그 2칸의 크기가 됐습니다.**
   S에서 116.6MB → 13.9MB. `repo_id`(13.56MB) + `event_type`(0.38MB) = 압축 크기 13.94MB.
   *왜:* Parquet는 칸마다 따로 저장하므로 엔진은 쿼리가 쓰는 칸의 청크만 읽습니다.
   시간은 바이트만큼 줄지 않았는데(1/3에서 1/5), Athena는 쿼리마다 약 1초의 고정 비용이 있기 때문입니다.
3. **하루치를 행 그룹 하나에 몰아 쓴 것이 작은 파일 24개로 나눈 것보다 비쌌습니다** (S, DuckDB: Q2 하루 파일 1개 0.44초 → 1시간 파일 24개 0.26초).
   "작은 파일은 느리다"는 일반론이 틀렸다는 뜻은 아닙니다. 하루 파일이 진 이유는 따로 있습니다: Athena가 하루치 392만 행을 행 그룹 하나로 썼습니다.
   *왜:* 그 행 그룹 하나 안에서 일부 칸이 사전 인코딩에서 PLAIN으로 바뀌어 약 2배 커졌고,
   DuckDB가 병렬로 나눌 단위도 하나뿐이었습니다. M에서는 하루 테이블도 이미 파일이 7개라 차이가 대부분 사라집니다.

**PostgreSQL (행 저장, M, `EXPLAIN ANALYZE`로 실행 계획 비교)**

4. **B-tree 인덱스를 만들었더니 쿼리가 6배 느려졌습니다** (Q1 콜드: 힙 35.9초 → 인덱스 있음 211.5초).
   *왜:* Q1은 `repo_id` 순으로 정렬된 입력이 필요해서, 플래너가 `repo_id` B-tree 전체를 따라가며 2,785만 행을 인덱스 순서대로 힙에서 하나씩 가져왔습니다.
   힙은 시간 순으로 저장되어 있어서 콜드에서는 이것이 디스크 임의 읽기가 됐습니다. 테이블을 한 번 읽고 정렬하는 쪽이 훨씬 빨랐습니다.
   인덱스는 적은 행을 고르는 쿼리에 유리한데, Q1\~Q3는 일주일 전체를 읽습니다.
5. **`work_mem`을 올렸더니(4MB → 256MB) 웜 쿼리가 오히려 느려졌습니다** (힙 Q1 웜 16.1초 → 21.9초, Q2 8.3초 → 11.3초. 기본값은 참고용으로 1회 측정).
   *왜:* 메모리가 넉넉해지자 플래너가 병렬 작업자를 쓰지 않았습니다(메모리가 넉넉하면 비용 모델에서 작업을 나누는 이득이 작게 계산됨).
   데이터가 이미 메모리에 있으면 CPU가 병목이라, 직렬 계획이 코어 3개를 쓰는 기본값 계획에 졌습니다.
   또 PostgreSQL은 같은 M 데이터를 3.28GB 힙으로 저장합니다(Parquet 795MB의 약 4배). 여기서 DuckDB보다 10\~60배 느렸던 이유의 대부분이 이 크기 차이입니다.

**엔진**

6. **이 규모에서는 DuckDB가 엔진 비교 32칸 모두에서 가장 빨랐지만, 큰 스캔에서는 Athena가 가까이 따라옵니다.**
   작은 쿼리에서는 Athena의 쿼리당 약 1\~1.5초 고정 비용이 대부분입니다 (Q4: 0.010초 vs 1.28초). 795MB 전체를 읽는 쿼리에서는 1.7배(5.56초 vs 9.56초)로 좁혀지는데,
   Athena는 여러 서버로 읽고 DuckDB는 EC2 한 대의 디스크(125MB/s)와 4 vCPU가 상한이기 때문입니다. 서버 한 대의 메모리와 디스크보다 큰 데이터에서는 순서가 바뀔 수 있고, 그건 재지 않았습니다.

그 밖의 결과:
- **비용 손익분기:** EC2를 계속 켜 두고(월 $151) DuckDB로 돌리면, M에서 쿼리에 따라 한 시간 57번(전체 스캔)\~4,343번(아주 작은 쿼리)을 넘어야 Athena보다 쌉니다. 그보다 적으면 Athena가 쌉니다 ([자세히](docs/phase6-engine-results.md#손익분기-계속-켜-둔-ec2-vs-athena)).
- 미리 펼친 테이블 대신 원본 JSON(`payload` 문자열)을 파싱하면 Q4가 **45배(S)\~280배(M) 느렸습니다**.
- 로컬 사본 대신 S3에서 Iceberg를 바로 읽으면 큰 스캔에서 24\~40%, 아주 작은 쿼리에서 최대 97%가 네트워크 몫이었습니다(요청 왕복).
  다만 큰 콜드 스캔 하나는 EC2 디스크보다 S3에서 더 빨랐습니다.

![M 규모 엔진 비교, 웜 중앙값, 로그 축](bench/report/output/phase6_M.png)

## 무엇을 시험했나

### 실험

실험마다 **한 가지만** 바꿉니다. 레이아웃 실험은 엔진을 고정하고, 엔진 비교는 테이블을 고정합니다.

| ID | 바꾸는 것 | 기준 → 변형 | 쿼리 | 엔진 | 원리 |
|---|---|---|---|---|---|
| E1 | 파티션 | `day(created_at)` 파티션 → 파티션 없음 | Q5 (하루) | DuckDB, Athena | 파티션 건너뛰기 |
| E2 | 파일 크기 | 하루 파일 1개 → 1시간 파일 24개 | Q1\~Q3 | DuckDB | 작은 파일, 행 그룹 |
| E4 | 읽는 칸 | 7칸 모두 → 2칸 | Q7a vs Q7b | DuckDB, Athena | 컬럼 저장 |
| E5 | 저장 형식 | 타입 칸(silver) → 원본 JSON 문자열(bronze) | Q4 | DuckDB | 반정형 데이터의 비용 |
| 엔진 | 쿼리 엔진 | DuckDB(로컬 사본), Athena(S3), PostgreSQL(힙, 힙 + 인덱스) | Q1\~Q7 | 전부 | 엔진마다 시간이 어디에 쓰이나 |

이 페이지의 숫자는 1차 측정 결과입니다. 2차 측정(2026-12-26)에서 E3(정렬), E2의 행 그룹 통제, L 규모(한 달)를 더했고, 여기 적힌 결론 중 일부가 바뀌었습니다: [2차 결과](docs/phase5-6-second-round-results.md).

### 쿼리와 데이터

- 동결된 쿼리 7개 ([`bench/queries/v1/`](bench/queries/v1/)): 인기 저장소(Q1), 기여자 잔존(Q2), 활동 추세(이벤트 카테고리별, Q3),
  PR 라벨 사용(Q4), 하루 조회(Q5), 저장소 하나 조회(Q6), 모든 칸 vs 두 칸(Q7a/Q7b).
- Q3의 쿼리 ID는 `q3_language_trends` 그대로입니다. SQL 파일과 지난 결과가 이 이름으로 동결되어 있기 때문입니다 ([ADR-034](docs/adr/034-rename-activity-trends-mart.md)).
- 고정 기간: 2026년 7월, UTC. S = 07-22, M = 07-20\~26.
- us-east-1의 EC2 m7i.xlarge 한 대(4 vCPU, 16GB, gp3 125MB/s)에서 측정. 측정할 때만 만들고 끝나면 지웠습니다.

### 측정을 믿을 수 있게 하는 규칙

| 규칙 | 어떻게 지키나 |
|---|---|
| 모든 엔진이 같은 데이터를 읽는다 | 벤치마크 테이블은 규모마다 한 번 복사하고 바꾸지 않는다 ([ADR-029](docs/adr/029-benchmark-scale-tables.md)) |
| 쿼리가 바뀌지 않는다 | SQL 파일 해시를 `FROZEN.json`에 두고, 바뀌면 테스트가 실패한다 |
| 엔진들이 같은 답을 낸다 | 행 수 + 정렬한 결과의 해시를 엔진끼리 비교한다. 모든 칸이 일치했고, M Q1\~Q4는 이전 Snowflake 기준값과도 같다 |
| 결과를 캐시하거나 손으로 옮기지 않는다 | 결과 캐시는 끄고, 결과는 추가만 하는 JSONL에 남기고, 모든 표와 그래프는 그 파일에서 만든다 |
| 순서 영향을 줄인다 | 라운드마다 쿼리 순서를 섞고, 엔진을 동시에 돌리지 않고, 콜드 5회 + 웜 5회의 중앙값을 쓴다 |
| 결과가 재현된다 | 같은 설정의 두 회차를 비교한다 (로컬 엔진 5%, Athena 15% 기준) |

**재현성을 다 통과하지 못해서, 결론은 안정된 칸에서만 냈습니다.**
정식 두 회차 사이에 100칸 중 48칸이 기준보다 크게 달랐습니다. 이 칸들은 리포트에 *불안정*으로 표시하고, 몇 배인지는 결론으로 쓰지 않습니다.
불안정 칸에서는 세 회차 모두 1.3배 넘게 같은 쪽일 때만 "A가 B보다 빠르다"는 방향을 씁니다 ([ADR-032](docs/adr/032-direction-only-conclusions.md)). 이 규칙은 결과를 본 뒤에 만들었기 때문에 방향에만 씁니다.
실패에 대해 알아낸 것: DuckDB와 PostgreSQL은 1회차가 일관되게 6\~11% 느렸고, CPU steal은 0이었으며, 진단용 3회차는 2회차와 맞았습니다.
VM 안에서는 원인을 찾지 못했습니다.
자세히: [레이아웃 결과](docs/phase5-layout-results.md#재현성).

### 전체 결과

- 레이아웃 실험: [분석](docs/phase5-layout-results.md) · [생성 리포트](bench/report/output/phase5_layout.md)
- 엔진 비교: [분석](docs/phase6-engine-results.md) · [생성 리포트](bench/report/output/phase6_engines.md)
- 하네스 재현성 확인 (4단계): [docs/phase4-repro-results.md](docs/phase4-repro-results.md)

## 무엇을 설계했나

### 아키텍처

```mermaid
flowchart LR
    GHA[GH Archive<br/>시간별 JSON] -->|EventBridge, 매시| L[Lambda]
    L --> RAW[(S3 raw)]
    RAW --> B[bronze_events<br/>Iceberg, JSON payload]
    B -->|dbt-athena| S[silver_events<br/>silver_pr_labels]
    S -->|dbt-athena| G[gold 마트]
    G --> EX[(S3 exports)]
    G --> AI[Claude 인사이트]
    AI --> EX
    EX --> ST[Streamlit]
    S -.->|CTAS 복사, 동결| BT[(규모별<br/>벤치마크 테이블)]
    BT --> DK[DuckDB]
    BT --> AT[Athena]
    BT --> PG[PostgreSQL]
```

파이프라인은 노트북 없이 매일 돕니다: MWAA Serverless가 03:30 UTC에 `dbt build`를 실행하고, 그 뒤 테이블 정리·gold 내보내기·AI 인사이트를 나란히 실행합니다.
문제가 생기면 런북대로 대응합니다: [매일 작업 실패](docs/runbooks/daily-job-failure.md), [Iceberg 스냅샷으로 데이터 되돌리기](docs/runbooks/iceberg-restore.md).
카탈로그는 AWS Glue, 쓰기 엔진은 Athena. AWS 리소스는 모두 Terraform으로 관리합니다. 자세히: [docs/pipeline.ko.md](docs/pipeline.ko.md).

### 주요 설계 결정

결정마다 버린 대안과 함께 ADR로 남겼습니다 ([docs/adr/](docs/adr/README.md), 33개).

| 결정 | 이유 | ADR |
|---|---|---|
| 쓰기 엔진 Athena, 카탈로그 Glue | 당시 dbt + Iceberg 지원이 가장 성숙했고, 컴팩션·스냅샷 정리를 SQL로 하며, Glue는 모든 엔진이 읽는다. 한 번에 새로 배우는 도구 수를 줄였다 | [001](docs/adr/001-write-engine-athena.md) |
| bronze(원본 JSON) + silver(타입 칸만) | 원본을 남겨 다시 만들 수 있게 하고, silver는 작게 벤치마크용으로. E5가 가능해진다 | [004](docs/adr/004-schema-bronze-silver.md), [006](docs/adr/006-silver-schema-and-partition.md) |
| `day(created_at)` 파티션, 정렬 없음, 스냅샷 7일 | 매일 증분과 맞춘다. 정렬은 E3로 남긴다 | [006](docs/adr/006-silver-schema-and-partition.md), [007](docs/adr/007-sort-compaction-snapshots.md) |
| 증분 = 날짜 범위를 지우고 다시 append | 같은 날을 다시 돌려도 결과가 같다 | [022](docs/adr/022-dbt-athena-incremental.md) |
| 사설 VPC + NAT 인스턴스 위의 MWAA Serverless | 노트북 없이 돈다. NAT 게이트웨이(월 약 $33 + 데이터) 대신 NAT 인스턴스(월 약 $7) | [003](docs/adr/003-transform-orchestration-mwaa-serverless.md), [024](docs/adr/024-daily-workflow.md) |
| 정식 측정은 잠깐 켜는 EC2에서만 | 노트북 숫자는 비교할 수 없다. 인스턴스는 측정하는 동안만 있다 | [017](docs/adr/017-benchmark-environment-ec2.md) |
| 규모별로 동결한 벤치마크 테이블 | 매일 파이프라인의 변경이 결과에 영향을 주지 않는다 | [029](docs/adr/029-benchmark-scale-tables.md) |
| 서버 크기에 맞춘 PostgreSQL 설정 한 벌 | 쿼리별 튜닝 없음. 기본값은 따로 잰다 | [028](docs/adr/028-phase4-pg-settings-and-reproducibility.md), [030](docs/adr/030-reproducibility-and-pg-settings-revisited.md) |
| Snowflake는 기준값으로 한 번 재고 제거 | "옮기기 전과 후"의 기준, 계속 드는 비용 없음 | [008](docs/adr/008-engine-scope.md), [027](docs/adr/027-remove-snowflake.md) |

전체 설계는 [docs/phase0-design.md](docs/phase0-design.md)에 있습니다.

## 어떻게 만들었나

설계 결정은 제가 내렸고(결정마다 버린 대안과 함께 ADR로 남김), 지금까지 약 50개의 PR을 모두 직접 리뷰했습니다.
코드는 [CLAUDE.md](CLAUDE.md)의 규칙에 따라 코딩 에이전트(Claude Code)로 작성했습니다: 단순하고 읽기 쉬운 코드, PR 하나에 목적 하나,
리뷰어인 제가 모든 줄을 설명할 수 있을 것. 비용이 드는 명령(`terraform apply`, Athena 벤치마크 실행, 배포)은 에이전트가 아니라 제가 실행했습니다.

## 재현 방법

필요한 것: Python 3.12, AWS 계정, Terraform.

```bash
pip install -r requirements-dev.txt
make lint test                                        # CI와 같은 검사

# 노트북에서 개발 (S 규모)
make fetch LAYOUT=silver_day SCALE=s                  # 동결 테이블 받기
make bench ENGINE=duckdb LAYOUT=silver_day SCALE=s    # 결과는 data/bench_dev_results/
make bench ENGINE=athena LAYOUT=silver_day SCALE=s ARGS=--allow-cloud   # 비용 발생

# 커밋된 결과에서 모든 표와 그래프를 다시 만들기
make report ARGS="--until 20261206T061858Z --rounds bench/results/ec2_session_20261206/r1.txt bench/results/ec2_session_20261206/r2.txt bench/results/ec2_session_20261206/r3.txt"
```

EC2 정식 측정 절차(준비, 두 회차, 근거 수집)는 [1차 측정 당시의 bench/ec2/README.md](https://github.com/jiminRolandSong/gh-archive-lakehouse/blob/ffd386d/bench/ec2/README.md)에 있습니다. 약 5시간, 약 $2가 들었습니다. 깨끗한 EC2에서 다시 돌린 재현(준비 + 1회차)도 같은 답과 결론이 나왔습니다: [docs/phase7-reproduction.md](docs/phase7-reproduction.md).

**월 운영 비용은 약 $10입니다** (Cost Explorer, 2026-12-07\~10 하루 평균 $0.32). NAT 인스턴스(t4g.nano)와 그 공인 IPv4 주소가 약 70%(하루 $0.10 + $0.12)이고, 그다음이 S3 $0.06, NAT 디스크 8GB $0.02, Athena $0.01, MWAA Serverless $0.006입니다. Lambda와 CloudWatch는 청구서에 나오지 않았습니다. 벤치마크 측정은 그 위에 한 번씩 드는 비용입니다: 정식 세션 약 $2, 재현 약 $0.3.

## 저장소 구조

```
ingestion/        GH Archive 시간별 파일을 S3에 올리는 Lambda
models/           dbt 모델: bronze, silver, gold
orchestration/    MWAA Serverless 매일 작업
bench/            쿼리, 엔진 실행기, 레이아웃 테이블, 결과, 리포트
infra/terraform/  모든 AWS 리소스
docs/             설계, ADR, 결과
```

이전 버전(Snowflake + 노트북의 Airflow)은 [gh-archive-dbt](https://github.com/jiminRolandSong/gh-archive-dbt)에 그대로 있습니다.
