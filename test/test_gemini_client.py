"""GeminiSession의 모델 넘기기. 실제 Gemini를 부르지 않는다(무료 등급 하루 한도를 아낀다)."""
from types import SimpleNamespace

import pytest
from google.genai import errors, types

from app.llm.base import LLMQuotaExceeded, LLMUnavailable
from app.llm.gemini_client import EXHAUSTED_COOLDOWN_SEC, GeminiSession, ModelPool


def _quota_error():
    return errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}})


def _ok(text="답"):
    return types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=[types.Part.from_text(text=text)]))])


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = outcomes  # model -> 응답 또는 예외
        self.calls = []

    async def generate_content(self, model, contents, config):
        self.calls.append(model)
        outcome = self.outcomes[model]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _session(outcomes, models, clock=None):
    fake = FakeModels(outcomes)
    client = SimpleNamespace(aio=SimpleNamespace(models=fake))
    pool = ModelPool(models, clock=clock) if clock else ModelPool(models)
    return GeminiSession(client, pool, types.GenerateContentConfig()), fake, pool


@pytest.mark.asyncio
async def test_falls_back_to_next_model_on_quota_and_remembers():
    session, fake, pool = _session({"a": _quota_error(), "b": _ok("b의 답")}, ["a", "b"])

    first = await session.send_user("안녕")
    second = await session.send_user("또")

    assert first.text == "b의 답" and second.text == "b의 답"
    assert fake.calls == ["a", "b", "b"]  # 한도가 찬 a는 두 번째 요청에서 건너뛴다
    assert pool.available() == ["b"]


@pytest.mark.asyncio
async def test_exhausted_model_returns_after_cooldown():
    now = [0.0]
    session, fake, pool = _session({"a": _quota_error(), "b": _ok()}, ["a", "b"], clock=lambda: now[0])
    await session.send_user("안녕")
    now[0] = EXHAUSTED_COOLDOWN_SEC + 1
    assert pool.available() == ["a", "b"]


@pytest.mark.asyncio
async def test_all_models_exhausted_raises_quota_and_keeps_history_clean():
    session, fake, _ = _session({"a": _quota_error(), "b": _quota_error()}, ["a", "b"])

    with pytest.raises(LLMQuotaExceeded, match="무료 사용량"):
        await session.send_user("안녕")
    assert session._history == []  # 실패한 입력은 기록에서 뺀다

    with pytest.raises(LLMQuotaExceeded):
        await session.send_user("다시")
    assert fake.calls == ["a", "b"]  # 둘 다 쉬는 중이라 부르지도 않는다


@pytest.mark.asyncio
async def test_other_errors_do_not_fall_back():
    server_error = errors.ServerError(503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}})
    session, fake, _ = _session({"a": server_error, "b": _ok()}, ["a", "b"])

    with pytest.raises(LLMUnavailable):
        await session.send_user("안녕")
    assert fake.calls == ["a"]


def test_record_tool_results_appends_without_calling():
    from app.llm.base import ToolCall
    session, fake, _ = _session({}, ["a"])
    session.record_tool_results([(ToolCall(name="climate", args={}, id="c1"), {"rooms": []})], "차트예요.")
    assert [c.role for c in session._history] == ["user", "model"]
    assert fake.calls == []


def test_export_state_round_trips_thought_signature():
    from app.llm.gemini_client import GeminiChat
    sig = b"\x00\xffsig"
    call = types.Content(role="model", parts=[types.Part(
        function_call=types.FunctionCall(name="climate", args={"kind": "now"}, id="x"), thought_signature=sig)])
    session, _, _ = _session({}, ["a"])
    session._history = [types.Content(role="user", parts=[types.Part.from_text(text="안녕")]), call]

    chat = GeminiChat.__new__(GeminiChat)  # 네트워크 클라이언트 없이 start만 쓴다
    chat._client, chat._pool = None, ModelPool(["a"])
    restored = chat.start("sys", [], session.export_state())

    assert restored._history[1].parts[0].thought_signature == sig
    assert restored._history[1].parts[0].function_call.args == {"kind": "now"}


def test_trim_history_cuts_at_user_text_boundary():
    from app.llm.gemini_client import trim_history
    def user(t): return types.Content(role="user", parts=[types.Part.from_text(text=t)])
    def model(t): return types.Content(role="model", parts=[types.Part.from_text(text=t)])
    def fn_result(): return types.Content(role="user", parts=[types.Part.from_function_response(name="x", response={})])
    history = [user("1"), model("a"), fn_result(), model("b"), user("2"), model("c")]

    trimmed = trim_history(history, limit=4)

    # 뒤에서 4개(fn_result부터)를 남기면 도구 결과가 짝 없이 시작하므로 다음 사용자 글에서 자른다
    assert [c.parts[0].text for c in trimmed] == ["2", "c"]
    assert trim_history(history, limit=10) == history
