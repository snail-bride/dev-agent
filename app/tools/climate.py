"""climate 도구: room-climate 온습도. 스펙: docs/vision-agent-plan.md "room-climate 에이전트 API".

집 공용 데이터라 X-Agent-User를 보내지 않는다.
- now, summary: 값이 작고 해석(결로, 환기)이 필요해서 요약값을 모델에 준다. 화면에는 표로도 보여 준다.
- series: 점은 모델에 주지 않고 차트 블록으로만 보낸다. 온도와 습도는 단위가 달라 차트를 나눈다.
"""
from __future__ import annotations

from typing import Any

from app.agent.tools import Tool, ToolContext, ToolResult
from app.tools import blocks
from app.tools.app_client import AppClient, AppError

RANGES = ["30m", "1h", "3h", "6h", "24h", "7d", "30d"]


def _now_result(body: dict) -> ToolResult:
    rooms = body.get("rooms") or {}
    rows = [[name, c.get("temperature"), c.get("humidity"), c.get("dewPoint")] for name, c in rooms.items()]
    if body.get("outdoor"):
        o = body["outdoor"]
        rows.append(["바깥", o.get("temperature"), o.get("humidity"), o.get("dewPoint")])
    for_llm = {k: v for k, v in body.items() if k != "viewUrl"}
    return ToolResult(for_llm=for_llm, blocks=[
        blocks.table(["방", "온도(°C)", "습도(%)", "이슬점(°C)"], rows, title="지금 온습도"),
        blocks.link("온습도 화면", body["viewUrl"]),
    ])


def _summary_result(body: dict) -> ToolResult:
    def row(name: str, s: dict) -> list[Any]:
        t, h = s.get("temperature") or {}, s.get("humidity") or {}
        return [name, t.get("min"), t.get("max"), t.get("avg"), h.get("min"), h.get("max"), h.get("avg")]

    rows = [row(name, s) for name, s in (body.get("rooms") or {}).items()]
    if body.get("outdoor"):
        rows.append(row("바깥", body["outdoor"]))
    for_llm = {k: v for k, v in body.items() if k != "viewUrl"}
    return ToolResult(for_llm=for_llm, blocks=[
        blocks.table(["방", "최저°C", "최고°C", "평균°C", "최저%", "최고%", "평균%"], rows, title="기간 요약"),
        blocks.link("온습도 화면", body["viewUrl"]),
    ])


def _series_result(body: dict) -> ToolResult:
    sensors = body.get("sensors") or []
    outdoor = body.get("outdoor") or []
    url = body.get("viewUrl")

    def chart(title: str, unit: str, key: str) -> dict:
        lines = [blocks.series(s.get("name"), [{"t": p["t"], "v": p.get(key)} for p in s.get("points") or []])
                 for s in sensors]
        if outdoor:
            lines.append(blocks.series("바깥", [{"t": p["t"], "v": p.get(key)} for p in outdoor], style="dashed"))
        return blocks.line_chart(title, unit, lines, url)

    empty = [s.get("name") for s in sensors if not s.get("points")]
    reply = "온습도 추이를 차트로 보여 드릴게요."
    if empty:
        reply += f" {', '.join(empty)}은(는) 이 기간에 값이 없어요."
    return ToolResult(
        reply=reply,
        for_llm={
            "from": body.get("from"), "to": body.get("to"), "bucket": body.get("bucket"),
            "rooms": [s.get("name") for s in sensors],
            "roomsWithoutData": empty,  # 화면은 "이 기간에 값이 없어요"로 보여 준다
        },
        blocks=[chart("온도", "°C", "temp"), chart("습도", "%", "humidity")],
    )


def make_climate_tool(client: AppClient) -> Tool:
    async def run(args: dict, ctx: ToolContext) -> ToolResult:
        kind = args.get("kind", "now")
        try:
            if kind == "now":
                return _now_result(await client.request("GET", "/api/agent/now"))
            if kind == "summary":
                hours = max(1, min(720, int(args.get("hours", 24))))
                return _summary_result(await client.request("GET", "/api/agent/summary", params={"hours": hours}))
            if kind == "series":
                params: dict[str, Any] = {}
                if args.get("from"):
                    params["from"] = args["from"]
                    if args.get("to"):
                        params["to"] = args["to"]
                else:
                    params["r"] = args.get("range", "24h")
                if args.get("rooms"):
                    params["sensors"] = ",".join(args["rooms"])
                return _series_result(await client.request("GET", "/api/agent/series", params=params))
        except AppError as e:
            return ToolResult(for_llm={"error": e.message})
        return ToolResult(for_llm={"error": f"kind는 now, summary, series 중 하나여야 해요: {kind}"})

    return Tool(
        name="climate",
        label="온습도 조회",
        description="집 방(센서를 둔 곳 전부)과 바깥의 온도, 습도를 조회한다. "
                    "방 이름은 센서 위치에 따라 바뀌므로, 사용자가 방을 콕 집지 않으면 rooms를 빼서 전부 보여 준다. "
                    "kind=now: 지금 값, 이슬점, 환기 판단, 결로 여유. "
                    "kind=summary: 최근 hours시간의 최저·최고·평균. "
                    "kind=series: 기간 추이를 차트로 보여 준다(어제, 이번 주처럼 추이를 물을 때).",
        parameters={
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["now", "summary", "series"]},
                "hours": {"type": "integer", "description": "summary 기간(시간), 1~720"},
                "range": {"type": "string", "enum": RANGES, "description": "series 기간(지금까지)"},
                "from": {"type": "string", "description": "series 시작. YYYY-MM-DD(KST) 또는 RFC 3339. range보다 우선"},
                "to": {"type": "string", "description": "series 끝(포함). 빼면 지금까지"},
                "rooms": {"type": "array", "items": {"type": "string"}, "description": "방 이름. 빼면 전부"},
            },
            "required": ["kind"],
        },
        run=run,
    )
