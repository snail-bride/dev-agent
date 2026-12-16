"""방(사람끼리 대화)에서 쓰는 명령어: 허용 목록만 실행하고 사진 명령어는 막는다."""
import pytest
from starlette.testclient import TestClient

from app.agent import commands
from app.agent.service import AgentService
from app.agent.tools import Tool, ToolContext, ToolRegistry, ToolResult
from app.deps import get_agent_service
from app.llm.base import LLMTurn
from app.main import app
from test.conftest import FakeChatLLM

BLOCKED = "이 명령어는 하모하모 대화에서만 써요."


def _spy(name, calls):
    async def run(args, ctx):
        calls.append((name, args, ctx))
        return ToolResult(for_llm={}, reply="ok")
    return Tool(name, name, {"type": "object", "properties": {}}, run)


def _registry(calls):
    names = ["card_payments", "climate", "receipt_query", "blur", "receipt"]
    return ToolRegistry([_spy(n, calls) for n in names])


@pytest.mark.asyncio
async def test_room_runs_allowed_command_with_audience():
    calls = []
    ctx = ToolContext("me@x", audience=("me@x", "w@x"))
    tool, result = await commands.run_room_command("/가계부 이번달", ctx, _registry(calls))

    assert tool == "card_payments"
    assert calls[0][1] == {"period": "month"}
    assert calls[0][2].audience == ("me@x", "w@x")


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["/모자이크", "/가리기", "/영수증"])
async def test_room_blocks_photo_commands(text):
    calls = []
    tool, result = await commands.run_room_command(text, ToolContext("me@x", audience=("me@x", "w@x")), _registry(calls))

    assert tool == "blocked" and result.reply == BLOCKED
    assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["/도움말", "/", "/help", "/?"])
async def test_room_help_lists_only_room_commands(text):
    tool, result = await commands.run_room_command(text, ToolContext("me@x", audience=("me@x",)), _registry([]))

    assert tool == "help"
    assert result.reply.startswith("이 방에서 쓸 수 있는 명령어예요. 결과는 방의 모두가 봐요.")
    for shown in ("/가계부", "/온습도", "/조회"):
        assert shown in result.reply
    for hidden in ("/모자이크", "/영수증"):
        assert hidden not in result.reply


@pytest.mark.asyncio
async def test_room_unknown_command():
    tool, result = await commands.run_room_command("/없는거", ToolContext("me@x", audience=("me@x",)), _registry([]))

    assert tool == "unknown"
    assert result.reply.startswith("`/없는거` 명령어는 없어요.")
    assert "/모자이크" not in result.reply


def test_commands_endpoint_marks_room_commands():
    service = AgentService(llm=FakeChatLLM([LLMTurn(text="안녕")]), registry=ToolRegistry())
    app.dependency_overrides[get_agent_service] = lambda: service
    try:
        items = {c["name"]: c["room"] for c in TestClient(app).get("/commands").json()}
    finally:
        app.dependency_overrides.clear()

    for name in ("/가계부", "/온습도", "/조회", "/도움말"):
        assert items[name] is True
    for name in ("/모자이크", "/영수증"):
        assert items[name] is False
