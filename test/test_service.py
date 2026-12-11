import pytest

from app.agent.service import MAX_ITERATIONS, AgentService
from app.agent.tools import Attachment, Tool, ToolContext, ToolRegistry, ToolResult
from app.llm.base import LLMTurn, ToolCall
from test.conftest import FakeChatLLM

EMPTY_SCHEMA = {"type": "object", "properties": {}}


def _tool(name, result=None, error=None, seen=None):
    async def run(args, ctx):
        if seen is not None:
            seen.append((args, ctx))
        if error:
            raise error
        return result

    return Tool(name, f"{name} 도구", EMPTY_SCHEMA, run)


@pytest.mark.asyncio
async def test_direct_answer_without_tools():
    llm = FakeChatLLM([LLMTurn(text="안녕하세요")])
    service = AgentService(llm=llm, registry=ToolRegistry())

    result = await service.answer("안녕?")

    assert result.answer == "안녕하세요"
    assert result.blocks == []
    assert result.used_tools == []
    assert llm.tool_specs == []


@pytest.mark.asyncio
async def test_tool_blocks_go_to_response_and_only_summary_goes_to_llm():
    table = {"type": "table", "columns": ["store"], "rows": [["가게"]]}
    registry = ToolRegistry([_tool("receipt", ToolResult(for_llm={"rows": 1}, blocks=[table]))])
    llm = FakeChatLLM([
        LLMTurn(calls=[ToolCall(name="receipt", args={}, id="c1")]),
        LLMTurn(text="정리했어요"),
    ])
    service = AgentService(llm=llm, registry=registry)

    result = await service.answer("영수증 정리해줘")

    assert result.answer == "정리했어요"
    assert result.blocks == [table]
    assert result.used_tools == ["receipt"]
    # 원칙 3: 모델은 블록(표 내용)을 보지 않고 for_llm 요약만 받는다
    [[(call, payload)]] = llm.session.tool_results
    assert call.id == "c1"
    assert payload == {"rows": 1}


@pytest.mark.asyncio
async def test_attachments_reach_tool_but_only_count_reaches_llm():
    seen = []
    registry = ToolRegistry([_tool("blur", ToolResult(for_llm={"ok": True}), seen=seen)])
    llm = FakeChatLLM([LLMTurn(calls=[ToolCall(name="blur", args={})]), LLMTurn(text="끝")])
    service = AgentService(llm=llm, registry=registry)
    photo = Attachment(filename="me.jpg", content_type="image/jpeg", data=b"\xff\xd8secret")
    ctx = ToolContext(user_email="u@example.com", attachments=[photo])

    await service.answer("얼굴 가려줘", ctx)

    assert llm.session.user_messages == ["얼굴 가려줘\n\n[첨부 이미지 1장]"]
    assert seen[0][1].attachments == [photo]
    assert seen[0][1].user_email == "u@example.com"


@pytest.mark.asyncio
async def test_failing_tool_is_reported_to_llm_not_raised():
    registry = ToolRegistry([_tool("climate", error=RuntimeError("boom"))])
    llm = FakeChatLLM([LLMTurn(calls=[ToolCall(name="climate", args={})]), LLMTurn(text="지금은 못 가져왔어요")])
    service = AgentService(llm=llm, registry=registry)

    result = await service.answer("거실 습도?")

    assert result.answer == "지금은 못 가져왔어요"
    [[(_, payload)]] = llm.session.tool_results
    assert "error" in payload
    assert "boom" not in payload["error"]  # 내부 예외 메시지는 모델에 넘기지 않는다


@pytest.mark.asyncio
async def test_unknown_tool_is_reported_to_llm():
    llm = FakeChatLLM([LLMTurn(calls=[ToolCall(name="nope", args={})]), LLMTurn(text="그런 도구는 없어요")])
    service = AgentService(llm=llm, registry=ToolRegistry([_tool("blur", ToolResult(for_llm={}))]))

    await service.answer("?")

    [[(_, payload)]] = llm.session.tool_results
    assert payload["available"] == ["blur"]


def test_registry_rejects_duplicate_names():
    with pytest.raises(ValueError):
        ToolRegistry([_tool("blur"), _tool("blur")])


@pytest.mark.asyncio
async def test_max_iterations_stops_and_asks_user_keeping_blocks():
    link = {"type": "link", "url": "https://blur.example/jobs/1"}
    registry = ToolRegistry([
        Tool("blur", "사진 얼굴 가리기 작업을 만든다", EMPTY_SCHEMA,
             _tool("blur", ToolResult(for_llm={"ok": True}, blocks=[link])).run, label="얼굴 가리기"),
        _tool("receipt", ToolResult(for_llm={})),
    ])
    # 첫 응답 + 도구 결과 뒤 응답 10개. 마지막(10번째) 응답이 아직 남은 호출이다
    turns = [LLMTurn(calls=[ToolCall(name="blur", args={})]) for _ in range(MAX_ITERATIONS - 1)]
    turns.append(LLMTurn(calls=[ToolCall(name="receipt", args={})]))
    llm = FakeChatLLM([LLMTurn(calls=[ToolCall(name="blur", args={})])] + turns)
    service = AgentService(llm=llm, registry=registry)

    result = await service.answer("가려줘")

    assert result.used_tools == ["blur"] * MAX_ITERATIONS
    assert result.blocks == [link] * MAX_ITERATIONS
    assert f"얼굴 가리기 ×{MAX_ITERATIONS}" in result.answer   # 한 일, label 사용
    assert "더 하려던 일: receipt 도구" in result.answer          # label 없으면 description
    assert "계속할까요?" in result.answer


# ---- 대화 이어가기 -------------------------------------------------------

@pytest.mark.asyncio
async def test_conversation_continues_with_same_session_for_same_user():
    llm = FakeChatLLM([LLMTurn(text="첫 답"), LLMTurn(text="둘째 답")])
    service = AgentService(llm=llm, registry=ToolRegistry())
    ctx = ToolContext(user_email="me@x")

    first = await service.answer("안녕", ctx)
    second = await service.answer("이어서", ctx, first.conversation_id)

    assert second.conversation_id == first.conversation_id
    assert llm.session.user_messages == ["안녕", "이어서"]


@pytest.mark.asyncio
async def test_other_user_cannot_continue_conversation():
    llm = FakeChatLLM([LLMTurn(text="a"), LLMTurn(text="b")])
    service = AgentService(llm=llm, registry=ToolRegistry())

    first = await service.answer("안녕", ToolContext(user_email="me@x"))
    other = await service.answer("훔쳐보기", ToolContext(user_email="other@x"), first.conversation_id)

    assert other.conversation_id != first.conversation_id
    assert [c["id"] for c in await service.conversations.list("me@x")] == [first.conversation_id]
    assert [c["id"] for c in await service.conversations.list("other@x")] == [other.conversation_id]


@pytest.mark.asyncio
async def test_continue_after_max_iterations_answers_pending_calls_with_user_reply():
    registry = ToolRegistry([_tool("blur", ToolResult(for_llm={}))])
    turns = [LLMTurn(calls=[ToolCall(name="blur", args={}, id="p")]) for _ in range(MAX_ITERATIONS + 1)]
    turns.append(LLMTurn(text="이어서 끝냈어요"))
    llm = FakeChatLLM(turns)
    service = AgentService(llm=llm, registry=registry)

    stopped = await service.answer("가려줘")
    resumed = await service.answer("계속해", conversation_id=stopped.conversation_id)

    assert "계속할까요?" in stopped.answer
    assert resumed.answer == "이어서 끝냈어요"
    [(call, payload)] = llm.session.tool_results[-1]
    assert call.id == "p"
    assert payload["userReply"] == "계속해"
    assert llm.session.user_messages == ["가려줘"]  # 두 번째는 send_user가 아니라 도구 결과로 갔다


@pytest.mark.asyncio
async def test_failed_conversation_is_not_saved():
    llm = FakeChatLLM([])  # 첫 요청에서 turns가 비어 IndexError
    service = AgentService(llm=llm, registry=ToolRegistry())

    with pytest.raises(IndexError):
        await service.answer("안녕")
    assert await service.conversations.list("") == []  # 실패한 대화는 저장하지 않는다


# ---- 두 번째 모델 호출 아끼기 -------------------------------------------

@pytest.mark.asyncio
async def test_all_replies_skip_second_llm_call_and_record_history():
    chart = {"type": "chart"}
    registry = ToolRegistry([_tool("climate", ToolResult(for_llm={"rooms": ["거실"]}, blocks=[chart], reply="차트예요."))])
    llm = FakeChatLLM([LLMTurn(calls=[ToolCall(name="climate", args={}, id="c1")])])  # 두 번째 응답이 없다
    service = AgentService(llm=llm, registry=registry)

    result = await service.answer("거실 추이")

    assert result.answer == "차트예요."
    assert result.blocks == [chart]
    assert llm.session.tool_results == []  # 모델을 다시 부르지 않았다
    [(results, reply)] = llm.session.recorded
    assert results[0][0].id == "c1" and reply == "차트예요."


@pytest.mark.asyncio
async def test_any_missing_reply_asks_llm():
    registry = ToolRegistry([
        _tool("climate", ToolResult(for_llm={}, reply="차트예요.")),
        _tool("receipt_query", ToolResult(for_llm={"rowCount": 0})),  # 0행: 모델이 다시 봐야 한다
    ])
    llm = FakeChatLLM([
        LLMTurn(calls=[ToolCall(name="climate", args={}), ToolCall(name="receipt_query", args={})]),
        LLMTurn(text="영수증은 없었어요"),
    ])
    result = await AgentService(llm=llm, registry=registry).answer("?")

    assert result.answer == "영수증은 없었어요"
    assert llm.session.recorded == []


# ---- 대화 기록 저장 -------------------------------------------------------

@pytest.mark.asyncio
async def test_saved_state_restores_session_and_messages():
    llm = FakeChatLLM([LLMTurn(text="첫 답"), LLMTurn(text="둘째 답")])
    service = AgentService(llm=llm, registry=ToolRegistry())
    photo = Attachment(filename="a.jpg", content_type="image/jpeg", data=b"x")

    first = await service.answer("첫 질문입니다", ToolContext(user_email="me@x", attachments=[photo]))
    await service.answer("이어서", ToolContext(user_email="me@x"), first.conversation_id)

    assert llm.started_with == [None, [{"user_messages": 1}]]  # 두 번째는 저장된 상태로 되살렸다
    [summary] = await service.conversations.list("me@x")
    assert summary["title"] == "첫 질문입니다"
    msgs = await service.conversations.messages(first.conversation_id, "me@x")
    assert [(m.role, m.content, m.image_count) for m in msgs] == [
        ("user", "첫 질문입니다", 1), ("agent", "첫 답", 0), ("user", "이어서", 0), ("agent", "둘째 답", 0)]


@pytest.mark.asyncio
async def test_title_is_trimmed():
    llm = FakeChatLLM([LLMTurn(text="답")])
    service = AgentService(llm=llm, registry=ToolRegistry())
    await service.answer("가" * 100)
    [summary] = await service.conversations.list("")
    assert summary["title"] == "가" * 40 + "…"
