"""채팅 명령어(/로 시작). LLM을 부르지 않고 도구를 바로 실행한다(2026-12-11 사용자 결정).

정해진 작업은 명령어로, 정할 수 없는 질문만 LLM으로 보낸다. 무료 등급 하루 호출 수를 쓰지 않고,
영수증 조회는 우리가 쓴 SQL을 실행하므로 LLM이 만든 SQL의 위험과 틀린 답 문제가 없다.
화면의 버튼은 이 명령어를 대신 보내 줄 뿐이라 두 경로가 늘 똑같이 동작한다.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.agent.tools import ToolContext, ToolRegistry, ToolResult


@dataclass(frozen=True)
class Command:
    names: tuple[str, ...]       # 첫 이름이 대표, 나머지는 별칭
    usage: str
    description: str
    run: Callable[[list[str], ToolContext, ToolRegistry], Awaitable[ToolResult]]


# ---- /조회: 정해 둔 영수증 조회 ----------------------------------------------
# current_date는 DB 시간대 기준이다. 자정 무렵 몇 시간은 한국 날짜와 하루 어긋날 수 있다.
THIS_MONTH = "date >= date_trunc('month', current_date)"
RECEIPT_PRESETS: dict[str, tuple[str, str]] = {
    "이번달": ("이번 달 합계",
              f'SELECT count(*) AS "영수증", sum(total) AS "합계" FROM my_receipts WHERE {THIS_MONTH}'),
    "가게별": ("이번 달 가게별 합계",
              f'SELECT store AS "가게", count(*) AS "횟수", sum(total) AS "합계" FROM my_receipts '
              f'WHERE {THIS_MONTH} GROUP BY store ORDER BY 3 DESC'),
    "월별": ("최근 3개월 월별 합계",
            'SELECT to_char(date_trunc(\'month\', date), \'YYYY-MM\') AS "월", count(*) AS "영수증", '
            'sum(total) AS "합계" FROM my_receipts '
            "WHERE date >= date_trunc('month', current_date) - interval '2 months' GROUP BY 1 ORDER BY 1"),
    "품목": ("이번 달 많이 산 품목 Top 10",
            f'SELECT name AS "품목", sum(qty) AS "수량", sum(amount) AS "금액" FROM my_receipt_items '
            f'WHERE {THIS_MONTH} GROUP BY name ORDER BY 3 DESC LIMIT 10'),
}
PRESET_ALIASES = {"이번달": "이번달", "이번": "이번달", "합계": "이번달", "가게": "가게별", "가게별": "가게별",
                  "월별": "월별", "월": "월별", "품목": "품목", "품목별": "품목", "top": "품목"}


async def _query(args: list[str], ctx: ToolContext, registry: ToolRegistry) -> ToolResult:
    key = PRESET_ALIASES.get(args[0].lower() if args else "이번달")
    if key is None:
        return ToolResult(for_llm={}, reply=f"/조회 뒤에는 {', '.join(RECEIPT_PRESETS)} 중 하나를 써 주세요.")
    title, sql = RECEIPT_PRESETS[key]
    result = await registry.run("receipt_query", {"sql": sql}, ctx)
    for b in result.blocks:
        if b.get("type") == "table":
            b["title"] = title
    if "error" in result.for_llm:
        return ToolResult(for_llm={}, reply=result.for_llm["error"])
    return ToolResult(for_llm={}, blocks=result.blocks,
                      reply=f"{title} 결과예요." if result.for_llm.get("rowCount") else f"{title}: 확인한 영수증이 없어요.")


# ---- /온습도 ---------------------------------------------------------------
RANGE_ALIASES = {"30분": "30m", "1시간": "1h", "3시간": "3h", "6시간": "6h", "하루": "24h", "오늘": "24h",
                 "24시간": "24h", "일주일": "7d", "1주": "7d", "7일": "7d", "한달": "30d", "30일": "30d"}
RANGES = {"30m", "1h", "3h", "6h", "24h", "7d", "30d"}


async def _climate(args: list[str], ctx: ToolContext, registry: ToolRegistry) -> ToolResult:
    if args and args[0] in ("지금", "now", "현재"):
        result = await registry.run("climate", {"kind": "now"}, ctx)
        return _with_default_reply(result, "지금 온습도예요.")
    rng, rooms = "24h", []
    for a in args:
        if a.lower() in RANGES:
            rng = a.lower()
        elif a in RANGE_ALIASES:
            rng = RANGE_ALIASES[a]
        else:
            rooms.append(a)
    call = {"kind": "series", "range": rng}
    if rooms:
        call["rooms"] = rooms
    result = await registry.run("climate", call, ctx)
    return _with_default_reply(result, "온습도 추이예요.")


# ---- /가계부: ledger 카드 결제 -----------------------------------------------
MONTH_WORDS = {"이번달", "이번", "월", "month"}
DAY_ALIASES = {"오늘": 1, "하루": 1, "일주일": 7, "1주": 7, "한주": 7, "2주": 14, "보름": 15, "한달": 30, "1달": 30}


async def _ledger(args: list[str], ctx: ToolContext, registry: ToolRegistry) -> ToolResult:
    days = 7  # 기본은 최근 1주(2026-12-16 사용자 결정)
    if args:
        a = args[0]
        if a in MONTH_WORDS:
            return _with_default_reply(await registry.run("card_payments", {"period": "month"}, ctx), "카드 결제예요.")
        if a in DAY_ALIASES:
            days = DAY_ALIASES[a]
        elif a.removesuffix("일").isdigit():
            days = int(a.removesuffix("일"))
        else:
            return ToolResult(for_llm={}, reply="/가계부 뒤에는 이번달, 일주일, 2주, 한달 또는 14일처럼 써 주세요.")
    return _with_default_reply(await registry.run("card_payments", {"days": days}, ctx), "카드 결제예요.")


# ---- /모자이크, /영수증 --------------------------------------------------------
async def _blur(args: list[str], ctx: ToolContext, registry: ToolRegistry) -> ToolResult:
    return _with_default_reply(await registry.run("blur", {}, ctx), "모자이크 작업을 만들었어요.")


async def _receipt(args: list[str], ctx: ToolContext, registry: ToolRegistry) -> ToolResult:
    return _with_default_reply(await registry.run("receipt", {}, ctx), "영수증을 읽었어요.")


def _with_default_reply(result: ToolResult, default: str) -> ToolResult:
    # 명령어는 모델이 답을 쓰지 않으므로, 도구가 실패했으면 그 이유를 그대로 답으로 쓴다
    if result.reply:
        return result
    error = result.for_llm.get("error")
    failed = result.for_llm.get("failed")
    if error:
        return ToolResult(for_llm={}, blocks=result.blocks, reply=error)
    if failed:
        return ToolResult(for_llm={}, blocks=result.blocks, reply="일부를 처리하지 못했어요: " + "; ".join(failed))
    return ToolResult(for_llm={}, blocks=result.blocks, reply=default)


COMMANDS: list[Command] = [
    Command(("모자이크", "가리기", "blur"), "/모자이크 (사진 첨부)", "사진 속 얼굴을 모자이크해요", _blur),
    Command(("영수증", "receipt"), "/영수증 (사진 첨부)", "영수증 사진을 읽어 가계부에 넣을 준비를 해요", _receipt),
    Command(("온습도", "climate"), "/온습도 [지금|하루|일주일|한달] [방 이름…]", "집 온습도를 보여 줘요. 기본은 오늘 추이", _climate),
    Command(("조회", "query"), "/조회 [이번달|가게별|월별|품목]", "확인한 영수증을 정해 둔 방식으로 조회해요", _query),
    Command(("가계부", "카드", "ledger"), "/가계부 [이번달|일주일|2주|한달|N일]", "카드 결제 내역과 합계를 보여 줘요. 기본은 최근 1주", _ledger),
]
_TOOL_OF = {"모자이크": "blur", "영수증": "receipt", "온습도": "climate", "조회": "receipt_query",
            "가계부": "card_payments"}


AI_HELP_HEADER = "쓸 수 있는 명령어예요. 명령어가 아닌 질문은 AI가 답해요."
ROOM_HELP_HEADER = "이 방에서 쓸 수 있는 명령어예요. 결과는 방의 모두가 봐요."


def help_text(registry: ToolRegistry, only: frozenset[str] | None = None, header: str = AI_HELP_HEADER) -> str:
    # only를 주면 그 대표 이름의 명령어만 보여 준다(방 도움말)
    lines = [header]
    for c in COMMANDS:
        if only is not None and c.names[0] not in only:
            continue
        off = "" if _TOOL_OF[c.names[0]] in registry.names() else " (지금은 꺼져 있어요)"
        lines.append(f"- `{c.usage}`: {c.description}{off}")
    return "\n".join(lines)


def find(name: str) -> Command | None:
    name = name.lower()
    return next((c for c in COMMANDS if name in c.names), None)


async def run_command(text: str, ctx: ToolContext, registry: ToolRegistry) -> tuple[str, ToolResult]:
    """'/이름 인자…'를 실행한다. (실행한 도구 이름 또는 help/unknown, 결과)를 돌려준다. reply는 늘 채워져 있다."""
    parts = text[1:].split()
    if not parts:
        return "help", ToolResult(for_llm={}, reply=help_text(registry))
    name, *args = parts
    if name.lower() in ("도움말", "help", "?"):
        return "help", ToolResult(for_llm={}, reply=help_text(registry))
    command = find(name)
    if command is None:
        return "unknown", ToolResult(for_llm={}, reply=f"`/{name}` 명령어는 없어요.\n\n" + help_text(registry))
    tool = _TOOL_OF[command.names[0]]
    if tool not in registry.names():
        return "unknown", ToolResult(for_llm={}, reply="이 기능은 지금 꺼져 있어요.")
    return tool, await command.run(args, ctx, registry)


# ---- 방(사람끼리 대화): 사진이 필요 없는 조회 명령어만 허용한다 ---------------------
ROOM_COMMANDS: frozenset[str] = frozenset({"가계부", "온습도", "조회"})


def _room_help(registry: ToolRegistry) -> str:
    return help_text(registry, only=ROOM_COMMANDS, header=ROOM_HELP_HEADER)


async def run_room_command(text: str, ctx: ToolContext, registry: ToolRegistry) -> tuple[str, ToolResult]:
    """방에서 '/이름 인자…'를 실행한다. 반환 규칙은 run_command와 같고, 허용 밖 명령어는 'blocked'다."""
    parts = text[1:].split()
    if not parts or parts[0].lower() in ("도움말", "help", "?"):
        return "help", ToolResult(for_llm={}, reply=_room_help(registry))
    command = find(parts[0])
    if command is None:
        return "unknown", ToolResult(for_llm={}, reply=f"`/{parts[0]}` 명령어는 없어요.\n\n" + _room_help(registry))
    if command.names[0] not in ROOM_COMMANDS:
        return "blocked", ToolResult(for_llm={}, reply="이 명령어는 하모하모 대화에서만 써요.")
    return await run_command(text, ctx, registry)
