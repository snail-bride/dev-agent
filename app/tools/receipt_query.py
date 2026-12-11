"""receipt_query 도구: 모델이 쓴 SELECT를 검사한 뒤 사용자 범위로 영수증 DB에서 실행한다.

실행 순서(docs/vision-agent-plan.md "SQL 안전장치"):
  BEGIN READ ONLY → SET LOCAL app.email = <Literal(email)> → 모델의 SELECT → ROLLBACK
- set_config()는 쓰지 않는다(receipts DB에서 PUBLIC 실행 권한을 뺐다). 반드시 SET 문을 쓴다.
- email은 bind 파라미터를 쓸 수 없어 psycopg.sql.Literal로 넣는다.
- 결과 행은 표 블록으로만 보낸다. 모델에는 행 수와 컬럼 이름만 준다(원칙 3).
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any

import psycopg
from psycopg import sql

from app.agent.tools import Tool, ToolContext, ToolResult
from app.tools import blocks
from app.tools.sql_guard import UnsafeSQL, check_select

MAX_ROWS = 200
STATEMENT_TIMEOUT_MS = 5000

# (email, select) -> (컬럼 이름, 행). 테스트에서는 가짜를 끼운다.
QueryRunner = Callable[[str, str], Awaitable[tuple[list[str], list[tuple]]]]

SCHEMA_DESCRIPTION = """로그인한 사용자의 확인된 영수증을 SQL(PostgreSQL)로 조회한다.
조회할 수 있는 뷰는 두 개뿐이다. 사용자 범위는 DB가 자동으로 건다(WHERE에 사용자 조건을 넣지 않는다).
- my_receipts(id, store, date, time, total, confirmed_at): 영수증 한 장당 한 행. store는 가게 이름, date는 영수증에 찍힌 날짜, total은 원 단위 합계.
- my_receipt_items(receipt_id, line_no, name, qty, unit_price, amount, store, date): 품목 한 줄당 한 행. amount는 그 줄의 금액(원).
규칙: SELECT 문 하나만 쓴다. 다른 테이블, 시스템 카탈로그, set_config는 쓸 수 없다. 결과는 최대 200행이다.
가게 이름은 표기가 다를 수 있으니 ILIKE '%이름%'으로 찾는다."""


def _jsonable(value: Any) -> Any:
    if isinstance(value, (dt.date, dt.time, dt.datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def make_postgres_runner(dsn: str) -> QueryRunner:
    async def run(email: str, select: str) -> tuple[list[str], list[tuple]]:
        # role 기본값이 없을 수 있어 접속 옵션에서도 statement_timeout을 건다
        async with await psycopg.AsyncConnection.connect(
                dsn, autocommit=True, options=f"-c statement_timeout={STATEMENT_TIMEOUT_MS}") as conn:
            async with conn.cursor() as cur:
                await cur.execute("BEGIN READ ONLY")
                try:
                    await cur.execute(sql.SQL("SET LOCAL app.email = {}").format(sql.Literal(email)))
                    await cur.execute(select)  # 파라미터 없이 실행하므로 LIKE의 %는 그대로 쓰인다
                    columns = [d.name for d in cur.description or []]
                    rows = await cur.fetchmany(MAX_ROWS + 1)
                finally:
                    await cur.execute("ROLLBACK")
        return columns, rows

    return run


def make_receipt_query_tool(runner: QueryRunner) -> Tool:
    async def run(args: dict, ctx: ToolContext) -> ToolResult:
        if not ctx.user_email:
            return ToolResult(for_llm={"error": "로그인 정보가 없어 영수증을 조회할 수 없어요."})
        try:
            select = check_select(str(args.get("sql", "")))
        except UnsafeSQL as e:
            return ToolResult(for_llm={"error": f"SQL을 고쳐 다시 시도하세요: {e}"})

        try:
            columns, rows = await runner(ctx.user_email, select)
        except psycopg.Error as e:
            # DB 에러 문장은 모델이 SQL을 고치는 데 필요하다. 행 데이터는 들어 있지 않다.
            message = (e.diag.message_primary if e.diag else None) or type(e).__name__
            return ToolResult(for_llm={"error": f"SQL 실행에 실패했어요: {message}"})

        truncated = len(rows) > MAX_ROWS
        rows = [[_jsonable(v) for v in row] for row in rows[:MAX_ROWS]]
        title = "영수증 조회 결과" + (f"(앞 {MAX_ROWS}행만)" if truncated else "")
        return ToolResult(
            for_llm={"rowCount": len(rows), "columns": columns, "truncated": truncated},
            blocks=[blocks.table(columns, rows, title=title, sql=select)],
            # 0행이면 조건이 틀렸을 수 있어 모델이 다시 보게 둔다
            reply=f"조회 결과 {len(rows)}행이에요. 표 아래 '어떻게 계산했나요'에서 쓴 조건을 확인할 수 있어요." if rows else None,
        )

    return Tool(
        name="receipt_query",
        label="영수증 조회",
        description=SCHEMA_DESCRIPTION,
        parameters={
            "type": "object",
            "properties": {"sql": {"type": "string", "description": "실행할 PostgreSQL SELECT 문 하나"}},
            "required": ["sql"],
        },
        run=run,
    )
