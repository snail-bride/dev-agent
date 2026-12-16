"""card_payments 도구: ledger(카드 승인 알림 수집기)가 쌓은 카드 결제를 기간으로 보여 준다.

- DB: pg-rw.postgres.svc/card, 읽기 전용 role(gitops가 만든다). ledger 마이그레이션 004의 뷰
  agent_card_tx만 읽을 수 있다. 알림 원문(raw_event)은 보지 못한다.
- 모델이 SQL을 쓰지 않는다. 우리가 쓴 SELECT 하나에 일수만 bind 파라미터로 넣는다.
- 집 공용 데이터라(카드 알림이 사용자 휴대폰 한 대로 모인다) 사용자 범위를 걸지 않는다.
- 결제 행은 표 블록으로만 보낸다. 모델에는 건수와 합계만 준다(원칙 3).
- amount_krw는 늘 양수다. 승인은 쓴 돈, 취소는 돌려받은 돈이다(ledger sheetrow와 같은 규칙).
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Awaitable, Callable
from zoneinfo import ZoneInfo

import psycopg

from app.agent.tools import Tool, ToolContext, ToolResult
from app.tools import blocks

DEFAULT_DAYS = 7
MAX_DAYS = 90
MAX_ROWS = 300
STATEMENT_TIMEOUT_MS = 5000

PAYMENTS_SQL = """SELECT approved_at AT TIME ZONE 'Asia/Seoul' AS approved_at, card, kind, merchant,
       amount_krw, currency, amount_foreign
FROM agent_card_tx
WHERE approved_at >= %(since)s
ORDER BY approved_at DESC
LIMIT %(limit)s"""

SEOUL = ZoneInfo("Asia/Seoul")

# (since) -> since 이후 행 (approved_at, card, kind, merchant, amount_krw, currency, amount_foreign).
# 테스트에서는 가짜를 끼운다.
PaymentsRunner = Callable[[dt.datetime], Awaitable[list[tuple]]]


def make_postgres_runner(dsn: str) -> PaymentsRunner:
    async def run(since: dt.datetime) -> list[tuple]:
        async with await psycopg.AsyncConnection.connect(
                dsn, autocommit=True, options=f"-c statement_timeout={STATEMENT_TIMEOUT_MS}") as conn:
            async with conn.cursor() as cur:
                await cur.execute(PAYMENTS_SQL, {"since": since, "limit": MAX_ROWS + 1})
                return await cur.fetchall()

    return run


def clamp_days(value: object) -> int:
    try:
        days = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return DEFAULT_DAYS
    return max(1, min(MAX_DAYS, days))


def _won(n: int) -> str:
    return f"{n:,}원"


def summarize(rows: list[tuple]) -> tuple[int, int]:
    """(쓴 돈 합계(원), 원화 금액을 모르는 외화 결제 건수). 취소는 합계에서 뺀다."""
    total, foreign_only = 0, 0
    for _, _, kind, _, amount_krw, _, _ in rows:
        if amount_krw is None:
            foreign_only += 1
            continue
        total += -amount_krw if kind == "cancel" else amount_krw
    return total, foreign_only


def _row(r: tuple) -> list:
    approved_at, card, kind, merchant, amount_krw, currency, amount_foreign = r
    when = approved_at.strftime("%m-%d %H:%M") if isinstance(approved_at, dt.datetime) else approved_at
    if amount_krw is not None:
        amount = -amount_krw if kind == "cancel" else amount_krw
    else:
        amount = f"{amount_foreign} {currency}"  # 원화 금액이 알림에 없던 해외 결제
    return [when, merchant, amount, card, "취소" if kind == "cancel" else "승인"]


def period_start(args: dict, now: dt.datetime) -> tuple[dt.datetime, str]:
    """(언제부터, 화면에 쓸 기간 이름). 이번 달은 한국 시간 1일 0시부터다."""
    if args.get("period") == "month":
        return now.astimezone(SEOUL).replace(day=1, hour=0, minute=0, second=0, microsecond=0), "이번 달"
    days = clamp_days(args.get("days", DEFAULT_DAYS))
    return now - dt.timedelta(days=days), ("최근 하루" if days == 1 else f"최근 {days}일")


def make_card_payments_tool(runner: PaymentsRunner,
                            now: Callable[[], dt.datetime] = lambda: dt.datetime.now(SEOUL)) -> Tool:
    async def run(args: dict, ctx: ToolContext) -> ToolResult:
        since, period = period_start(args, now())
        try:
            rows = await runner(since)
        except psycopg.Error:
            return ToolResult(for_llm={"error": "가계부(카드 결제) DB를 읽지 못했어요."})

        truncated = len(rows) > MAX_ROWS
        rows = rows[:MAX_ROWS]
        if not rows:
            return ToolResult(for_llm={"period": period, "count": 0},
                              reply=f"{period} 카드 결제가 없어요.")

        total, foreign_only = summarize(rows)
        title = f"{period} 카드 결제" + (f"(최근 {MAX_ROWS}건만)" if truncated else "")
        reply = f"{period} 카드 결제 {len(rows)}건, 합계 {_won(total)}이에요."
        if foreign_only:
            reply += f" 원화 금액을 모르는 해외 결제 {foreign_only}건은 합계에 넣지 않았어요."
        return ToolResult(
            for_llm={"period": period, "count": len(rows), "totalKrw": total,
                     "foreignOnly": foreign_only, "truncated": truncated},
            blocks=[blocks.table(["일시", "가게", "금액(원)", "카드", "구분"], [_row(r) for r in rows], title=title)],
            reply=reply,
        )

    return Tool(
        name="card_payments",
        label="가계부(카드 결제)",
        description="카드 승인 알림으로 모은 집 카드 결제(신한, 토스, 하나)를 최근 며칠 또는 이번 달 동안 보여 준다. "
                    "결제 목록은 화면 표로 나가고, 결과로는 건수와 합계(원)만 받는다. 취소는 합계에서 뺐다.",
        parameters={
            "type": "object",
            "properties": {
                "period": {"type": "string", "enum": ["days", "month"],
                           "description": "month면 이번 달 1일부터(days는 무시). 기본 days"},
                "days": {"type": "integer", "description": f"최근 며칠(1~{MAX_DAYS}). 기본 {DEFAULT_DAYS}"},
            },
        },
        run=run,
    )
