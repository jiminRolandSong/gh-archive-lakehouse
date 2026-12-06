"""DuckDB가 읽을 Iceberg 테이블 준비 (duckdb_engine.py·duckdb_profile.py가 함께 쓴다, ADR-011·029·031).

- load_tables: fetch_tables.py가 받은 로컬 사본의 폴더·Iceberg 버전·스냅샷 ID (S3 직접 읽기면 원본 위치도)
- view_sql: 테이블마다 뷰를 만드는 하네스 준비 SQL
duckdb_engine.py가 300줄을 넘어 나눴다 (CLAUDE.md §4). 측정 코드는 duckdb_engine.py에 그대로 있다.
"""

import json

from common import LAYOUTS, REPO_ROOT

DATA_DIR = REPO_ROOT / "data" / "bench"


def iceberg_version(metadata_file: str) -> str:
    """00001-abc.metadata.json → 00001-abc (iceberg_scan의 version 인자, 스파이크 #8 C1)."""
    suffix = ".metadata.json"
    if not metadata_file.endswith(suffix):
        raise ValueError(f"메타데이터 파일 이름이 아님: {metadata_file}")
    return metadata_file[: -len(suffix)]


def current_snapshot_id(metadata: dict) -> int:
    """Iceberg 메타데이터 JSON의 현재 스냅샷 ID."""
    return metadata["current-snapshot-id"]


def view_sql(name: str, table: dict) -> str:
    """뷰 하나를 만드는 하네스 준비 SQL (벤치마크 SQL은 .sql 파일).

    뷰 정의에는 매개변수를 쓸 수 없어 경로를 넣는다. 경로는 _fetched.json에서 온 값이다.
    - 로컬 사본: 메타데이터 안 경로가 s3://로 남아 있어 allow_moved_paths가 필요하다 (스파이크 #8)
    - S3 직접 읽기(ADR-011 "로컬 vs S3" 비교): 원본 테이블 위치를 그대로 읽는다
    """
    if "s3_location" in table:
        return (
            f"create view {name} as select * from iceberg_scan("
            f"'{table['s3_location']}', version = '{table['version']}')"
        )
    return (
        f"create view {name} as select * from iceberg_scan("
        f"'{table['dir']}', allow_moved_paths = true, version = '{table['version']}')"
    )


def load_tables(layout: str, scale: str, s3_region: str | None = None) -> dict:
    """로컬 사본의 폴더, Iceberg 버전, 스냅샷 ID (fetch_tables.py가 남긴 _fetched.json).

    s3_region을 주면 S3 직접 읽기: 원본 위치(_fetched.json의 source_location)를 함께 넣는다.
    로컬 사본의 메타데이터로 스냅샷 ID를 확인하므로 S3에서도 같은 스냅샷을 읽는다 (같은 version 파일).
    """
    tables = {}
    for name in LAYOUTS[layout]["tables"]:
        table_dir = DATA_DIR / f"{layout}_{scale}" / name
        fetched_path = table_dir / "_fetched.json"
        if not fetched_path.exists():
            raise SystemExit(
                f"{table_dir}가 없습니다. 먼저 실행하세요: "
                f"python bench/fetch_tables.py --layout {layout} --scale {scale}"
            )
        fetched = json.loads(fetched_path.read_text(encoding="utf-8"))
        metadata_path = table_dir / "metadata" / fetched["metadata_file"]
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        tables[name] = {
            "dir": table_dir.as_posix(),
            "version": iceberg_version(fetched["metadata_file"]),
            "snapshot_id": current_snapshot_id(metadata),
            "database": fetched["database"],
        }
        if s3_region:
            # Glue 위치는 '/'로 끝난다. 그대로 두면 DuckDB가 '.../silver_events//metadata/...'를 찾아 실패한다
            # (S3에서 '//'는 다른 키, 2026-12-06 노트북에서 확인)
            tables[name]["s3_location"] = fetched["source_location"].rstrip("/")
            tables[name]["s3_region"] = s3_region
    return tables
