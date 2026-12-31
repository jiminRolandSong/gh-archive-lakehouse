# 엔진별 캐시와 콜드 상태 만드는 방법

> 실제로 확인한 내용만 적는다 (설계 §5, ADR-010). 근거: `docs/spike/phase1-results.md` "#11 상세",
> 확인 스크립트 `bench/spike/ec2/cache_check.sh`.
> 확인 환경: EC2 m7i.xlarge, Amazon Linux 2023, gp3 50GB(3,000 IOPS, 125MiB/s), 2026-11-22.

## 공통 규칙

- **결과 캐시는 어떤 측정에서도 쓰지 않는다** (CLAUDE.md §5-4).
- 콜드 = 엔진 자체 캐시와 OS 페이지 캐시가 모두 비어 있는 첫 실행. 웜 = 같은 상태에서 바로 다시 실행.
- 정식 측정은 Linux EC2에서만 한다 (ADR-017). Windows 노트북은 OS 캐시를 비우는 간단한 방법이 없어 콜드 측정에 쓰지 않는다.

OS 페이지 캐시 비우기 (Linux):

```bash
sync
echo 3 | sudo tee /proc/sys/vm/drop_caches > /dev/null
```

## DuckDB

| 상태 | 만드는 방법 | 확인 결과 (silver S Parquet 78MB, `count(distinct repo_id), count(*)`) |
|---|---|---|
| 콜드 | OS 캐시 비우기 + **새 프로세스**로 실행 | 0.151~0.157초 (3회) |
| 웜 | OS 캐시를 두고 새 프로세스로 실행 | 0.073~0.074초 (3회) |

- 쿼리마다 새 프로세스로 실행하면 DuckDB 자체 버퍼는 남지 않는다. 콜드·웜 차이는 OS 캐시에서 온다.
- 결과 캐시 기능이 없다.

## PostgreSQL 16

| 상태 | 만드는 방법 | 확인 결과 (silver S, 힙 444MB) |
|---|---|---|
| 콜드 | `sudo systemctl restart postgresql`(공유 버퍼 비우기) + OS 캐시 비우기 | 테이블 전체 읽기: `shared read` 56,848페이지, 2.06~2.30초 |
| 웜 | 재시작 없이 바로 다시 실행 | 테이블 전체 읽기: `shared read` 여전히 약 56,800, **0.34초** |

- **큰 테이블 전체 읽기(Seq Scan)는 공유 버퍼를 거의 쓰지 않는다** (작은 링 버퍼만 씀). 그래서 웜에서도 `read`로 기록되고, 빨라진 이유는 OS 캐시다. 재시작만으로는 콜드가 되지 않는다. OS 캐시 비우기를 반드시 같이 한다.
- 콜드 여부 확인: `EXPLAIN (ANALYZE, BUFFERS)`의 `shared read`·`hit`과 실행 시간을 결과와 함께 남긴다.
- 인덱스만 읽는 쿼리(Index Only Scan)에서도 재시작 후 `read` 4,759(=B-tree 37MB)로 다시 읽는 것을 확인했다. 이때 `hit`이 큰 것은 한 쿼리 안에서 같은 페이지를 반복 접근한 횟수다.
- 결과 캐시 기능이 없다.

## Athena

- 쿼리 결과 재사용(Reuse query results)을 끈다. 콘솔에서는 토글을 끈 상태로 실행했다. 하네스는 `StartQueryExecution`에서 결과 재사용을 켜지 않는다 (기본값 꺼짐을 코드에 명시).
- 사용자가 제어할 수 있는 데이터 캐시는 없다. 콜드·웜을 나눠 재되, 차이는 결과로 기록만 한다.

## Snowflake (기준값)

확인: 2026-11-28 기준값 측정 (`bench/engines/snowflake_native.py`, X-Small, 7월 M, 결과 `bench/results/snowflake_native_M_20261128T063423Z.jsonl`).

| 상태 | 만드는 방법 | 확인 결과 |
|---|---|---|
| 콜드 | 쿼리마다 웨어하우스 `SUSPEND` → `RESUME` (상태가 SUSPENDED / STARTED가 될 때까지 기다림) | 12회 모두 `percentage_scanned_from_cache` = 0 |
| 웜 | 켜 둔 채로 웜업 1회 뒤 반복 | 20회 모두 `percentage_scanned_from_cache` = 1 |

- 결과 캐시는 세션에서 끈다: `ALTER SESSION SET USE_CACHED_RESULT = FALSE`. 웜에서도 매번 실제로 읽고 계산했다 (스캔 바이트가 콜드와 같음).
- 웨어하우스를 멈추면 로컬 디스크 캐시가 비워진다. 콜드 확인은 `GET_QUERY_OPERATOR_STATS`의 테이블 스캔 연산자 `io.percentage_scanned_from_cache`로 한다 (`INFORMATION_SCHEMA` 쿼리 기록에는 이 칸이 없다).
- 콜드는 켤 때마다 최소 60초가 과금된다. 비용 계산에 반영한다 (CLAUDE.md §5-11).

## 아직 풀리지 않은 것

- PG 콜드 Seq Scan이 444MB를 약 2.1초(약 210MB/s)에 읽었는데, `dd` direct I/O로 잰 디스크 속도는 133MB/s다. 정식 측정 전에 원인을 확인한다.
- PG 기본 설정(`shared_buffers` 128MB, `work_mem` 4MB)에서 `count(distinct)`가 임시 파일 약 90MB를 썼다. → 정식 측정은 서버 크기 기준 설정 한 벌로 하기로 정했다 (`work_mem` 256MB 등, ADR-028).
