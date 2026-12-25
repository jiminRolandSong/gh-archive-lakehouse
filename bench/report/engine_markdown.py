"""6단계 엔진 비교 리포트의 마크다운 조각 (engine_report.py가 쓴다, CLAUDE.md §5-8).

표마다 함수 하나: 주 엔진 비교, Snowflake 기준값(이전 구조), 두 실행 비교(PG 기본값·S3), 조건, PG 적재·인덱스, 손익분기.
계산은 engine_calc.py, 이 파일은 계산 결과를 마크다운 줄로 바꾸기만 한다.
engine_report.py가 300줄을 넘어 나눴다 (CLAUDE.md §4).
"""

from engine_calc import MAIN_RUNS, SNOWFLAKE_RUN, ec2_fixed_hourly, network_share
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


def line_cell_text(line: dict, name: str) -> str:
    """엔진 비교 한 칸. 실행 제한을 넘은 칸은 시간 대신 "10분 초과" (ADR-033 결정 8)."""
    over = line["over_limit"].get(name)
    if over is None:
        return cell_text(line["cells"].get(name))
    text = f"{over['limit_seconds'] // 60}분 초과"
    if over["marks"]:
        text += f" **{', '.join(over['marks'])}**"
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
                cells = " | ".join(line_cell_text(line, n) for n in MAIN_RUNS)
                fastest = f"`{line['fastest']}`"
                if line.get("fastest_note"):
                    fastest += f" · {line['fastest_note']}"
                out.append(f"| {line['query']} | {cells} | {fastest} |")
            image = (
                f"phase6_{scale}.png" if mode == "warm" else f"phase6_{scale}_cold.png"
            )
            out += ["", f"![{scale} {mode}]({image})", ""]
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


def breakeven_section(lines: list[dict], assumptions: dict) -> list[str]:
    hourly = ec2_fixed_hourly(assumptions)
    out = [
        "## 손익분기: 계속 켜 둔 EC2 vs Athena (웜, 쿼리 하나만 반복한다고 볼 때)",
        "",
        f"- EC2 고정 비용 = 인스턴스 ${assumptions['ec2_hourly_usd']}/시간 + gp3 {assumptions['ebs_gb']}GB "
        f"(${assumptions['ebs_gb_month_usd']}/GB·월) = **${hourly:.4f}/시간, 월 ${hourly * assumptions['hours_per_month']:.0f}** "
        f"(On-Demand, 할인 없음, {assumptions['price_checked']} 조회, `bench/config/breakeven.toml`)",
        "- 손익분기 = EC2 시간당 고정 비용 / Athena 쿼리당 비용. 한 시간에 이보다 많이 돌리면 EC2가 싸다.",
        "- 처리 한도 = 3600초 / 그 엔진의 웜 중앙값 (한 번에 하나씩. 동시 실행은 재지 않았다). "
        "**닿음** = 처리 한도가 손익분기 이상이라 EC2 한 대로 손익분기를 넘길 수 있다.",
        "- 불안정 표시는 처리 한도(실행 시간)에만 걸린다. Athena 쿼리당 비용은 스캔 바이트로 정해져 회차마다 같다.",
        "- 빠진 것: S3 저장 비용(두 방식 모두 같음), 사본을 받는 시간, EC2 운영 인력, Athena 동시 실행 한도.",
        "",
    ]
    if not lines:
        return out + ["(측정 없음)", ""]
    out += [
        "| 규모 | 쿼리 | EC2 엔진 | Athena 쿼리당 | 손익분기 (쿼리/시간) | 하루로 | 처리 한도 (쿼리/시간) | 닿음 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for line in lines:
        marks = f" **{', '.join(line['marks'])}**" if line["marks"] else ""
        out.append(
            f"| {line['scale']} | {line['query']} | `{line['run']}` | ${line['athena_cost_usd']:.6f} "
            f"| {line['breakeven_per_hour']:,.0f} | {line['breakeven_per_hour'] * 24:,.0f} "
            f"| {line['capacity_per_hour']:,.0f} | {'예' if line['reachable'] else '아니오'}{marks} |"
        )
    return out + [""]
