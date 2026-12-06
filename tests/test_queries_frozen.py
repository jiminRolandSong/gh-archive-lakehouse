"""벤치마크 쿼리 동결 확인 (CLAUDE.md §5-1, ADR-014·031).

bench/queries/<쿼리 세트>/ 아래 SQL 파일의 내용 해시가 그 폴더의 FROZEN.json과 같아야 한다.
- v1: 쿼리 세트 v1 (2026-11-29 동결)
- e5: 실험 E5의 bronze Q4 (2026-12-06 동결, ADR-031 결정 2)
파일을 고치거나 더하거나 지우면 이 테스트가 실패한다. 바꿔야 하면 새 쿼리 세트를 만들고 ADR을 쓴다.
줄바꿈(CRLF/LF) 차이는 무시한다 (Windows에서 작업해도 같은 해시).
"""

import hashlib
import json
from pathlib import Path

import pytest

QUERIES_DIR = Path(__file__).resolve().parents[1] / "bench" / "queries"


def content_hash(path: Path) -> str:
    text = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(text).hexdigest()


def current_hashes(query_set_dir: Path) -> dict:
    return {
        path.relative_to(query_set_dir).as_posix(): content_hash(path)
        for path in sorted(query_set_dir.rglob("*.sql"))
    }


@pytest.mark.parametrize("query_set", ["v1", "e5"])
def test_queries_match_frozen_hashes(query_set):
    query_set_dir = QUERIES_DIR / query_set
    frozen = json.loads((query_set_dir / "FROZEN.json").read_text(encoding="utf-8"))
    assert current_hashes(query_set_dir) == frozen["files"]


def test_every_query_set_folder_is_frozen():
    # 새 쿼리 세트 폴더를 만들고 동결 확인에 넣는 것을 잊지 않게 한다
    folders = sorted(p.name for p in QUERIES_DIR.iterdir() if p.is_dir())
    assert folders == ["e5", "v1"]
