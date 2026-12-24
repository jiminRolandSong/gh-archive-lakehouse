"""GH Archive 시간별 파일을 로컬 디렉터리로 내려받는다 (S3·Lambda를 거치지 않음).

용도: 1단계 스파이크 크기표, 로컬 벤치마크용 원본 확보.
이미 같은 크기로 받은 파일은 건너뛰므로, 중간에 끊겨도 다시 실행하면 이어서 받는다.
실패한 시간이 하나라도 있으면 종료 코드 1.

사용법:
    python ingestion/download_hours.py 2026-07-22
    python ingestion/download_hours.py 2026-07-20 2026-07-26 --dest data/raw
"""

import argparse
import os
import shutil
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

BASE_URL = "https://data.gharchive.org"
WORKERS = 4
TIMEOUT_SECONDS = 120
USER_AGENT = "gh-archive-dbt-downloader/1.0"


def hours_between(start: date, end: date) -> list[str]:
    """start부터 end까지(둘 다 포함) 모든 시간 파일 이름(YYYY-MM-DD-H)을 만든다."""
    hours = []
    day = start
    while day <= end:
        hours.extend(f"{day.isoformat()}-{hour}" for hour in range(24))
        day += timedelta(days=1)
    return hours


def download(hour: str, dest: str) -> str:
    """시간 파일 하나를 받는다. 실패해도 예외를 던지지 않고 결과를 한 줄로 돌려준다."""
    try:
        return fetch_to_file(hour, dest)
    except OSError as error:  # HTTPError, URLError, 타임아웃 모두 OSError의 하위 클래스
        return f"FAIL {hour} ({error})"


def fetch_to_file(hour: str, dest: str) -> str:
    """시간 파일 하나를 dest에 저장한다."""
    path = os.path.join(dest, f"{hour}.json.gz")
    request = urllib.request.Request(
        f"{BASE_URL}/{hour}.json.gz", headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        expected = int(response.headers.get("Content-Length", 0))
        if os.path.exists(path) and os.path.getsize(path) == expected:
            return f"skip {hour} (이미 있음)"
        # 받는 도중 끊기면 반쪽 파일이 남지 않도록 임시 이름으로 받은 뒤 바꾼다.
        tmp_path = path + ".part"
        with open(tmp_path, "wb") as f:
            shutil.copyfileobj(response, f)
    if expected and os.path.getsize(tmp_path) != expected:
        os.remove(tmp_path)
        return f"FAIL {hour} (크기 불일치)"
    os.replace(tmp_path, path)
    return f"ok   {hour} {expected / 1e6:.1f}MB"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("start", help="시작 날짜 YYYY-MM-DD")
    parser.add_argument("end", nargs="?", help="끝 날짜 YYYY-MM-DD (기본: 시작 날짜)")
    parser.add_argument("--dest", default=os.path.join("data", "raw"))
    args = parser.parse_args()

    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end) if args.end else start
    os.makedirs(args.dest, exist_ok=True)

    hours = hours_between(start, end)
    failed = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for line in pool.map(lambda hour: download(hour, args.dest), hours):
            print(line)
            failed += line.startswith("FAIL")
    print(f"{len(hours) - failed}/{len(hours)} 성공")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
