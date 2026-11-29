"""매일 작업 네트워크 확인 (ADR-003 "3단계에서 확인할 것" 1번).

MWAA Serverless 워커를 사설 VPC + NAT 인스턴스로 띄웠을 때 매일 작업에 필요한 곳에 모두 닿는지 본다.
- AWS: STS, S3(lake, 게이트웨이 엔드포인트), Glue(silver 테이블), Athena(실제 쿼리 1개)
- 인터넷: Claude API(인사이트 단계), PyPI
하나라도 안 되면 작업을 실패로 끝낸다. 결과는 로그의 NETWORK_CHECK_RESULT 한 줄.

PythonOperator가 run()을 부른다 (check_network.yaml). boto3는 워커에 사전 설치되어 있다.
"""

import json
import time
import urllib.error
import urllib.request

REGION = "us-east-1"
WORKGROUP = "gh-archive"
GLUE_DB = "gh_archive_silver"
GLUE_TABLE = "silver_events"
INTERNET_URLS = {
    "claude_api": "https://api.anthropic.com",
    "pypi": "https://pypi.org/simple/",
}


def http_status(url: str, timeout: int = 10) -> int:
    """HTTP 응답 코드. 401·404 같은 오류 응답도 '닿았다'로 본다 (인증 없이 부르므로)."""
    request = urllib.request.Request(
        url, headers={"User-Agent": "gh-archive-network-check"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def probe(fn) -> dict:
    """fn을 실행해 결과와 걸린 시간을 남긴다. 실패해도 예외를 던지지 않고 기록한다."""
    start = time.time()
    try:
        detail = fn()
        ok = True
    except Exception as exc:  # noqa: BLE001 — 어떤 실패든 결과로 남기는 게 목적이다
        detail = f"{type(exc).__name__}: {exc}"[:300]
        ok = False
    return {"ok": ok, "seconds": round(time.time() - start, 2), "detail": detail}


def failed(results: dict) -> list[str]:
    """실패한 확인 이름 목록."""
    return sorted(name for name, result in results.items() if not result["ok"])


def run_athena_query(athena, output_location: str) -> str:
    """Athena에 아주 작은 쿼리를 보내 끝까지 도는지 본다 (API + 결과 쓰기)."""
    query_id = athena.start_query_execution(
        QueryString="select 1",
        WorkGroup=WORKGROUP,
        ResultConfiguration={"OutputLocation": output_location},
    )["QueryExecutionId"]
    for _ in range(60):
        state = athena.get_query_execution(QueryExecutionId=query_id)["QueryExecution"]
        status = state["Status"]["State"]
        if status in ("SUCCEEDED", "FAILED", "CANCELLED"):
            if status != "SUCCEEDED":
                raise RuntimeError(
                    f"{status}: {state['Status'].get('StateChangeReason')}"
                )
            return query_id
        time.sleep(1)
    raise TimeoutError(f"query {query_id} did not finish in 60s")


def run() -> dict:
    import boto3
    from botocore.config import Config

    config = Config(connect_timeout=5, read_timeout=20, retries={"max_attempts": 2})
    results = {}

    sts = boto3.client("sts", region_name=REGION, config=config)
    results["aws_sts"] = probe(lambda: sts.get_caller_identity()["Arn"])
    account = sts.get_caller_identity()["Account"] if results["aws_sts"]["ok"] else None
    lake_bucket = f"gh-archive-lake-{account}"

    s3 = boto3.client("s3", region_name=REGION, config=config)
    results["aws_s3"] = probe(
        lambda: s3.head_bucket(Bucket=lake_bucket)["ResponseMetadata"]["HTTPStatusCode"]
    )

    glue = boto3.client("glue", region_name=REGION, config=config)
    results["aws_glue"] = probe(
        lambda: glue.get_table(DatabaseName=GLUE_DB, Name=GLUE_TABLE)["Table"]["Name"]
    )

    athena = boto3.client("athena", region_name=REGION, config=config)
    results["aws_athena"] = probe(
        lambda: run_athena_query(athena, f"s3://{lake_bucket}/athena-results/")
    )

    for name, url in INTERNET_URLS.items():
        results[f"internet_{name}"] = probe(lambda url=url: http_status(url))

    print("NETWORK_CHECK_RESULT " + json.dumps(results, ensure_ascii=False))
    bad = failed(results)
    if bad:
        raise RuntimeError(f"network check failed: {bad}")
    return results
