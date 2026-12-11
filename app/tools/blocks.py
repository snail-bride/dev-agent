"""채팅 화면 블록. 3단계 화면이 이 형태를 그린다.

- link:  {"type":"link","title","url","description"}
- table: {"type":"table","title","columns":[...],"rows":[[...]]}
- chart: {"type":"chart","kind":"line","title","unit","series":[{"name","style","points":[{"t","v"}]}],"link"}
         style은 "solid" 또는 "dashed". 점이 없는 구간도 선을 잇는다(사용자 결정).
"""
from __future__ import annotations

from typing import Any


def link(title: str, url: str, description: str = "") -> dict[str, Any]:
    return {"type": "link", "title": title, "url": url, "description": description}


def table(columns: list[str], rows: list[list[Any]], title: str = "") -> dict[str, Any]:
    return {"type": "table", "title": title, "columns": columns, "rows": rows}


def line_chart(title: str, unit: str, series: list[dict[str, Any]], link_url: str | None = None) -> dict[str, Any]:
    return {"type": "chart", "kind": "line", "title": title, "unit": unit, "series": series, "link": link_url}


def series(name: str, points: list[dict[str, Any]], style: str = "solid") -> dict[str, Any]:
    return {"name": name, "style": style, "points": points}
