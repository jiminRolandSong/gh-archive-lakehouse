"""빠진 시간대를 수집 Lambda로 다시 채운다 (ADR-002).

매시 수집이 재시도까지 실패한 시간(실패 알림 메일)이나 꺼져 있던 구간을 채울 때 쓴다.
Lambda가 같은 S3 키에 덮어쓰므로, 이미 있는 시간을 다시 넣어도 결과가 같다.
실패한 시간이 하나라도 있으면 종료 코드 1.

사용법 (AWS 자격이 있는 노트북에서, Lambda 실행 비용 발생):
    python ingestion/backfill.py 2026-11-28
    python ingestion/backfill.py 2026-11-20 2026-11-27
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

from download_hours import hours_between

FUNCTION_NAME = "gh-archive-raw-ingest"
REGION = "us-east-1"
# GH Archive와 Lambda에 무리를 주지 않게 동시에 5개까지만 부른다.
WORKERS = 5


def finished_hours(hours: list[str], now: datetime) -> list[str]:
    """이미 끝난 시간만 남긴다. GH Archive는 시간이 끝난 뒤에 그 시간 파일을 올린다.

    아직 안 끝난 시간을 부르면 404로 실패하고, 실패 알람(한 시간 오류 3번)이 울린다.
    """
    finished = []
    for hour in hours:
        day, hour_part = hour.rsplit("-", 1)
        start = datetime.fromisoformat(f"{day}T{int(hour_part):02d}:00:00+00:00")
        if start + timedelta(hours=1) <= now:
            finished.append(hour)
    return finished


def invoke_hour(client, hour: str) -> str:
    """시간 하나를 Lambda로 수집한다. 실패해도 예외를 던지지 않고 결과를 한 줄로 돌려준다."""
    try:
        response = client.invoke(
            FunctionName=FUNCTION_NAME,
            InvocationType="RequestResponse",
            Payload=json.dumps({"target_hour": hour}),
        )
        result = json.loads(response["Payload"].read())
    except Exception as error:
        # 부르기 자체의 실패(시간 초과, 호출 한도, 권한). 여기서 던지면 다른 시간의 결과까지 출력되지 않는다.
        return f"FAIL {hour} ({type(error).__name__}: {error})"
    if "FunctionError" in response:
        return f"FAIL {hour} ({result.get('errorMessage')})"
    return f"ok   {hour} {result['bytes'] / 1e6:.1f}MB"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("start", type=date.fromisoformat, help="시작 날짜 (UTC)")
    parser.add_argument("end", type=date.fromisoformat, nargs="?", help="끝 날짜")
    args = parser.parse_args()

    # boto3는 AWS 자격이 있는 노트북에서만 쓴다. CI에는 설치하지 않는다.
    import boto3

    client = boto3.client("lambda", region_name=REGION)
    requested = hours_between(args.start, args.end or args.start)
    hours = finished_hours(requested, datetime.now(UTC))
    if len(hours) < len(requested):
        print(f"아직 끝나지 않은 {len(requested) - len(hours)}시간은 건너뛴다")
    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        results = list(executor.map(lambda hour: invoke_hour(client, hour), hours))
    for line in results:
        print(line)
    failed = sum(line.startswith("FAIL") for line in results)
    print(f"{len(hours) - failed}/{len(hours)} 성공")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
