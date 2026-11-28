"""스파이크 #1~3: MWAA Serverless PythonOperator에서 부르는 함수 두 개.

- check_network: 워커에서 인터넷과 AWS API(STS, S3, Athena, Glue)에 닿는지 확인한다 (#2).
- dbt_build:     번들한 dbt-athena로 `dbt build`를 실행한다 (#1, #3).

dbt는 Airflow 작업 프로세스 안에서 import하지 않고 하위 프로세스로 실행한다.
MWAA Serverless는 사전 설치 패키지가 번들보다 우선인데, Airflow 3.0.6의 protobuf(4.x)가
dbt-core 1.12가 요구하는 protobuf(>=6)와 맞지 않기 때문이다.
하위 프로세스에 PYTHONPATH=dbt_lib 를 주면 번들이 site-packages보다 먼저 잡힌다.
번들에 없는 boto3/botocore는 사전 설치본(1.43.1)을 그대로 쓴다.
"""

import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

CODE_DIR = os.path.dirname(os.path.abspath(__file__))  # /usr/local/airflow/dags
LIB_DIR = os.path.join(CODE_DIR, "dbt_lib")
PROJECT_SRC = os.path.join(CODE_DIR, "gh_spike")
# 첫 실행에서 /tmp 쓰기가 거부됐다 (PermissionError). 쓸 수 있는 곳을 순서대로 찾는다.
WRITABLE_CANDIDATES = [
    os.environ.get("TMPDIR"),
    "/tmp",
    os.environ.get("AIRFLOW_HOME"),
    os.path.expanduser("~"),
    os.getcwd(),
    "/var/tmp",
    "/dev/shm",
]
REGION = os.environ.get("AWS_REGION", "us-east-1")
WORKGROUP = "gh-archive-spike"
GLUE_DB = "gh_archive_spike"


def _spike_bucket(account_id):
    return f"gh-archive-spike-{account_id}"


def _try(fn):
    start = time.time()
    try:
        value = fn()
        return {"ok": True, "seconds": round(time.time() - start, 2), "detail": value}
    except Exception as exc:  # noqa: BLE001 — 결과 기록이 목적이라 어떤 실패든 값으로 남긴다
        return {
            "ok": False,
            "seconds": round(time.time() - start, 2),
            "detail": f"{type(exc).__name__}: {exc}"[:300],
        }


def _writable_dirs():
    found = {}
    for path in WRITABLE_CANDIDATES:
        if not path or path in found:
            continue
        try:
            probe = tempfile.mkdtemp(prefix="spike_", dir=path)
            os.rmdir(probe)
            found[path] = True
        except OSError as exc:
            found[path] = f"{type(exc).__name__}: {exc.strerror}"
    return found


def _work_root():
    for path, ok in _writable_dirs().items():
        if ok is True:
            return path
    raise RuntimeError(f"no writable directory: {_writable_dirs()}")


def check_network():
    import boto3
    from botocore.config import Config

    cfg = Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 1})
    result = {"python": sys.version.split()[0], "executable": sys.executable}

    def http_get(url):
        req = urllib.request.Request(url, headers={"User-Agent": "gh-archive-spike"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status

    result["internet_pypi"] = _try(lambda: http_get("https://pypi.org/simple/"))
    result["internet_github"] = _try(lambda: http_get("https://github.com"))

    sts = boto3.client("sts", region_name=REGION, config=cfg)
    ident = _try(lambda: sts.get_caller_identity()["Arn"])
    result["aws_sts"] = ident

    account = None
    if ident["ok"]:
        account = boto3.client("sts", region_name=REGION).get_caller_identity()[
            "Account"
        ]
    if account:
        bucket = _spike_bucket(account)
        s3 = boto3.client("s3", region_name=REGION, config=cfg)
        result["aws_s3"] = _try(
            lambda: s3.head_bucket(Bucket=bucket)["ResponseMetadata"]["HTTPStatusCode"]
        )
    athena = boto3.client("athena", region_name=REGION, config=cfg)
    result["aws_athena"] = _try(
        lambda: athena.get_work_group(WorkGroup=WORKGROUP)["WorkGroup"]["State"]
    )
    glue = boto3.client("glue", region_name=REGION, config=cfg)
    result["aws_glue"] = _try(
        lambda: glue.get_database(Name=GLUE_DB)["Database"]["Name"]
    )

    # 사전 설치본 버전을 남긴다 (번들과 충돌하는지 판단용)
    versions = {}
    for dist in ("protobuf", "pydantic", "jinja2", "boto3"):
        try:
            versions[dist] = importlib.metadata.version(dist)
        except importlib.metadata.PackageNotFoundError:
            versions[dist] = "not installed"
    result["preinstalled_versions"] = versions

    result["writable_dirs"] = _writable_dirs()

    print("SPIKE_NETWORK_RESULT " + json.dumps(result, ensure_ascii=False))
    return result


DBT_ENTRY = (
    "import sys\n"
    "from dbt.cli.main import dbtRunner\n"
    "import google.protobuf, dbt.version\n"
    "print('dbt-core', dbt.version.__version__, 'protobuf', google.protobuf.__version__, flush=True)\n"
    "res = dbtRunner().invoke(sys.argv[1:])\n"
    "sys.exit(0 if res.success else 1)\n"
)


def dbt_build():
    import boto3

    start = time.time()
    # 쓸 수 있는 곳이 코드 폴더(/usr/local/airflow/dags)일 수 있으므로 원본 gh_spike/와
    # 겹치지 않게 별도 하위 폴더를 쓴다 (2차 실행에서 원본 위치와 같아지는 문제가 있었다).
    root = os.path.join(_work_root(), "spike_work")
    work_dir = os.path.join(root, "gh_spike")
    print(f"SPIKE_WORK_DIR {work_dir}")
    if os.path.abspath(work_dir) == os.path.abspath(PROJECT_SRC):
        raise RuntimeError(f"work dir must differ from project source: {work_dir}")
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(root)
    # dags 폴더는 읽기 전용일 수 있으니 쓸 수 있는 곳으로 복사
    shutil.copytree(PROJECT_SRC, work_dir)

    account = boto3.client("sts", region_name=REGION).get_caller_identity()["Account"]
    env = os.environ.copy()
    env["PYTHONPATH"] = LIB_DIR + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    env.update(
        {
            "SPIKE_BUCKET": _spike_bucket(account),
            "AWS_REGION": REGION,
            "DBT_PROFILES_DIR": work_dir,
            "DBT_TARGET_PATH": os.path.join(root, "dbt_target"),
            "DBT_LOG_PATH": os.path.join(root, "dbt_logs"),
            "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
            "DBT_PARTIAL_PARSE": "false",
            "TMPDIR": root,
        }
    )
    cmd = [sys.executable, "-c", DBT_ENTRY, "build", "--project-dir", work_dir]
    proc = subprocess.Popen(
        cmd,
        env=env,
        cwd=work_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    for line in proc.stdout:
        print(line, end="")
    rc = proc.wait()
    result = {"returncode": rc, "seconds": round(time.time() - start, 1)}
    print("SPIKE_DBT_RESULT " + json.dumps(result))
    if rc != 0:
        raise RuntimeError(f"dbt build failed: {result}")
    return result
