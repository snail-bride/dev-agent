"""채팅 명령어: 모델을 부르지 않고 도구를 바로 실행한다."""
import pytest

from app.agent.service import AgentService
from app.agent.tools import Attachment, Tool, ToolContext, ToolRegistry, ToolResult
from app.llm.base import LLMTurn, ToolCall
from app.tools.receipt_query import make_receipt_query_tool
from test.conftest import FakeChatLLM

ME = ToolContext(user_email="me@x")


def _spy(name, result, calls):
    async def run(args, ctx):
        calls.append((name, args, ctx))
        return result
    return Tool(name, name, {"type": "object", "properties": {}}, run)


def _service(tools, turns=()):
    llm = FakeChatLLM(list(turns))  # 명령어는 모델을 부르지 않으므로 응답이 비어 있어도 된다
    return AgentService(llm=llm, registry=ToolRegistry(tools)), llm


@pytest.mark.asyncio
async def test_climate_command_parses_range_and_rooms_without_llm():
    calls = []
    service, llm = _service([_spy("climate", ToolResult(for_llm={}, blocks=[{"type": "chart"}], reply="차트"), calls)])

    result = await service.answer("/온습도 일주일 거실 침실", ME)

    assert calls[0][1] == {"kind": "series", "range": "7d", "rooms": ["거실", "침실"]}
    assert result.answer == "차트" and result.blocks == [{"type": "chart"}]
    assert result.used_tools == ["climate"]
    assert llm.session.user_messages == [] and llm.session.tool_results == []
    assert llm.session.exchanges == [("/온습도 일주일 거실 침실", "차트")]  # 기록에는 남는다


@pytest.mark.asyncio
async def test_climate_now_and_english_alias():
    calls = []
    service, _ = _service([_spy("climate", ToolResult(for_llm={"rooms": {}}), calls)])

    now = await service.answer("/climate now", ME)
    await service.answer("/온습도", ME)

    assert calls[0][1] == {"kind": "now"}
    assert now.answer == "지금 온습도예요."  # 도구가 reply를 안 주면 기본 문장
    assert calls[1][1] == {"kind": "series", "range": "24h"}


@pytest.mark.asyncio
async def test_query_preset_runs_fixed_sql_through_guard():
    seen = []

    async def runner(email, select):
        seen.append((email, select))
        return ["가게", "횟수", "합계"], [("이마트", 2, 50000)]

    service, _ = _service([make_receipt_query_tool(runner)])
    result = await service.answer("/조회 가게별", ME)

    assert seen[0][0] == "me@x" and "GROUP BY store" in seen[0][1]
    table = result.blocks[0]
    assert table["title"] == "이번 달 가게별 합계"
    assert table["rows"] == [["이마트", 2, 50000]]
    assert "sql" in table
    assert result.answer == "이번 달 가게별 합계 결과예요."


@pytest.mark.asyncio
async def test_query_with_no_rows_and_unknown_preset():
    async def empty(email, select):
        return ["영수증", "합계"], []

    service, _ = _service([make_receipt_query_tool(empty)])

    assert "확인한 영수증이 없어요" in (await service.answer("/조회", ME)).answer
    assert "이번달, 가게별, 월별, 품목" in (await service.answer("/조회 아무거나", ME)).answer


@pytest.mark.asyncio
async def test_blur_command_passes_attachments_and_reports_error():
    calls = []
    service, _ = _service([_spy("blur", ToolResult(for_llm={"error": "첨부된 사진이 없어요."}), calls)])
    photo = Attachment("a.jpg", "image/jpeg", b"x")

    result = await service.answer("/가리기", ToolContext(user_email="me@x", attachments=[photo]))

    assert calls[0][2].attachments == [photo]
    assert result.answer == "첨부된 사진이 없어요."


@pytest.mark.asyncio
async def test_help_unknown_and_disabled():
    service, _ = _service([_spy("climate", ToolResult(for_llm={}), [])])

    help_ = await service.answer("/도움말", ME)
    assert "/온습도" in help_.answer and "/모자이크 (사진 첨부)" in help_.answer
    assert "꺼져 있어요" in help_.answer  # blur는 등록 안 됨
    assert help_.used_tools == []
    assert "`/없는거` 명령어는 없어요" in (await service.answer("/없는거", ME)).answer
    assert (await service.answer("/가리기", ME)).answer == "이 기능은 지금 꺼져 있어요."
    assert "명령어" in (await service.answer("/", ME)).answer


@pytest.mark.asyncio
async def test_command_after_paused_calls_closes_them():
    from app.agent.service import MAX_ITERATIONS
    calls = []
    registry = [_spy("blur", ToolResult(for_llm={}), calls), _spy("climate", ToolResult(for_llm={}, reply="차트"), calls)]
    turns = [LLMTurn(calls=[ToolCall(name="blur", args={}, id="p")]) for _ in range(MAX_ITERATIONS + 1)]
    service, llm = _service(registry, turns)

    stopped = await service.answer("가려줘", ME)
    await service.answer("/온습도", ME, stopped.conversation_id)

    paused_results, _ = llm.session.recorded[-1]
    assert paused_results[0][0].id == "p"
    assert (await service.conversations.load(stopped.conversation_id, "me@x")).pending_calls == []
