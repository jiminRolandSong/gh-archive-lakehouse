"""매일 작업 코드 zip 빌드(orchestration/mwaa/build_bundle.py)의 순수 함수 테스트 (pip·네트워크 없음)."""

import zipfile

import build_bundle


def test_dbt_requirements_are_pinned():
    reqs = build_bundle.dbt_requirements()
    names = {req.split("==")[0] for req in reqs}
    assert {"dbt-core", "dbt-athena"} <= names


def test_trim_removes_preinstalled_and_large_extras(tmp_path):
    for name in [
        "bin",
        "boto3",
        "botocore-1.0.dist-info",
        "boto3-stubs",
        "yaml",
        "dbt",
        "mypy_boto3_s3",
    ]:
        (tmp_path / name).mkdir()
    (tmp_path / "dbt" / "__pycache__").mkdir()
    build_bundle.trim(tmp_path)
    left = sorted(p.name for p in tmp_path.iterdir())
    # mypy_boto3_* 는 dbt-athena가 실행 중 import하므로 남는다
    assert left == ["dbt", "mypy_boto3_s3"]
    assert not (tmp_path / "dbt" / "__pycache__").exists()


def test_zip_has_posix_paths_and_no_bytecode(tmp_path):
    stage = tmp_path / "stage"
    (stage / "dbt_project" / "models").mkdir(parents=True)
    (stage / "pipeline.py").write_text("x = 1\n")
    (stage / "dbt_project" / "models" / "a.sql").write_text("select 1\n")
    (stage / "dbt_project" / "__pycache__").mkdir()
    (stage / "dbt_project" / "__pycache__" / "c.pyc").write_bytes(b"\0")
    zip_path = tmp_path / "out.zip"
    build_bundle.write_zip(stage, zip_path)
    assert sorted(zipfile.ZipFile(zip_path).namelist()) == [
        "dbt_project/models/a.sql",
        "pipeline.py",
    ]
