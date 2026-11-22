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

- 미확인. 측정 시 `ALTER SESSION SET USE_CACHED_RESULT = FALSE`로 결과 캐시를 끈다 (3단계 기준값 측정 전에 확인해서 이 칸을 채운다).

## 아직 풀리지 않은 것

- PG 콜드 Seq Scan이 444MB를 약 2.1초(약 210MB/s)에 읽었는데, `dd` direct I/O로 잰 디스크 속도는 133MB/s다. 정식 측정 전에 원인을 확인한다.
- PG 기본 설정(`shared_buffers` 128MB, `work_mem` 4MB)에서 `count(distinct)`가 임시 파일 약 90MB를 썼다. PG 설정을 기본값으로 둘지는 4단계 전에 정한다.
