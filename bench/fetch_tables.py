"""벤치마크 고정 테이블을 S3에서 로컬 폴더로 받는다 (ADR-017·029, 스파이크 #8).

DuckDB 로컬 사본과 PostgreSQL 적재가 이 사본을 읽는다. 받는 것:
- Glue 테이블이 가리키는 현재 메타데이터 파일과, 테이블 위치 아래의 모든 파일(메타데이터·manifest·Parquet)
- 받은 기록 `_fetched.json` (원본 위치, 현재 메타데이터 파일 이름, 받은 시각, 파일 수·바이트)

DuckDB는 이 사본을 `iceberg_scan(<테이블 폴더>, allow_moved_paths=true, version=<메타데이터 버전>)`으로 읽는다.
메타데이터 안의 경로는 s3://로 남아 있으므로 폴더 구조를 원본과 같게 둔다.

사용법:
    python bench/fetch_tables.py --layout silver_day --scale s
    → data/bench/silver_day_s/silver_events/, data/bench/silver_day_s/silver_pr_labels/
    레이아웃마다 받는 테이블은 common.LAYOUTS에 있다 (예: bronze_day는 bronze_events만, ADR-031).

비용: EC2(us-east-1)에서 받으면 전송 요금 0. 노트북으로 받으면 인터넷 전송 요금(약 0.09달러/GB)이 든다.
노트북에서는 XS·S만 받는다 (S 약 0.12GB). M은 EC2에서만 받는다.
AWS 접속 정보는 평소처럼 AWS CLI 설정(프로필·환경 변수)에서 읽는다.
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from engines.common import LAYOUTS

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data" / "bench"
REGION = "us-east-1"


# ---------- 계산 (AWS 없이 테스트한다) ----------


def split_s3_uri(uri: str) -> tuple[str, str]:
    """s3://bucket/a/b/ → ("bucket", "a/b/")."""
    parsed = urlparse(uri)
    if parsed.scheme != "s3":
        raise ValueError(f"s3:// 경로가 아님: {uri}")
    return parsed.netloc, parsed.path.lstrip("/")


def local_path_for(key: str, table_prefix: str, table_dir: Path) -> Path:
    """S3 키를 테이블 폴더 안의 같은 상대 경로로 옮긴다. 테이블 위치 밖의 키는 거부한다."""
    if not key.startswith(table_prefix):
        raise ValueError(f"테이블 위치 밖의 파일: {key}")
    return table_dir / key[len(table_prefix) :]


def metadata_file_name(metadata_location: str) -> str:
    """s3://.../metadata/00001-abc.metadata.json → 00001-abc.metadata.json"""
    return metadata_location.rsplit("/", 1)[-1]


# ---------- AWS ----------


def glue_table(glue, database: str, table: str) -> dict:
    """Glue 테이블의 위치와 현재 메타데이터 파일."""
    response = glue.get_table(DatabaseName=database, Name=table)["Table"]
    location = response["StorageDescriptor"]["Location"].rstrip("/") + "/"
    return {
        "location": location,
        "metadata_location": response["Parameters"]["metadata_location"],
    }


def download_table(s3, location: str, table_dir: Path) -> dict:
    """테이블 위치 아래 파일을 모두 받는다. 같은 크기의 파일이 이미 있으면 건너뛴다."""
    bucket, prefix = split_s3_uri(location)
    files = 0
    total_bytes = 0
    downloaded = 0
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for item in page.get("Contents", []):
            target = local_path_for(item["Key"], prefix, table_dir)
            files += 1
            total_bytes += item["Size"]
            if target.exists() and target.stat().st_size == item["Size"]:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(bucket, item["Key"], str(target))
            downloaded += 1
    return {"files": files, "bytes": total_bytes, "downloaded": downloaded}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", default="silver_day", choices=sorted(LAYOUTS))
    parser.add_argument("--scale", required=True, help="xs, s, m (대소문자 무관)")
    args = parser.parse_args()

    # 실제로 받을 때만 불러온다 (테스트·CI에는 계산 함수만 필요하다).
    import boto3

    scale = args.scale.lower()
    database = f"gh_archive_bench_{args.layout}_{scale}"
    glue = boto3.client("glue", region_name=REGION)
    s3 = boto3.client("s3", region_name=REGION)

    for table in LAYOUTS[args.layout]["tables"]:
        info = glue_table(glue, database, table)
        table_dir = DATA_DIR / f"{args.layout}_{scale}" / table
        counts = download_table(s3, info["location"], table_dir)
        metadata_file = metadata_file_name(info["metadata_location"])
        if not (table_dir / "metadata" / metadata_file).exists():
            raise RuntimeError(f"현재 메타데이터 파일을 받지 못함: {metadata_file}")
        record = {
            "database": database,
            "table": table,
            "source_location": info["location"],
            "metadata_file": metadata_file,
            "fetched_at": datetime.now(UTC).isoformat(),
            **counts,
        }
        (table_dir / "_fetched.json").write_text(
            json.dumps(record, indent=2), encoding="utf-8"
        )
        print(
            f"{database}.{table}: 파일 {counts['files']}개 "
            f"({counts['bytes'] / 1e6:.1f}MB, 새로 받음 {counts['downloaded']}개) → {table_dir}"
        )


if __name__ == "__main__":
    main()
