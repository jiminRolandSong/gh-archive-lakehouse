# GH Archive Lakehouse Benchmark

한국어 · [English](README.md)

**[▶ 라이브 대시보드 (Streamlit)](https://gh-archive-lakehouse.streamlit.app/)**: 벤치마크 결과와, 아래 파이프라인이 매일 만드는 인기 저장소, 활동 추이, PR 라벨, AI 요약을 볼 수 있습니다.

**[▶ 파이프라인 상태 (Grafana)](https://orangehallway460.grafana.net/public-dashboards/90d7bd45134f47558155680965465582)** · **[GitHub 활동 (Grafana)](https://orangehallway460.grafana.net/public-dashboards/06962970609341a39a62776dbca93313)**: 로그인 없이 볼 수 있습니다.

GitHub 이벤트 데이터([GH Archive](https://www.gharchive.org/))를 S3 위 Apache Iceberg 테이블로 저장하고,
**같은 데이터와 같은 쿼리**를 테이블 저장 방식만, 또는 쿼리 엔진만 바꿔 가며 측정한 뒤,
결과가 **왜** 다른지를 데이터가 저장된 구조로 설명하는 프로젝트입니다.

프로젝트는 두 부분으로 나뉩니다.

| | 무엇인가 | 자세히 |
|---|---|---|
| **시험한 것** | 테이블 레이아웃 실험 5개와 엔진 비교(DuckDB, Athena, PostgreSQL), 결과마다 원인 설명 | [무엇을 시험했나](#무엇을-시험했나) |
| **설계한 것** | 측정할 데이터를 매일 만드는 AWS 레이크하우스 파이프라인, 숫자를 믿을 수 있게 만든 벤치마크 하네스 | [무엇을 설계했나](#무엇을-설계했나) |

## 핵심 발견

**숫자 읽는 법**

| 이름 | 데이터 | 행 수 | Parquet 크기 |
|---|---|---|---|
| S | 하루 | 392만 | 117MB |
| M | 일주일 | 2,785만 | 795MB |
| L | 한 달 | 1억 1,882만 | 3.51GB |

- **콜드** = 캐시를 비우고 잰 값, **웜** = 데이터가 이미 메모리에 있을 때 잰 값.
- 따로 적지 않으면 2차 측정(2026-12-26) 값입니다. 원본 결과에서 자동 생성한 [레이아웃 리포트](bench/report/output/second_round/phase5_layout.md)와 [엔진 리포트](bench/report/output/second_round/phase6_engines.md)에서 왔습니다.
- 예상과 판정 규칙은 [측정하기 전에 적어 두었습니다](bench/preregistration/2026-12-26.md). 예상 15개 중 5개가 빗나갔고, [결과 문서](docs/phase5-6-second-round-results.md)에 정리했습니다.
- **한계:** L도 측정 서버의 메모리 16GB 안에 들어가므로, 메모리보다 큰 데이터에 대한 결과는 아닙니다.

**테이블 레이아웃 (S3 위 Iceberg)**

1. **`repo_id`로 정렬했더니 저장소 하나를 찾는 쿼리가 약 29배 빨라졌습니다** (M, DuckDB 콜드 1.56초 → 0.05초, 웜 0.28초 → 0.02초).
   - *왜:* Parquet은 행 그룹마다 칸의 최소·최대값을 적어 둡니다. 정렬하지 않으면 행 그룹 167개 모두의 범위에 찾는 저장소가 들어가서 건너뛸 수 없고, 정렬하면 7개만 해당합니다.
   - 같은 값이 이어져 압축도 잘 되어서 테이블이 766MB에서 415MB로 줄었습니다.
2. **파티션을 없애도 Athena는 느려지지 않았고, 대신 비용이 10배가 됐습니다.**
   - 일주일 테이블에서 하루를 조회하는 시간은 차이가 없었지만(1.91초 vs 2.14초) 스캔은 26.6MB → 262.6MB였고, Athena는 스캔한 바이트로 과금합니다.
   - *왜:* 모든 파일을 열어야 했고, 파일마다 `created_at` 범위가 일주일 전체라 건너뛸 것이 없었습니다. 시간이 그대로인 것은 Athena가 늘어난 바이트를 여러 서버로 나눠 읽었기 때문으로 봅니다. 디스크 하나로 읽는 DuckDB는 콜드에서 2.6배 느려졌습니다.
3. **7칸 대신 2칸만 읽으면 Athena 스캔이 정확히 그 2칸의 크기가 됐습니다.**
   - S에서 116.6MB → 13.9MB: `repo_id`(13.56MB) + `event_type`(0.38MB) = 압축 크기 13.94MB. *왜:* Parquet은 칸마다 따로 저장합니다.
4. **"작은 파일이 더 빨랐다"는 결과는 파일이 아니라 행 그룹 때문이었습니다.**
   - 1차에서는 1시간 파일 24개가 하루 파일 1개보다 빨랐습니다. 파일은 1개로 두고 행 그룹만 24개로 나눠도 S가 1.5\~2.2배 빨라졌습니다.
   - *왜:* DuckDB는 행 그룹 단위로 스레드에 일을 나누는데, 하루 파일에는 행 그룹이 하나뿐이라 한 스레드가 다 읽었습니다. M은 이미 나눌 파일이 7개라 효과가 거의 사라집니다.

**PostgreSQL (행 저장, `EXPLAIN ANALYZE`로 실행 계획 비교)**

5. **같은 인덱스가 플래너가 고른 계획에 따라 득이 되기도, 해가 되기도 했습니다.**
   - L에서는 0.48MB짜리 BRIN 인덱스가 하루 조회를 5배 빠르게 했습니다(콜드 110초 → 21초). M에서는 같은 인덱스가 웜을 1.8배 느리게 했습니다(3.4초 → 6.1초). 플래너가 할 일이 적다고 보고 병렬 계획을 버려서, 프로세스 하나가 392만 행을 디스크에서 정렬했습니다.
   - B-tree는 M에서 집계 쿼리 Q1을 6배 느리게 했습니다(콜드 37.5초 → 228.7초). 플래너가 정렬을 피하려고 인덱스 전체를 따라가며 테이블을 임의 순서로 읽었기 때문입니다. L에서는 인덱스를 쓰지 않았고, 둘 다 196초였습니다.
6. **같은 웜 쿼리가 바로 앞에 어떤 쿼리가 돌았는지에 따라 3초 또는 40초 걸렸습니다** (저장소 하나 조회, L, 인덱스 없음).
   - Q1 다음에 돌 때마다 느렸고, 그 밖에는 한 번도 느리지 않았습니다. Q1은 임시 파일을 약 6.3GB 쓰고 14.2GB 테이블은 메모리에 겨우 들어가므로, 임시 파일이 테이블을 캐시에서 밀어낸 것으로 봅니다. 캐시를 직접 재지는 않았습니다.
7. **`work_mem`을 올렸더니(4MB → 256MB) 웜 쿼리가 오히려 느려졌습니다** (1차, M: Q1 16.1초 → 21.9초. 기본값은 참고용으로 1회 측정).
   - *왜:* 메모리가 넉넉해지자 플래너가 병렬 작업자를 쓰지 않았고, 데이터가 이미 메모리에 있으면 CPU가 병목이기 때문입니다.

**엔진**

8. **일주일치까지는 서버 한 대의 DuckDB가 32칸 중 31칸에서 가장 빨랐고, 한 달치에서는 무거운 쿼리에서 Athena가 더 빨랐습니다.**
   - L 콜드에서 Athena가 Q1·Q3·Q6·Q7a에서 1.8\~3.3배 빨랐습니다(전체 스캔 9.1초 vs 26.6초). 작은 조회는 여전히 DuckDB가 빠릅니다(Q5: 0.69초 vs 1.9초). Athena는 쿼리마다 1\~2초의 고정 비용이 있기 때문입니다.
   - *왜:* 전체 스캔은 EC2 디스크 속도(125MB/s)가 한계이고, Q1은 4 vCPU가 한계입니다(콜드와 웜 시간이 같음). Athena는 데이터가 늘어도 시간이 훨씬 덜 늘었습니다.
   - 일주일치까지의 유일한 예외는 PostgreSQL B-tree로, 저장소 하나를 0.12초에 찾았습니다(정렬하지 않은 파일을 읽는 DuckDB는 0.35초).

그 밖의 결과:
- **비용 손익분기:** EC2를 계속 켜 두고(월 $151) DuckDB로 돌리면 한 시간에 일정 횟수를 넘어야 Athena보다 쌉니다. 전체 스캔은 M에서 57번, L에서 13번이고, 아주 작은 쿼리는 4,343번입니다 ([자세히](docs/phase6-engine-results.md#손익분기-계속-켜-둔-ec2-vs-athena)).
- 미리 펼친 테이블 대신 원본 JSON을 파싱하면 Q4 콜드가 **52배(S)\~338배(M) 느렸습니다**.
- 로컬 사본 대신 S3에서 Iceberg를 바로 읽으면 큰 스캔에서 24\~40%, 아주 작은 쿼리에서 최대 97%가 네트워크 몫이었습니다 (1차, 1회 측정).

![L 규모 엔진 비교, 콜드 중앙값, 로그 축](bench/report/output/second_round/phase6_L_cold.png)

## 무엇을 시험했나

**한 번에 하나만** 바꾸고 나머지는 똑같이 뒀습니다. 데이터(2026년 7월), 쿼리 7개, 서버가 모두 같습니다.
결과는 [라이브 대시보드](https://gh-archive-lakehouse.streamlit.app/)의 Benchmark 탭에서도 직접 볼 수 있습니다.

### 실험

**테이블 레이아웃: 엔진은 같고 저장 방식만 다름.** 회색이 기준, 파란색이 바꾼 쪽입니다. 막대 길이는 실험마다 눈금이 다릅니다.

<img src="bench/report/output/second_round/readme_experiments.ko.png" width="600" alt="레이아웃 실험 5개의 기준과 변형 비교. 파티션을 없애면 Athena 스캔이 26.6MB에서 262.6MB로 는다. 행 그룹 24개로 나누면 Q3이 1.28초에서 0.57초로 준다. 정렬하면 저장소 하나 찾기가 1.56초에서 0.05초로 준다. 2칸만 읽으면 스캔이 116.6MB에서 13.9MB로 준다. 원본 JSON을 읽으면 Q4가 0.05초에서 17.6초로 는다.">

**쿼리 엔진: 테이블은 같고 엔진만 다름.** 한 달치에서는 전체를 읽을 때 Athena가 더 빠릅니다. 작은 조회는 어느 규모에서든 DuckDB가 빠릅니다.

<img src="bench/report/output/second_round/readme_engines.ko.png" width="600" alt="하루, 일주일, 한 달치에서 DuckDB와 Athena 비교. 한 달 전체 읽기는 DuckDB 26.6초, Athena 9.1초. 한 달 중 하루만 읽기는 DuckDB 0.69초, Athena 1.93초.">

두 그림 모두 2차 측정에서 캐시를 비우고 돌린 결과(콜드)입니다. PostgreSQL(인덱스 있음·없음)은 [엔진 리포트](bench/report/output/second_round/phase6_engines.md)에 있습니다.

<details>
<summary>실험 전체 목록</summary>

| ID | 바꾸는 것 | 기준 → 변형 | 쿼리 | 엔진 |
|---|---|---|---|---|
| E1 | 파티션 | `day(created_at)` 파티션 → 파티션 없음 | Q5 | DuckDB, Athena |
| E2 | 파일 크기 | 하루 파일 1개 → 1시간 파일 24개. 통제용: 파일 1개에 행 그룹 24개 (위 그림) | Q1\~Q3 | DuckDB |
| E3 | 행 순서 | 정렬 없음 → 하루 안에서 `repo_id` 정렬 | Q6 | DuckDB |
| E4 | 읽는 칸 | 7칸 모두 → 2칸 | Q7a vs Q7b | DuckDB, Athena |
| E5 | 저장 형식 | 타입 칸(silver) → 원본 JSON 문자열(bronze) | Q4 | DuckDB |
| 엔진 | 쿼리 엔진 | DuckDB(로컬 사본), Athena(S3), PostgreSQL(힙, 힙 + 인덱스) | Q1\~Q7 | 전부 |

1차(2026-12-06)는 S와 M이고, 2차(2026-12-26)는 1차를 다시 재면서 L, E3, E2 통제를 더했습니다.
L에서 PostgreSQL은 Q1·Q5·Q6만, 레이아웃 실험은 E4만 쟀습니다.

</details>

### 쿼리와 데이터

- **데이터:** 2026년 7월(UTC)의 하루(S, 07-22), 일주일(M, 07-20\~26), 한 달(L, 07-01\~30).
- **서버:** EC2 m7i.xlarge 한 대(4 vCPU, 16GB, gp3 125MB/s). 측정할 때만 만들고 끝나면 지웠습니다.
- **데이터 한계:** GH Archive에는 GitHub 이벤트가 전부 들어 있지 않습니다. Google은 2025년 이후 절반 정도, 또는 그보다 적게 담긴 것으로 [추정합니다](https://opensource.googleblog.com/2026/09/how-much-should-you-trust-your-oss-data.html) (이 프로젝트에서 잰 값이 아님). 대시보드의 건수는 수집된 이벤트 기준입니다. push·create·delete 이벤트는 하루 중 일부 시간에만 들어 있어서(2026-12-31에는 24시간 중 5시간, raw 파일에서 셈), `code`와 `repo_activity` 추이는 대부분 이 빈틈을 따라 움직입니다. 벤치마크는 모두 같은 고정 데이터를 읽으므로 영향이 없습니다.

<details>
<summary>쿼리 7개</summary>

| 쿼리 | 묻는 것 |
|---|---|
| Q1 | 인기 저장소 |
| Q2 | 기여자 잔존 |
| Q3 | 활동 추세 (이벤트 카테고리별) |
| Q4 | PR 라벨 사용 |
| Q5 | 하루 조회 |
| Q6 | 저장소 하나 조회 |
| Q7a / Q7b | 7칸 모두 / 2칸만 |

SQL은 [`bench/queries/v1/`](bench/queries/v1/)에 동결되어 있습니다. Q3 파일 이름이 `q3_language_trends`인 것은 지난 결과가 이 이름을 쓰기 때문입니다 ([ADR-034](docs/adr/034-rename-activity-trends-mart.md)).

</details>

### 측정을 믿을 수 있게 하는 규칙

- **같은 데이터, 같은 SQL:** 테이블은 한 번 복사하고 바꾸지 않습니다 ([ADR-029](docs/adr/029-benchmark-scale-tables.md)). 쿼리 파일이 바뀌면 테스트가 실패합니다.
- **같은 답:** 모든 엔진의 결과를 해시로 비교합니다. 다른 칸은 없었습니다.
- **꼼수 없음:** 결과 캐시를 끄고, 쿼리 순서를 섞고, 5번 잰 중앙값을 씁니다.
- **손으로 옮긴 그래프 없음:** 리포트의 표와 그래프는 모두 원본 결과 파일에서 만듭니다.
- **반복 측정:** 같은 설정의 두 회차가 기준(로컬 엔진 5%, Athena 15%)보다 크게 다르면 *불안정*으로 표시합니다.

**1차는 마지막 검사에서 100칸 중 48칸이 불안정했습니다.** 그래서 2차는 규칙과 예상을 측정 전에 적어 두었고([ADR-033](docs/adr/033-second-round-preregistration.md)), 184칸 중 18칸이 불안정했습니다.
1차의 첫 회차가 왜 느렸는지는 아직 몰라서, 새 규칙 덕분에 나아졌다고는 말할 수 없습니다. 불안정한 칸은 두 회차가 모두 1.3배 이상 같은 쪽일 때만 어느 쪽이 빠른지를 씁니다 ([ADR-032](docs/adr/032-direction-only-conclusions.md)). [자세히](docs/phase5-6-second-round-results.md#정합성과-재현성)

### 전체 결과

**2차 (최신):** [분석](docs/phase5-6-second-round-results.md) · [레이아웃 리포트](bench/report/output/second_round/phase5_layout.md) · [엔진 리포트](bench/report/output/second_round/phase6_engines.md)

<details>
<summary>1차와 그 전 확인</summary>

- 레이아웃 실험: [분석](docs/phase5-layout-results.md) · [생성 리포트](bench/report/output/phase5_layout.md)
- 엔진 비교: [분석](docs/phase6-engine-results.md) · [생성 리포트](bench/report/output/phase6_engines.md)
- 하네스 재현성 확인 (4단계): [docs/phase4-repro-results.md](docs/phase4-repro-results.md)

</details>

## 무엇을 설계했나

### 아키텍처

<img src="docs/architecture/architecture.ko.png" width="600" alt="아키텍처: EventBridge와 Lambda가 매시 GH Archive를 S3 raw에 올린다. 매일 MWAA Serverless 작업이 dbt와 Athena로 bronze, silver, gold Iceberg 테이블을 만들고, Streamlit 대시보드가 읽을 JSON과 Claude 인사이트를 쓴다. silver의 동결 사본을 DuckDB, Athena, PostgreSQL 벤치마크가 읽는다.">

- **노트북 없이 매일 실행:** 03:30 UTC에 MWAA Serverless가 `dbt build`를 실행하고, 그 뒤 테이블 정리·gold 내보내기·AI 인사이트를 나란히 실행합니다.
- **모니터링:** Grafana Cloud에서 CloudWatch 기반 [파이프라인 상태](https://orangehallway460.grafana.net/public-dashboards/90d7bd45134f47558155680965465582)와 gold 테이블 기반 [GitHub 활동](https://orangehallway460.grafana.net/public-dashboards/06962970609341a39a62776dbca93313)을 봅니다. 저장된 키 없이 읽기 전용 AWS 역할로 읽습니다 ([ADR-036](docs/adr/036-grafana-dashboards.md)). 알림은 CloudWatch와 SNS가 그대로 맡습니다.
- **문제가 생기면:** [매일 작업 실패](docs/runbooks/daily-job-failure.md), [수집 실패로 빠진 시간 채우기](docs/runbooks/ingest-failure.md), [Iceberg 스냅샷으로 데이터 되돌리기](docs/runbooks/iceberg-restore.md) 런북대로 대응합니다.
- **구성:** 카탈로그는 AWS Glue, 쓰기 엔진은 Athena, AWS 리소스는 모두 Terraform으로 관리합니다. 자세히: [docs/pipeline.ko.md](docs/pipeline.ko.md).

파이프라인이 만든 결과를 [라이브 대시보드](https://gh-archive-lakehouse.streamlit.app/)에서 볼 수 있습니다 (화면은 2026-12-24까지의 데이터).

[![이벤트 분류 9개의 일별 건수](docs/screenshots/dashboard_activity.png)](https://gh-archive-lakehouse.streamlit.app/)

<details>
<summary>화면 더 보기: 인기 저장소, PR 라벨</summary>

![7일 이동 기여자 합 기준 인기 저장소 상위 20개](docs/screenshots/dashboard_trending.png)

![라벨이 붙은 PR 수 기준 라벨 상위 20개](docs/screenshots/dashboard_labels.png)

</details>

파이프라인 상태는 [공개 Grafana 대시보드](https://orangehallway460.grafana.net/public-dashboards/90d7bd45134f47558155680965465582)에서 볼 수 있습니다 (2026-12-27 화면).

[![Grafana 파이프라인 대시보드: 매일 작업 실행, 수집, 저장 용량, Athena 스캔량](docs/screenshots/grafana_pipeline.png)](https://orangehallway460.grafana.net/public-dashboards/90d7bd45134f47558155680965465582)

<details>
<summary>Grafana의 GitHub 활동 화면</summary>

[![Grafana 활동 대시보드: 분류별 일별 이벤트, 인기 저장소, 많이 쓰인 PR 라벨](docs/screenshots/grafana_activity.png)](https://orangehallway460.grafana.net/public-dashboards/06962970609341a39a62776dbca93313)

</details>

### 주요 설계 결정

결정마다 버린 대안과 함께 ADR로 남겼습니다 ([docs/adr/](docs/adr/README.md)).

| 결정 | 이유 | ADR |
|---|---|---|
| 쓰기 엔진 Athena, 카탈로그 Glue | 당시 dbt + Iceberg 지원이 가장 성숙했고, 컴팩션·스냅샷 정리를 SQL로 하며, Glue는 모든 엔진이 읽는다. 한 번에 새로 배우는 도구 수를 줄였다 | [001](docs/adr/001-write-engine-athena.md) |
| bronze(원본 JSON) + silver(타입 칸만) | 원본을 남겨 다시 만들 수 있게 하고, silver는 작게 벤치마크용으로. E5가 가능해진다 | [004](docs/adr/004-schema-bronze-silver.md), [006](docs/adr/006-silver-schema-and-partition.md) |
| `day(created_at)` 파티션, 정렬 없음, 스냅샷 7일 | 매일 증분과 맞춘다. 정렬한 사본은 벤치마크(E3)에서만 시험 | [006](docs/adr/006-silver-schema-and-partition.md), [007](docs/adr/007-sort-compaction-snapshots.md) |
| 증분 = 날짜 범위를 지우고 다시 append | 같은 날을 다시 돌려도 결과가 같다 | [022](docs/adr/022-dbt-athena-incremental.md) |
| 사설 VPC + NAT 인스턴스 위의 MWAA Serverless | 노트북 없이 돈다. NAT 게이트웨이(월 약 $33 + 데이터) 대신 NAT 인스턴스(월 약 $7) | [003](docs/adr/003-transform-orchestration-mwaa-serverless.md), [024](docs/adr/024-daily-workflow.md) |
| 정식 측정은 잠깐 켜는 EC2에서만 | 노트북 숫자는 비교할 수 없다. 인스턴스는 측정하는 동안만 있다 | [017](docs/adr/017-benchmark-environment-ec2.md) |
| 규모별로 동결한 벤치마크 테이블 | 매일 파이프라인의 변경이 결과에 영향을 주지 않는다 | [029](docs/adr/029-benchmark-scale-tables.md) |
| 서버 크기에 맞춘 PostgreSQL 설정 한 벌 | 쿼리별 튜닝 없음. 기본값은 따로 잰다 | [028](docs/adr/028-phase4-pg-settings-and-reproducibility.md), [030](docs/adr/030-reproducibility-and-pg-settings-revisited.md) |
| Snowflake는 기준값으로 한 번 재고 제거 | "옮기기 전과 후"의 기준, 계속 드는 비용 없음 | [008](docs/adr/008-engine-scope.md), [027](docs/adr/027-remove-snowflake.md) |

전체 설계는 [docs/phase0-design.md](docs/phase0-design.md)에 있습니다.

## 어떻게 만들었나

- **제가 한 일:** 설계 결정을 내리고(결정마다 버린 대안과 함께 ADR로 남김), 모든 PR을 직접 리뷰했습니다.
- **코드**는 [CLAUDE.md](CLAUDE.md)의 규칙에 따라 코딩 에이전트(Claude Code)로 작성했습니다: 단순하고 읽기 쉬운 코드, PR 하나에 목적 하나, 리뷰어인 제가 모든 줄을 설명할 수 있을 것.
- **비용이 드는 명령**(`terraform apply`, Athena 벤치마크 실행, 배포)은 제가 실행하는 것이 기본입니다. 2차 측정에서는 테이블 만들기, 측정 실행, 서버 삭제를 제 승인을 받아 에이전트가 실행했습니다.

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
make report ARGS="--until 20261206T061858Z --rounds bench/results/ec2_session_20261206/r1.txt bench/results/ec2_session_20261206/r2.txt bench/results/ec2_session_20261206/r3.txt"   # 1차
make report ARGS="--since 20261225T140343Z --rounds bench/results/ec2_session_20261225/r2.txt bench/results/ec2_session_20261225/r3.txt --out bench/report/output/second_round"   # 2차
```

### EC2 측정 세션

| 세션 | 시간 | 비용 | 절차 또는 결과 |
|---|---|---|---|
| 1차 (준비, 두 회차, 근거 수집) | 약 5시간 | 약 $2 | [1차 측정 당시의 README](https://github.com/jiminRolandSong/gh-archive-lakehouse/blob/ffd386d/bench/ec2/README.md) |
| 2차 (세 회차) | 약 11시간 | – | [bench/ec2/README.md](bench/ec2/README.md) |
| 깨끗한 EC2에서 재현 (준비, 1회차) | 약 1.5시간 | 약 $0.3 | [같은 답과 결론](docs/phase7-reproduction.md) |

### 운영 비용

**파이프라인 운영에 한 달 약 $10이 듭니다** (Cost Explorer, 2026-12-07\~10 하루 평균 $0.32).

| 항목 | 하루 |
|---|---|
| NAT 공인 IPv4 주소 | $0.12 |
| NAT 인스턴스 (t4g.nano) | $0.10 |
| S3 | $0.06 |
| NAT 디스크 8GB | $0.02 |
| Athena | $0.01 |
| MWAA Serverless | $0.006 |

Lambda와 CloudWatch는 청구서에 나오지 않았습니다. 벤치마크 측정은 그 위에 한 번씩 드는 비용입니다.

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
