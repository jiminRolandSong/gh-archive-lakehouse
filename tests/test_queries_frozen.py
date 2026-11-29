"""쿼리 세트 v1 동결 확인 (CLAUDE.md §5-1, ADR-014).

bench/queries/v1/ 아래 SQL 파일의 내용 해시가 FROZEN.json과 같아야 한다.
파일을 고치거나 더하거나 지우면 이 테스트가 실패한다. 바꿔야 하면 v2/를 만들고 ADR을 쓴다.
줄바꿈(CRLF/LF) 차이는 무시한다 (Windows에서 작업해도 같은 해시).
"""

import hashlib
import json
from pathlib import Path

V1_DIR = Path(__file__).resolve().parents[1] / "bench" / "queries" / "v1"


def content_hash(path: Path) -> str:
    text = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(text).hexdigest()


def current_hashes() -> dict:
    return {
        path.relative_to(V1_DIR).as_posix(): content_hash(path)
        for path in sorted(V1_DIR.rglob("*.sql"))
    }


def test_v1_queries_match_frozen_hashes():
    frozen = json.loads((V1_DIR / "FROZEN.json").read_text(encoding="utf-8"))
    assert current_hashes() == frozen["files"]
