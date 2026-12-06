"""6단계 엔진 비교 리포트의 마크다운 조각 (engine_report.py가 쓴다, CLAUDE.md §5-8).

표마다 함수 하나: 주 엔진 비교, Snowflake 기준값(이전 구조), 두 실행 비교(PG 기본값·S3), 조건, PG 적재·인덱스.
계산은 engine_calc.py, 이 파일은 계산 결과를 마크다운 줄로 바꾸기만 한다.
engine_report.py가 300줄을 넘어 나눴다 (CLAUDE.md §4).
"""

from engine_calc import MAIN_RUNS, SNOWFLAKE_RUN, network_share
from layout_calc import cell


def cell_text(c: dict | None) -> str:
    if c is None:
        return "-"
    text = f"{c['median']:.3f} ({c['min']:.3f}~{c['max']:.3f}) · ${c['cost_usd']:.6f}"
    if "bytes_scanned" in c:
        text += f" · {c['bytes_scanned'] / 1e6:,.1f}MB"
    if c.get("marks"):
        text += f" **{', '.join(c['marks'])}**"
    return text


def main_section(lines: list[dict]) -> list[str]:
    out = [
        "## 엔진 비교 (silver_day, 초 중앙값 (최소~최대) · 쿼리당 비용 · Athena 스캔)",
        "",
    ]
    if not lines:
        return out + ["(측정 없음)", ""]
    for scale in sorted(
        {line["scale"] for line in lines}, key=["XS", "S", "M", "L"].index
    ):
        for mode in ["cold", "warm"]:
            picked = [
                line
                for line in lines
                if line["scale"] == scale and line["mode"] == mode
            ]
            if not picked:
                continue
            out += [f"### {scale} · {mode}", ""]
            out.append(
                "| 쿼리 | " + " | ".join(f"`{n}`" for n in MAIN_RUNS) + " | 가장 빠름 |"
            )
            out.append("|---" * (len(MAIN_RUNS) + 2) + "|")
            for line in picked:
                cells = " | ".join(cell_text(line["cells"].get(n)) for n in MAIN_RUNS)
                fastest = f"`{line['fastest']}`"
                if line.get("fastest_note"):
                    fastest += f" · {line['fastest_note']}"
                out.append(f"| {line['query']} | {cells} | {fastest} |")
            out += ["", f"![{scale}](phase6_{scale}.png)" if mode == "warm" else "", ""]
    return out


def snowflake_section(runs: dict) -> list[str]:
    out = [
        "## 이전 구조: Snowflake 네이티브 기준값 (엔진 비교 표와 따로, CLAUDE.md §5-13)",
        "",
    ]
    snow = runs.get((SNOWFLAKE_RUN, "M"), [])
    if not snow:
        return out + ["(기록 없음)", ""]
    out += [
        f"보관 결과 `{snow[0]['run_id']}` ({snow[0].get('hardware', '')}). 2026-11-29 제거, 다시 잴 수 없음 (ADR-027).",
        "",
        "| 쿼리 | 모드 | 초 중앙값 (최소~최대) · 비용 · 스캔 |",
        "|---|---|---|",
    ]
    for query in sorted({r["query"] for r in snow}):
        for mode in ["cold", "warm"]:
            c = cell(snow, query, mode)
            if c:
                out.append(f"| {query} | {mode} | {cell_text(c)} |")
    return out + [""]


def pair_section(title: str, lines: list[dict], with_network: bool) -> list[str]:
    out = [f"## {title}", ""]
    if not lines:
        return out + ["(측정 없음)", ""]
    extra = " | 네트워크 몫 |" if with_network else " |"
    out += [
        "| 기준 | 비교 | 규모 | 쿼리 | 모드 | 기준 초 | 비교 초 | 비교/기준 | 판정"
        + extra,
        "|---" * (10 if with_network else 9) + "|",
    ]
    for line in lines:
        row = (
            f"| `{line['base_run']}` | `{line['other_run']}` | {line['scale']} | {line['query']} | {line['mode']} "
            f"| {line['base']['median']:.3f} | {line['other']['median']:.3f} | {line['ratio']:.2f}× "
            f"| {line['verdict'].replace('변형이', '비교가')}"
        )
        if with_network:
            share = network_share(line["base"]["median"], line["other"]["median"])
            row += f" | {'-' if share is None else f'{share:.0%}'}"
        out.append(row + " |")
    return out + [""]


def conditions_section(rows: list[dict]) -> list[str]:
    out = ["## 조건 (엔진마다 실행 위치·과금 방식이 다르다, 설계 §0)", ""]
    out += [
        "| 실행 | 엔진 버전 | 하드웨어 | 데이터 위치 | 비용 기준 |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        out.append(
            f"| `{r['run']}` | {r['engine_version']} | {r['hardware']} | {r['data_location']} | {r['cost_basis']} |"
        )
    return out + [""]


def pg_load_section(records: list[dict], explain_files: list[str]) -> list[str]:
    out = ["## PostgreSQL 적재·인덱스 (CLAUDE.md §5-12)", ""]
    if records:
        out += [
            "| 규모 | PG 레이아웃 | 단계 | 대상 | 행 | 시간 (초) | 크기 (바이트) |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in records:
            if r["step"] == "load":
                seconds = (
                    r["export_csv_seconds"]
                    + r["copy_seconds"]
                    + r["vacuum_analyze_seconds"]
                )
                detail = (
                    r["table"],
                    f"{r['rows']:,}",
                    f"{seconds:.1f} (CSV {r['export_csv_seconds']:.1f} + COPY {r['copy_seconds']:.1f} + VACUUM {r['vacuum_analyze_seconds']:.1f})",
                    f"{r['table_bytes']:,}",
                )
            else:
                detail = (
                    r["index"],
                    "",
                    f"{r['create_seconds']:.1f}",
                    f"{r['index_bytes']:,}",
                )
            out.append(
                f"| {r['scale']} | {r['pg_layout']} | {r['step']} | "
                + " | ".join(detail)
                + " |"
            )
    else:
        out.append("(기록 없음)")
    out += [
        "",
        "PG 실행 계획 (EXPLAIN ANALYZE, BUFFERS, SETTINGS): "
        + (", ".join(f"`{f}`" for f in explain_files) or "(없음)"),
        "",
    ]
    return out
