"""S3 raw 버킷의 시간별 파일을 GH Archive 원본 크기표와 비교한다 (스파이크 #12).

입력:
    1) S3 목록: aws s3api list-objects-v2 결과 JSON ([{"Key": ..., "Size": ...}, ...])
    2) GH Archive 크기표: ingestion/check_hour_sizes.py가 만든 CSV (hour, status, bytes)

출력: S3에 없는 시간, 크기가 다른 시간, 크기표에 없는데 S3에만 있는 시간.

사용법:
    python ingestion/compare_s3_raw.py s3_2026-07.json sizes_2026-07.csv
"""

import argparse
import csv
import json


def read_text(path: str) -> str:
    """PowerShell이 만든 파일도 읽을 수 있게 UTF-16과 UTF-8(BOM 포함)을 모두 받는다."""
    with open(path, "rb") as f:
        raw = f.read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def load_s3_sizes(path: str) -> dict[str, int]:
    """S3 목록에서 {시간: 바이트}를 만든다. 키 끝의 파일 이름(YYYY-MM-DD-H.json.gz)이 시간이다."""
    objects = json.loads(read_text(path)) or []
    sizes = {}
    for obj in objects:
        file_name = obj["Key"].rsplit("/", 1)[-1]
        if file_name.endswith(".json.gz"):
            sizes[file_name.removesuffix(".json.gz")] = int(obj["Size"])
    return sizes


def load_archive_sizes(path: str) -> dict[str, int]:
    """GH Archive 크기표에서 파일이 있는 시간만 {시간: 바이트}로 읽는다."""
    sizes = {}
    for row in csv.DictReader(read_text(path).splitlines()):
        if row["status"] in ("200", "206"):
            sizes[row["hour"]] = int(row["bytes"])
    return sizes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("s3_listing", help="aws s3api list-objects-v2 결과 JSON")
    parser.add_argument("archive_sizes", help="check_hour_sizes.py가 만든 CSV")
    args = parser.parse_args()

    s3 = load_s3_sizes(args.s3_listing)
    archive = load_archive_sizes(args.archive_sizes)

    missing = sorted(hour for hour in archive if hour not in s3)
    different = sorted(
        hour for hour in archive if hour in s3 and s3[hour] != archive[hour]
    )
    extra = sorted(hour for hour in s3 if hour not in archive)

    print(f"GH Archive 시간 {len(archive)}개, S3 시간 {len(s3)}개")
    print(f"S3에 없음 ({len(missing)}): {missing}")
    print(f"크기 다름 ({len(different)}):")
    for hour in different:
        print(f"  {hour}: S3 {s3[hour]:,} / GH Archive {archive[hour]:,}")
    print(f"S3에만 있음 ({len(extra)}): {extra}")


if __name__ == "__main__":
    main()
