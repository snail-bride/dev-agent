"""/가계부와 card_payments 도구: ledger의 카드 결제를 기간으로 보여 준다."""
import datetime as dt

import psycopg
import pytest

from app.agent.service import AgentService
from app.agent.tools import ToolContext, ToolRegistry
from app.tools.card_payments import SEOUL, make_card_payments_tool, summarize
from test.conftest import FakeChatLLM

ME = ToolContext(user_email="me@x")
T = dt.datetime(2026, 12, 15, 12, 30)
ROWS = [
    (T, "카드(영환신한)", "approval", "쿠팡", 16450, "KRW", None),
    (T, "카드(토스)", "approval", "편의점", 3000, "KRW", None),
    (T, "카드(영환신한)", "cancel", "쿠팡", 1450, "KRW", None),
    (T, "카드(영환하나)", "approval", "CLOUDFLARE", None, "USD", "12.50"),
]


NOW = dt.datetime(2026, 12, 16, 9, 0, tzinfo=SEOUL)


def _service(runner):
    tool = make_card_payments_tool(runner, now=lambda: NOW)
    return AgentService(llm=FakeChatLLM([]), registry=ToolRegistry([tool]))


def _recording(rows):
    seen = []

    async def runner(since):
        seen.append(NOW - since if since.day != 1 else since)
        return rows
    return runner, seen


def test_summarize_subtracts_cancels_and_counts_foreign_only():
    assert summarize(ROWS) == (18000, 1)


@pytest.mark.asyncio
async def test_default_is_one_week_and_rows_go_only_to_the_table():
    runner, seen = _recording(ROWS)

    result = await _service(runner).answer("/가계부", ME)

    assert seen == [dt.timedelta(days=7)]
    assert result.used_tools == ["card_payments"]
    assert result.answer == ("최근 7일 카드 결제 4건, 합계 18,000원이에요. "
                             "원화 금액을 모르는 해외 결제 1건은 합계에 넣지 않았어요.")
    table = result.blocks[0]
    assert table["title"] == "최근 7일 카드 결제"
    assert table["rows"][0] == ["12-15 12:30", "쿠팡", 16450, "카드(영환신한)", "승인"]
    assert table["rows"][2][2] == -1450 and table["rows"][2][4] == "취소"
    assert table["rows"][3][2] == "12.50 USD"


@pytest.mark.asyncio
async def test_range_words_and_days():
    runner, seen = _recording([])
    service = _service(runner)

    today = await service.answer("/가계부 오늘", ME)
    await service.answer("/카드 한달", ME)
    await service.answer("/ledger 14일", ME)
    await service.answer("/가계부 500", ME)
    month = await service.answer("/가계부 이번달", ME)
    bad = await service.answer("/가계부 아무때나", ME)

    d = dt.timedelta
    assert seen == [d(days=1), d(days=30), d(days=14), d(days=90),
                    dt.datetime(2026, 12, 1, tzinfo=SEOUL)]  # 이번 달은 한국 시간 1일 0시부터
    assert today.answer == "최근 하루 카드 결제가 없어요."
    assert month.answer == "이번 달 카드 결제가 없어요."
    assert "이번달, 일주일" in bad.answer


@pytest.mark.asyncio
async def test_db_error_is_reported_without_details():
    async def broken(since):
        raise psycopg.OperationalError("password authentication failed for user x")

    result = await _service(broken).answer("/가계부", ME)

    assert result.answer == "가계부(카드 결제) DB를 읽지 못했어요."
