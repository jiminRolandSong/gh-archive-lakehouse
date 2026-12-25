"""엔진 실행기가 함께 쓰는 계산과 기록 함수 (4단계, CLAUDE.md §5).

엔진과 상관없는 일만 둔다: 쿼리 목록, 레이아웃별 테이블·쿼리(LAYOUTS), 결과 해시, 쿼리 순서 섞기, 중앙값 요약, git 정보,
결과 파일에 추가, 정식 측정 조건 검사, 실행 끝 요약 출력.
엔진마다 다른 일(접속, 콜드 상태 만들기, 시간·스캔량 읽기)은 각 실행기 파일에 둔다.
처음 함수들은 3단계 Snowflake 기준값 실행기(snowflake_native.py)에서, 정식 측정 조건 검사와
요약 출력은 4단계 세 실행기(DuckDB·Athena·PostgreSQL)에서 옮겨 왔다. 동작은 같다.
"""

import hashlib
import json
import platform
import random
import statistics
import subprocess
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
# 쿼리 세트 v1 (ADR-014·029). 엔진마다 bench/queries/v1/<엔진>/<이름>.sql이 있다.
QUERIES = [
    "q1_trending_repos",
    "q2_contributor_retention",
    "q3_language_trends",
    "q4_label_usage",
    "q5_one_day",
    "q6_one_repo",
    "q7a_all_columns",
    "q7b_two_columns",
]
# 레이아웃마다 담는 테이블과 재는 쿼리 (ADR-029·031). 쿼리 파일 = bench/queries/<query_set>/<엔진>/<쿼리>.sql
# 쿼리 이름이 같으면 같은 질문이라 결과 해시가 같아야 한다 (check_consistency.py가 비교한다).
# bronze_day의 q4_label_usage는 쿼리 세트 e5(bronze JSON을 파싱하는 Q4)이고, silver_day의 v1 Q4와 비교한다.
LAYOUTS = {
    # 규모별 고정 테이블: 엔진 비교(6단계)와 레이아웃 실험의 기준 (ADR-029)
    "silver_day": {
        "tables": ["silver_events", "silver_pr_labels"],
        "query_set": "v1",
        "queries": QUERIES,
    },
    # E1 파티션 없음: Q5 특정 하루 (ADR-031)
    "silver_nopart": {
        "tables": ["silver_events"],
        "query_set": "v1",
        "queries": ["q5_one_day"],
    },
    # E2 1시간씩 쓴 작은 파일: Q1~Q3 (ADR-031)
    "silver_hourly": {
        "tables": ["silver_events"],
        "query_set": "v1",
        "queries": [
            "q1_trending_repos",
            "q2_contributor_retention",
            "q3_language_trends",
        ],
    },
    # E2 행 그룹 통제: 하루 파일 1개, 행 그룹 약 24개. Q6은 E3의 정렬 없는 쪽 기준 (ADR-033)
    "silver_day_rg24": {
        "tables": ["silver_events"],
        "query_set": "v1",
        "queries": [
            "q1_trending_repos",
            "q2_contributor_retention",
            "q3_language_trends",
            "q6_one_repo",
        ],
    },
    # E3 repo_id 정렬: Q6 저장소 하나 (ADR-013·033)
    "silver_day_sorted": {
        "tables": ["silver_events"],
        "query_set": "v1",
        "queries": ["q6_one_repo"],
    },
    # E5 bronze JSON: Q4 라벨 (ADR-031). DuckDB 로컬 사본으로만 잰다 (CLAUDE.md §6)
    "bronze_day": {
        "tables": ["bronze_events"],
        "query_set": "e5",
        "queries": ["q4_label_usage"],
    },
}
# EC2(Nitro)는 이 파일에 인스턴스 종류를 적어 둔다 (예: m7i.xlarge).
DMI_PRODUCT_NAME = Path("/sys/devices/virtual/dmi/id/product_name")


def normalize_value(value) -> str:
    """결과 값 하나를 엔진과 상관없는 문자열로 바꾼다. null은 NULL, 날짜는 YYYY-MM-DD."""
    if value is None:
        return "NULL"
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def query_path(layout: str, engine: str, query: str) -> Path:
    """레이아웃·엔진·쿼리 → SQL 파일 경로 (LAYOUTS의 query_set 폴더)."""
    query_set = LAYOUTS[layout]["query_set"]
    return REPO_ROOT / "bench" / "queries" / query_set / engine / f"{query}.sql"


def result_fingerprint(rows: list[tuple]) -> tuple[int, str]:
    """행 수와 '정렬 후 해시'를 낸다 (CLAUDE.md §5-7). 행 순서와 상관없이 같은 값이 나온다."""
    lines = sorted("|".join(normalize_value(v) for v in row) for row in rows)
    digest = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
    return len(rows), digest


def round_orders(names: list[str], rounds: int, rng: random.Random) -> list[list[str]]:
    """라운드마다 쿼리 순서를 섞는다 (CLAUDE.md §5-6)."""
    orders = []
    for _ in range(rounds):
        order = list(names)
        rng.shuffle(order)
        orders.append(order)
    return orders


def summarize(values: list[float]) -> dict:
    """대표값은 중앙값, 최소·최대도 함께 (CLAUDE.md §5-5)."""
    return {
        "median": statistics.median(values),
        "min": min(values),
        "max": max(values),
    }


def git_info() -> dict:
    """결과 행에 남길 git SHA와, 커밋하지 않은 변경이 있었는지 (CLAUDE.md §5-3).

    bench/results/는 빼고 본다. 한 회차 안에서 앞 실행기가 쓴 결과 파일 때문에
    다음 실행기의 정식 측정이 막히지 않게 하기 위해서다 (결과 파일은 코드가 아니다).
    """
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--", ".", ":(exclude)bench/results"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    ).stdout.strip()
    return {"git_sha": sha, "git_dirty": bool(dirty)}


def append_result(path: Path, row: dict) -> None:
    # 추가만 한다 (CLAUDE.md §5-2). 중간에 멈춰도 그때까지의 결과가 남는다.
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


IMDS = "http://169.254.169.254/latest"


def instance_type() -> str | None:
    """EC2 인스턴스 종류. EC2가 아니면 None.

    인스턴스 메타데이터(IMDSv2)를 먼저 묻고, 안 되면 DMI 파일을 읽는다. Linux에서만 묻는다.
    """
    if platform.system() != "Linux":
        return None
    try:
        token_request = urllib.request.Request(
            f"{IMDS}/api/token",
            method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"},
        )
        token = urllib.request.urlopen(token_request, timeout=1).read().decode()
        type_request = urllib.request.Request(
            f"{IMDS}/meta-data/instance-type",
            headers={"X-aws-ec2-metadata-token": token},
        )
        return urllib.request.urlopen(type_request, timeout=1).read().decode().strip()
    except OSError:
        pass
    if DMI_PRODUCT_NAME.exists():
        return DMI_PRODUCT_NAME.read_text(encoding="utf-8").strip()
    return None


def official_problems(
    system: str, instance_type: str | None, expected: str, git_dirty: bool
) -> list[str]:
    """정식 측정(bench/results/에 남기는 실행)을 막는 이유 목록. 비어 있으면 정식 측정 가능 (ADR-017)."""
    problems = []
    if system != "Linux":
        problems.append(f"Linux가 아님 ({system})")
    if instance_type != expected:
        problems.append(f"인스턴스가 {expected}가 아님 ({instance_type})")
    if git_dirty:
        problems.append("커밋하지 않은 변경이 있음 (결과의 git SHA와 코드가 달라진다)")
    return problems


def print_summary(rows: list[dict], names: list[str]) -> None:
    """쿼리·모드별 클라이언트 시간 중앙값(최소~최대), 스캔 MB(있을 때), 결과 해시 개수."""
    print("\n쿼리 / 모드: 클라이언트 시간 중앙값(최소~최대), 결과 해시 개수")
    for name in names:
        for mode in ["cold", "warm"]:
            picked = [r for r in rows if r["query"] == name and r["mode"] == mode]
            if (
                not picked
            ):  # 실행 제한을 넘어 시간이 없는 칸 (PostgreSQL, ADR-033 결정 8)
                print(f"{name:26} {mode:4} 측정값 없음")
                continue
            s = summarize([r["client_seconds"] for r in picked])
            hashes = {r["result_hash"] for r in picked}
            scan = ""
            if "bytes_scanned" in picked[0]:
                scan = f", scan {picked[0]['bytes_scanned'] / 1e6:.1f}MB"
            print(
                f"{name:26} {mode:4} {s['median']:.3f}s "
                f"({s['min']:.3f}~{s['max']:.3f}){scan}, 해시 {len(hashes)}개"
            )
