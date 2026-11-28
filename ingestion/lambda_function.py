"""매시 수집 Lambda: GH Archive 시간 파일 하나를 받아 S3 raw에 그대로 올린다 (ADR-002).

- Snowflake 적재는 없다. 변환은 dbt-athena가 raw를 읽어서 한다 (ADR-001, 002).
- 입력이 비어 있으면 직전 시간(UTC) 파일을 받는다. 다시 받을 때는 {"target_hour": "2026-07-22-14"}.
- 같은 시간은 같은 S3 키에 덮어쓴다. 다시 실행해도 결과가 같다 (멱등).
- 파일이 아직 없거나(404) 받다가 끊기면 예외를 던진다. Lambda 비동기 재시도(2회)가 다시 실행하고,
  모두 실패하면 CloudWatch 알람이 메일을 보낸다 (infra/terraform/main/ingest_lambda.tf).
- 외부 패키지가 없다. urllib(표준 라이브러리)와 boto3(Lambda 런타임에 포함)만 쓴다.

환경 변수: RAW_BUCKET (raw 버킷 이름)
"""

import os
import re
import urllib.request
from datetime import UTC, datetime, timedelta

SOURCE_URL = "https://data.gharchive.org/{hour}.json.gz"
TIMEOUT_SECONDS = 120
USER_AGENT = "gh-archive-lakehouse-ingest/1.0"
# GH Archive 파일 이름: 날짜-시간, 시간은 0을 붙이지 않는다 (2026-07-22-9)
HOUR_PATTERN = re.compile(r"^(\d{4})-(\d{2})-(\d{2})-(\d{1,2})$")


def previous_hour(now: datetime) -> str:
    """now(UTC)의 직전 시간을 GH Archive 이름으로 낸다. 00시대면 전날 23시."""
    target = now - timedelta(hours=1)
    return f"{target.date().isoformat()}-{target.hour}"


def resolve_hour(event: dict, now: datetime) -> str:
    """받을 시간. 입력에 target_hour가 있으면 그것을, 없으면 직전 시간을 쓴다."""
    hour = event.get("target_hour") or previous_hour(now)
    match = HOUR_PATTERN.match(hour)
    if not match or not 0 <= int(match.group(4)) <= 23:
        raise ValueError(f"target_hour 형식이 아님: {hour!r} (예: 2026-07-22-14)")
    # 실제 있는 날짜인지 확인한다 (2026-02-30 같은 값 거르기)
    datetime.strptime(hour.rsplit("-", 1)[0], "%Y-%m-%d")
    return hour


def build_s3_key(hour: str) -> str:
    """S3 키. v1 Lambda와 같은 구조라 기존 raw와 Athena 외부 테이블 경로가 그대로 맞는다."""
    date_str, hour_part = hour.rsplit("-", 1)
    year, month, day = date_str.split("-")
    return f"raw/year={year}/month={month}/day={day}/hour={hour_part.zfill(2)}/{hour}.json.gz"


def lambda_handler(event, context):
    # boto3는 Lambda 런타임에 있다. CI에는 설치하지 않아서, 테스트가 이 파일을 읽을 수 있게 여기서 불러온다.
    import boto3

    hour = resolve_hour(event or {}, datetime.now(UTC))
    key = build_s3_key(hour)
    bucket = os.environ["RAW_BUCKET"]
    s3 = boto3.client("s3")

    request = urllib.request.Request(
        SOURCE_URL.format(hour=hour), headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        expected = int(response.headers.get("Content-Length", 0))
        # 받으면서 바로 올린다 (파일을 메모리나 디스크에 다 담지 않는다).
        # 크면 boto3가 나눠 올리고, 중간에 실패하면 올리던 조각을 지운다.
        s3.upload_fileobj(response, bucket, key)

    # 끊긴 채로 끝난 경우를 잡는다: 올라간 크기가 원본 크기와 같아야 한다.
    uploaded = s3.head_object(Bucket=bucket, Key=key)["ContentLength"]
    if expected and uploaded != expected:
        raise RuntimeError(f"{key}: 크기 불일치 (원본 {expected}, S3 {uploaded})")

    print(f"ok {hour} -> s3://{bucket}/{key} ({uploaded:,} bytes)")
    return {"hour": hour, "key": key, "bytes": uploaded}
