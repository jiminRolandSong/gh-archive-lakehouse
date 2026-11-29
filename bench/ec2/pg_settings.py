"""측정용 EC2의 PostgreSQL 서버 설정을 바꾼다 (ADR-028 결정 1).

- apply: bench/config/postgres.toml [settings] 값을 ALTER SYSTEM으로 쓰고 서비스를 재시작한다 (tuned)
- reset: ALTER SYSTEM RESET ALL로 기본값으로 돌리고 재시작한다 (기본값 Q1 기록용, 끝나면 apply로 되돌린다)
재시작 뒤 서버가 보고하는 값(current_setting)을 출력한다. 측정용 EC2에서만 쓴다 (sudo 필요).

사용법 (EC2):
    python bench/ec2/pg_settings.py apply
    python bench/ec2/pg_settings.py reset
"""

import argparse
import subprocess
import time
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = REPO_ROOT / "bench" / "config" / "postgres.toml"


def restart(service: str) -> None:
    subprocess.run(["sudo", "-n", "systemctl", "restart", service], check=True)


def connect_when_ready():
    import psycopg

    for _ in range(60):
        try:
            return psycopg.connect(autocommit=True)
        except psycopg.OperationalError:
            time.sleep(1)
    raise RuntimeError("PostgreSQL에 접속하지 못함")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["apply", "reset"])
    args = parser.parse_args()
    config = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    from psycopg import sql

    with connect_when_ready() as conn:
        if args.action == "apply":
            for name, value in config["settings"].items():
                conn.execute(
                    sql.SQL("alter system set {} = {}").format(
                        sql.Identifier(name), sql.Literal(value)
                    )
                )
        else:
            conn.execute("alter system reset all")
    restart(config["service"])

    with connect_when_ready() as conn:
        for name, expected in config["settings"].items():
            actual = conn.execute("select current_setting(%s)", [name]).fetchone()[0]
            mark = (
                ""
                if args.action == "reset" or actual == expected
                else "  ← 기대와 다름"
            )
            print(f"{name} = {actual}{mark}")


if __name__ == "__main__":
    main()
