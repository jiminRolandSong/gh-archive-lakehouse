"""내려받은 시간별 파일을 S3 raw 키 구조로 배치한다 (`aws s3 sync`로 올리기 위해).

download_hours.py가 만든 평평한 폴더(data/raw/2026-07-22-14.json.gz)를
Lambda와 같은 키 구조(raw/year=2026/month=07/day=22/hour=14/2026-07-22-14.json.gz)로 만든다.
가능하면 하드 링크를 써서 디스크를 추가로 쓰지 않고, 안 되면 복사한다.

사용법:
    python ingestion/stage_s3_layout.py data/raw data/s3
    aws s3 sync data/s3/raw s3://<raw 버킷>/raw --exclude "*" --include "year=2026/month=07/*"
"""

import argparse
import glob
import os
import shutil


def s3_key(hour_str: str) -> str:
    """ingestion/lambda_function.py의 build_s3_key와 같은 키를 만든다."""
    date_str, hour = hour_str.rsplit("-", 1)
    year, month, day = date_str.split("-")
    return f"raw/year={year}/month={month}/day={day}/hour={hour.zfill(2)}/{hour_str}.json.gz"


def place(src: str, dst: str) -> str:
    """src를 dst 자리에 하드 링크(안 되면 복사)한다. 이미 같은 크기로 있으면 건너뛴다."""
    if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src):
        return "skip"
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    try:
        os.link(src, dst)
        return "link"
    except OSError:
        shutil.copy2(src, dst)
        return "copy"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("src_dir", help="download_hours.py의 출력 폴더 (예: data/raw)")
    parser.add_argument("dst_dir", help="S3 키 구조를 만들 폴더 (예: data/s3)")
    args = parser.parse_args()

    counts = {"link": 0, "copy": 0, "skip": 0}
    for src in sorted(glob.glob(os.path.join(args.src_dir, "*.json.gz"))):
        hour_str = os.path.basename(src).removesuffix(".json.gz")
        dst = os.path.join(args.dst_dir, *s3_key(hour_str).split("/"))
        counts[place(src, dst)] += 1
    print(counts)


if __name__ == "__main__":
    main()
