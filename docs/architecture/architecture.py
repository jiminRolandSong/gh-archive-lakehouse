"""README의 아키텍처 구성도를 그린다 (Python 라이브러리 Diagrams, AWS 아이콘).

영어판 architecture.png와 한국어판 architecture.ko.png를 이 파일 옆에 만든다.
구성이 바뀌면 이 파일을 고치고 다시 실행한 뒤 PNG도 함께 커밋한다.

    apt-get install graphviz fonts-nanum
    pip install diagrams==0.26.0
    python docs/architecture/architecture.py

휴대폰에서도 글자가 읽히도록 폭을 좁게 유지한다.
"""

from pathlib import Path

from diagrams import Cluster, Diagram, Edge, Node
from diagrams.aws.analytics import Athena
from diagrams.aws.compute import Lambda
from diagrams.aws.integration import EventbridgeScheduler
from diagrams.aws.management import AmazonManagedWorkflowsApacheAirflow
from diagrams.aws.storage import S3
from diagrams.onprem.database import Duckdb, PostgreSQL
from diagrams.onprem.vcs import Github

HERE = Path(__file__).parent
FONT = "NanumGothic"

TEXT = {
    "en": {
        "file": "architecture",
        "source": "GH Archive\nhourly JSON",
        "schedule": "EventBridge\nhourly",
        "workflow": "MWAA\nServerless",
        "daily": " daily",
        "tables": "Iceberg tables (dbt + Athena)",
        "bronze": "bronze\nraw JSON",
        "silver": "silver\ntyped columns",
        "gold": "gold\n4 marts",
        "insights": "Claude API\ndaily insights",
        "exports": "S3 exports\nJSON",
        "dashboard": "Streamlit\ndashboard",
        "bench": "Benchmark",
        "copy": " copied once",
        "frozen": "frozen tables\nper scale",
    },
    "ko": {
        "file": "architecture.ko",
        "source": "GH Archive\n시간별 JSON",
        "schedule": "EventBridge\n매시",
        "workflow": "MWAA\nServerless",
        "daily": " 매일",
        "tables": "Iceberg 테이블 (dbt + Athena)",
        "bronze": "bronze\n원본 JSON",
        "silver": "silver\n타입 칸",
        "gold": "gold\n마트 4개",
        "insights": "Claude API\n매일 인사이트",
        "exports": "S3 exports\nJSON",
        "dashboard": "Streamlit\n대시보드",
        "bench": "벤치마크",
        "copy": " 한 번 복사",
        "frozen": "동결 테이블\n규모별",
    },
}

GRAPH = {
    "fontname": FONT,
    "pad": "0.15",
    "nodesep": "0.65",
    "ranksep": "0.45",
    "dpi": "160",
    "bgcolor": "white",
    "compound": "true",  # 화살표가 묶음 테두리에서 끝날 수 있게 한다 (lhead)
}
NODE = {"fontname": FONT, "fontsize": "20", "width": "0.95"}
CLUSTER = {"fontname": FONT, "fontsize": "20", "margin": "24"}
LABEL = {"fontname": FONT, "fontsize": "19"}  # 화살표 글자
ONE_LINE = {"height": "1.3"}  # 아이콘 + 글자 한 줄
TWO_LINES = {"height": "1.65"}  # 아이콘 + 글자 두 줄


def box(label: str) -> Node:
    """Diagrams에 아이콘이 없는 서비스는 글자 상자로 그린다."""
    return Node(label, width="1.8", height="0.8", labelloc="c")


def draw(text: dict[str, str]) -> None:
    with Diagram(
        filename=str(HERE / text["file"]),
        direction="TB",
        show=False,
        graph_attr=GRAPH,
        node_attr=NODE,
    ):
        source = Github(text["source"], **TWO_LINES)
        schedule = EventbridgeScheduler(text["schedule"], **TWO_LINES)
        ingest = Lambda("Lambda", **ONE_LINE)
        raw = S3("S3 raw", **ONE_LINE)
        workflow = AmazonManagedWorkflowsApacheAirflow(text["workflow"], **TWO_LINES)

        with Cluster(text["tables"], graph_attr=CLUSTER | {"labeljust": "r"}) as tables:
            bronze = S3(text["bronze"], nodeid="bronze", **TWO_LINES)
            silver = S3(text["silver"], nodeid="silver", **TWO_LINES)
            gold = S3(text["gold"], nodeid="gold", **TWO_LINES)
            tables.dot.body.append("{rank=same; bronze; silver; gold}\n")

        with Cluster(text["bench"], graph_attr=CLUSTER | {"labeljust": "l"}):
            frozen = S3(text["frozen"], **TWO_LINES)
            engines = [
                Duckdb("DuckDB", **ONE_LINE),
                Athena("Athena", **ONE_LINE),
                PostgreSQL("PostgreSQL", **ONE_LINE),
            ]

        insights = box(text["insights"])
        exports = S3(text["exports"], **TWO_LINES)
        dashboard = box(text["dashboard"])

        [source, schedule] >> ingest >> raw >> bronze >> silver >> gold
        run = Edge(label=text["daily"], style="dashed", lhead=tables.name, **LABEL)
        workflow >> run >> gold
        gold >> insights >> exports
        gold >> Edge(weight="5") >> exports >> dashboard
        copy = Edge(label=text["copy"], style="dashed", tailport="s", **LABEL)
        silver >> copy >> frozen
        frozen >> Edge(tailport="s") >> engines


if __name__ == "__main__":
    for text in TEXT.values():
        draw(text)
