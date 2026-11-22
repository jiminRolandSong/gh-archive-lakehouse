"""GH Archive 한 달치 시간별 파일 크기를 내려받지 않고 확인한다.

각 시간 파일에 첫 1바이트만 요청(Range: bytes=0-0)해서 HTTP 상태와
전체 크기(Content-Range의 "/" 뒤 숫자)를 기록한다. HEAD는 403으로 막혀서 쓰지 않는다.
용도: 1단계 스파이크 (설계 §7 #12 누락 확인, 월 크기표, 급락 구간 찾기).

사용법:
    python ingestion/check_hour_sizes.py 2026-08
    python ingestion/check_hour_sizes.py 2026-08 --out sizes_2026-08.csv

출력:
    - CSV: hour, status, bytes (시간별 1행)
    - 화면: 일별 합계와, 그달 중앙값의 절반보다 작은 시간 목록
"""

import argparse
import calendar
import csv
import statistics
import sys
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

BASE_URL = "https://data.gharchive.org"
WORKERS = 8
TIMEOUT_SECONDS = 30
USER_AGENT = "gh-archive-dbt-size-check/1.0"
OK_STATUSES = (200, 206)  # 206 = Range 요청 성공, 200 = 서버가 Range를 무시함


def hours_in_month(year: int, month: int) -> list[str]:
    """해당 달의 모든 시간 파일 이름을 GH Archive 형식(YYYY-MM-DD-H)으로 만든다."""
    days = calendar.monthrange(year, month)[1]
    return [
        f"{year:04d}-{month:02d}-{day:02d}-{hour}"
        for day in range(1, days + 1)
        for hour in range(24)
    ]


def total_size(headers) -> int:
    """응답 헤더에서 파일 전체 크기를 읽는다. Range 응답이면 Content-Range, 아니면 Content-Length."""
    content_range = headers.get("Content-Range")  # 예: "bytes 0-0/21830838"
    if content_range:
        return int(content_range.rsplit("/", 1)[1])
    return int(headers.get("Content-Length", 0))


def fetch_size(hour: str) -> tuple[str, int, int]:
    """시간 파일 하나의 (시간, HTTP 상태, 바이트 수)를 돌려준다. 본문은 읽지 않는다.

    네트워크 오류는 상태 0으로 기록한다.
    """
    request = urllib.request.Request(
        f"{BASE_URL}/{hour}.json.gz",
        headers={"Range": "bytes=0-0", "User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return hour, response.status, total_size(response.headers)
    except urllib.error.HTTPError as error:
        return hour, error.code, 0
    except (urllib.error.URLError, TimeoutError):
        return hour, 0, 0


def print_summary(rows: list[tuple[str, int, int]]) -> None:
    """일별 합계와 크기가 작은 시간 목록을 출력한다."""
    daily: dict[str, int] = {}
    for hour, _status, size in rows:
        day = hour.rsplit("-", 1)[0]
        daily[day] = daily.get(day, 0) + size

    print("day,total_mb")
    for day, size in daily.items():
        print(f"{day},{size / 1e6:.1f}")

    present = [size for _hour, status, size in rows if status in OK_STATUSES]
    missing = [hour for hour, status, _size in rows if status not in OK_STATUSES]
    median = statistics.median(present) if present else 0
    small = [
        hour
        for hour, status, size in rows
        if status in OK_STATUSES and size < median / 2
    ]
    status_counts = Counter(status for _hour, status, _size in rows)

    print(
        f"\n파일 있음 {len(present)} / 전체 {len(rows)}, 시간당 중앙값 {median / 1e6:.1f}MB"
    )
    print(f"HTTP 상태별 개수 (0 = 네트워크 오류): {dict(status_counts)}")
    print(f"누락 ({len(missing)}): {missing}")
    print(f"중앙값의 절반 미만 ({len(small)}): {small}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("month", help="YYYY-MM, 예: 2026-08")
    parser.add_argument("--out", help="CSV 경로 (기본: sizes_<month>.csv)")
    args = parser.parse_args()

    year, month = (int(part) for part in args.month.split("-"))
    hours = hours_in_month(year, month)

    # 744번 실패하기 전에 첫 시간 하나로 접속이 되는지 먼저 확인한다.
    first = fetch_size(hours[0])
    if first[1] not in OK_STATUSES:
        print(f"첫 요청 실패: {hours[0]} -> HTTP 상태 {first[1]} (0 = 네트워크 오류)")
        sys.exit(1)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(fetch_size, hours))

    out_path = args.out or f"sizes_{args.month}.csv"
    with open(out_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["hour", "status", "bytes"])
        writer.writerows(rows)

    print_summary(rows)
    print(f"\nCSV 저장: {out_path}")


if __name__ == "__main__":
    main()
