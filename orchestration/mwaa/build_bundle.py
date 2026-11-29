"""매일 작업 코드 zip을 만든다 (ADR-024). Windows·Linux 모두 표준 라이브러리 + pip만 쓴다.

    python orchestration/mwaa/build_bundle.py

결과: orchestration/mwaa/dist/mwaa_code.zip
zip 루트:
    pipeline.py      PythonOperator가 부르는 함수 (daily.yaml)
    insights_generator.py  인사이트 (저장소 insights/insights_generator.py)
    .airflowignore   Airflow가 dbt_lib·dbt_project 안의 .py를 DAG로 읽지 않게 한다
    dbt_lib/         dbt-core + dbt-athena (Python 3.12, Linux x86_64 휠)
    dbt_project/     저장소의 dbt 프로젝트 + profiles.yml + dbt_utils

스파이크(bench/spike/mwaa/build.sh)와 같은 방식이다. 크기를 줄이려고 빼는 것:
    - dbt-core-experimental-parser (145MB): --v2-parser 플래그를 쓸 때만 쓰는 바이너리
    - *-stubs: 타입 힌트 전용 (mypy_boto3_* 는 dbt-athena가 실행 중 import하므로 남긴다)
    - boto3/botocore/s3transfer/pyyaml: 워커의 사전 설치본이 우선이라 넣어도 쓰이지 않는다
"""

import hashlib
import io
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BUILD = HERE / "build"
STAGE = BUILD / "stage"
DIST = HERE / "dist"
ZIP_PATH = DIST / "mwaa_code.zip"

DBT_UTILS_VERSION = "1.3.0"
DBT_UTILS_URL = (
    "https://codeload.github.com/dbt-labs/dbt-utils/tar.gz/refs/tags/"
    f"{DBT_UTILS_VERSION}"
)
UNCOMPRESSED_LIMIT_MB = 250  # MWAA Serverless 코드 패키지 한도

# dbt 프로젝트에서 zip에 넣는 것 (저장소 루트 기준)
PROJECT_FILES = ["dbt_project.yml", "packages.yml", "package-lock.yml"]
PROJECT_DIRS = ["models", "macros"]

TRIM_PATTERNS = [
    "bin",
    "dbt_core_experimental_parser*",
    "*-stubs",
    "*_stubs-*",
    "boto3",
    "boto3-*",
    "botocore",
    "botocore-*",
    "s3transfer",
    "s3transfer-*",
    "yaml",
    "_yaml",
    "PyYAML-*",
    "pyyaml-*",
]
AIRFLOWIGNORE = "dbt_lib/\ndbt_project/\n"


def dbt_requirements() -> list[str]:
    """requirements-dbt.txt의 고정 버전을 그대로 쓴다 (노트북과 같은 버전)."""
    lines = (REPO / "requirements-dbt.txt").read_text(encoding="utf-8").splitlines()
    reqs = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    if not all("==" in req for req in reqs):
        raise SystemExit(f"requirements-dbt.txt must pin versions: {reqs}")
    return reqs


def install_dbt(lib_dir: Path) -> None:
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--quiet",
        "--target",
        str(lib_dir),
        "--platform",
        "manylinux2014_x86_64",
        "--platform",
        "manylinux_2_28_x86_64",
        "--python-version",
        "3.12",
        "--implementation",
        "cp",
        "--only-binary=:all:",
        *dbt_requirements(),
    ]
    subprocess.run(cmd, check=True)


def trim(lib_dir: Path) -> None:
    for pattern in TRIM_PATTERNS:
        for path in lib_dir.glob(pattern):
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
    for cache in list(lib_dir.rglob("__pycache__")):
        shutil.rmtree(cache, ignore_errors=True)


def copy_project(project_dir: Path) -> None:
    project_dir.mkdir(parents=True)
    for name in PROJECT_FILES:
        shutil.copy2(REPO / name, project_dir / name)
    for name in PROJECT_DIRS:
        shutil.copytree(
            REPO / name,
            project_dir / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    # 템플릿이 버킷 이름을 env_var('LAKE_BUCKET')로 받는다. pipeline.py가 넣어 준다.
    shutil.copy2(REPO / "profiles.yml.template", project_dir / "profiles.yml")


def add_dbt_utils(project_dir: Path) -> None:
    """dbt_utils를 dbt_packages/dbt_utils에 넣는다.

    저장소에서 `dbt deps`를 이미 했으면(packages.yml이 1.3.0으로 고정) 그 폴더를 복사하고,
    없으면 GitHub 태그 tarball을 받는다.
    """
    target = project_dir / "dbt_packages" / "dbt_utils"
    local = REPO / "dbt_packages" / "dbt_utils"
    if (local / "dbt_project.yml").exists():
        shutil.copytree(
            local,
            target,
            ignore=shutil.ignore_patterns(
                "integration_tests", "docs", ".github", ".git", "__pycache__"
            ),
        )
        return
    with urllib.request.urlopen(DBT_UTILS_URL, timeout=60) as response:
        data = response.read()
    prefix = f"dbt-utils-{DBT_UTILS_VERSION}/"
    skip = ("integration_tests/", "docs/", ".github/")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.name.startswith(prefix) or not member.isfile():
                continue
            relative = member.name[len(prefix) :]
            if not relative or relative.startswith(skip) or ".." in relative:
                continue
            out = target / relative
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(tar.extractfile(member).read())
    if not (target / "dbt_project.yml").exists():
        raise SystemExit("dbt_utils download looks wrong: dbt_project.yml missing")


def write_zip(stage: Path, zip_path: Path) -> int:
    total = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(stage.rglob("*")):
            if path.is_dir() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            total += path.stat().st_size
            zf.write(path, path.relative_to(stage).as_posix())
    return total


def main() -> None:
    shutil.rmtree(BUILD, ignore_errors=True)
    DIST.mkdir(exist_ok=True)
    ZIP_PATH.unlink(missing_ok=True)
    lib_dir = STAGE / "dbt_lib"
    project_dir = STAGE / "dbt_project"

    print("1/4 dbt 라이브러리 (Linux x86_64, Python 3.12)")
    install_dbt(lib_dir)
    trim(lib_dir)
    print("2/4 dbt 프로젝트")
    copy_project(project_dir)
    print(f"3/4 dbt_utils {DBT_UTILS_VERSION} (dbt_packages/ 또는 GitHub)")
    add_dbt_utils(project_dir)
    shutil.copy2(HERE / "pipeline.py", STAGE / "pipeline.py")
    shutil.copy2(
        REPO / "insights" / "insights_generator.py", STAGE / "insights_generator.py"
    )
    (STAGE / ".airflowignore").write_text(AIRFLOWIGNORE, encoding="utf-8")

    print("4/4 zip")
    total = write_zip(STAGE, ZIP_PATH)
    total_mb = total / 1e6
    digest = hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()
    print(f"uncompressed: {total_mb:.0f} MB (limit {UNCOMPRESSED_LIMIT_MB})")
    print(f"zip:          {ZIP_PATH.stat().st_size / 1e6:.0f} MB  {ZIP_PATH}")
    print(f"sha256:       {digest}")
    if total_mb > UNCOMPRESSED_LIMIT_MB:
        raise SystemExit("code package is over the size limit")


if __name__ == "__main__":
    main()
