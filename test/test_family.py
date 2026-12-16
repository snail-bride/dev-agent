import pytest

from app import family
from app.agent.tools import Tool, ToolContext, ToolRegistry, ToolResult


def _spy(name, calls):
    async def run(args, ctx):
        calls.append(name)
        return ToolResult(for_llm={})
    return Tool(name=name, description=name, parameters={}, run=run)


@pytest.mark.asyncio
async def test_family_tool_blocked_when_someone_in_audience_is_not_family(monkeypatch):
    monkeypatch.setattr(family, "is_family", lambda e: e != "sister@x")
    calls = []
    registry = ToolRegistry([_spy("card_payments", calls), _spy("blur", calls)])

    room = await registry.run("card_payments", {}, ToolContext("me@x", audience=("me@x", "sister@x")))
    alone = await registry.run("card_payments", {}, ToolContext("sister@x"))
    other_tool = await registry.run("blur", {}, ToolContext("sister@x"))

    assert room.for_llm == {"error": "이 방에서는 가족 데이터를 볼 수 없어요."}
    assert alone.for_llm == {"error": "가족만 볼 수 있는 데이터예요."}
    assert calls == ["blur"]  # 가족 도구는 실행되지 않았다
    assert other_tool.for_llm == {}


@pytest.mark.asyncio
async def test_everyone_is_family_for_now():
    calls = []
    registry = ToolRegistry([_spy("climate", calls)])
    await registry.run("climate", {}, ToolContext(None))
    await registry.run("climate", {}, ToolContext("a@x", audience=("a@x", "b@x")))
    assert calls == ["climate", "climate"]
