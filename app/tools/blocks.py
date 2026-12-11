"""채팅 화면 블록. 3단계 화면이 이 형태를 그린다.

- link:  {"type":"link","title","url","description"}
- table: {"type":"table","title","columns":[...],"rows":[[...]],"sql"?}
- image: {"type":"image","src","caption","link","linkLabel"}  src는 dev-agent 경로(로그인한 본인에게만 내보낸다)
- chart: {"type":"chart","kind":"line","title","unit","series":[{"name","style","points":[{"t","v"}]}],"link"}
         style은 "solid" 또는 "dashed". 점이 없는 구간도 선을 잇는다(사용자 결정).
"""
from __future__ import annotations

from typing import Any


def link(title: str, url: str, description: str = "") -> dict[str, Any]:
    return {"type": "link", "title": title, "url": url, "description": description}


def table(columns: list[str], rows: list[list[Any]], title: str = "", sql: str | None = None) -> dict[str, Any]:
    block = {"type": "table", "title": title, "columns": columns, "rows": rows}
    if sql:
        block["sql"] = sql  # 화면이 "어떻게 계산했나요"로 접어서 보여 준다. 틀린 답을 사람이 알아챌 수 있게
    return block


def image(src: str, caption: str = "", link: str | None = None, link_label: str = "") -> dict[str, Any]:
    return {"type": "image", "src": src, "caption": caption, "link": link, "linkLabel": link_label}


def line_chart(title: str, unit: str, series: list[dict[str, Any]], link_url: str | None = None) -> dict[str, Any]:
    return {"type": "chart", "kind": "line", "title": title, "unit": unit, "series": series, "link": link_url}


def series(name: str, points: list[dict[str, Any]], style: str = "solid") -> dict[str, Any]:
    return {"name": name, "style": style, "points": points}
