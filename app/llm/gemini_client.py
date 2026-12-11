"""Gemini function calling 구현 (google-genai SDK).

자동 함수 호출은 끈다. 도구 실행은 AgentService가 직접 하고,
모델에는 도구가 고른 요약(ToolResult.for_llm)만 돌려준다(계획 원칙 3).
"""
from __future__ import annotations

import logging
import time
from typing import Any

from google import genai
from google.genai import errors, types

from app.llm.base import LLMQuotaExceeded, LLMTurn, LLMUnavailable, ToolCall, ToolSpec

logger = logging.getLogger(__name__)

# 429를 받은 모델은 이 시간 동안 건너뛴다. 무료 등급 하루 한도는 미국 서부 자정에 풀리지만,
# 분당 한도일 수도 있어 짧게 잡고 다시 시도해 본다.
EXHAUSTED_COOLDOWN_SEC = 10 * 60

# 저장된 대화가 길어지면 요청마다 토큰이 늘어난다. 되살릴 때 최근 이만큼만 보낸다.
# 자르는 자리는 사용자 글 메시지 앞이라 도구 호출과 결과 짝이 깨지지 않는다.
MAX_HISTORY_CONTENTS = 60


def _is_user_text(content: types.Content) -> bool:
    return content.role == "user" and all(p.function_response is None for p in (content.parts or []))


def trim_history(history: list[types.Content], limit: int = MAX_HISTORY_CONTENTS) -> list[types.Content]:
    if len(history) <= limit:
        return history
    for i in range(len(history) - limit, len(history)):
        if _is_user_text(history[i]):
            return history[i:]
    return []  # 사용자 글 경계를 못 찾으면 새로 시작한다(짝이 깨진 기록보다 낫다)


def _to_declarations(tools: list[ToolSpec]) -> list[types.Tool]:
    if not tools:
        return []
    return [types.Tool(function_declarations=[
        types.FunctionDeclaration(
            name=t.name,
            description=t.description,
            parameters_json_schema=t.parameters,
        )
        for t in tools
    ])]


def _to_turn(response: types.GenerateContentResponse) -> LLMTurn:
    calls = [
        ToolCall(name=fc.name, args=dict(fc.args or {}), id=fc.id)
        for fc in (response.function_calls or [])
    ]
    text = "" if calls else (response.text or "")
    return LLMTurn(text=text, calls=calls)


class ModelPool:
    """무료 등급 한도는 모델마다 따로다. 한도가 찬 모델은 잠시 빼고 다음 모델을 쓴다. 세션끼리 공유한다."""

    def __init__(self, models: list[str], clock=time.monotonic):
        self.models = models
        self._clock = clock
        self._exhausted_until: dict[str, float] = {}

    def available(self) -> list[str]:
        now = self._clock()
        return [m for m in self.models if self._exhausted_until.get(m, 0) <= now]

    def mark_exhausted(self, model: str) -> None:
        self._exhausted_until[model] = self._clock() + EXHAUSTED_COOLDOWN_SEC


def _is_quota_error(e: Exception) -> bool:
    return isinstance(e, errors.ClientError) and getattr(e, "code", None) == 429


class GeminiSession:
    def __init__(self, client: genai.Client, pool: ModelPool, config: types.GenerateContentConfig,
                 history: list[types.Content] | None = None):
        self._client = client
        self._pool = pool
        self._config = config
        self._history: list[types.Content] = list(history or [])

    def export_state(self) -> list[dict[str, Any]]:
        # thought signature(bytes)는 JSON 모드에서 base64 문자열이 되고, model_validate로 되돌아온다
        return [c.model_dump(mode="json", exclude_none=True) for c in self._history]

    async def _generate(self) -> LLMTurn:
        try:
            response = await self._call_with_fallback()
        except Exception:
            # 실패한 요청의 입력을 기록에서 빼야 다음 메시지가 같은 대화에서 정상으로 이어진다
            self._history.pop()
            raise
        candidates = response.candidates or []
        if candidates and candidates[0].content is not None:
            # 모델 응답을 그대로 기록한다. Gemini 3은 thought signature가 빠지면 다음 요청을 거절한다.
            self._history.append(candidates[0].content)
        return _to_turn(response)

    async def _call_with_fallback(self) -> types.GenerateContentResponse:
        # 대화 도중 모델이 바뀌면 이전 모델의 thought signature는 새 모델이 무시할 수 있다.
        # 그래도 막히는 것보다 낫다고 보고 넘긴다.
        candidates = self._pool.available()
        if not candidates:
            raise LLMQuotaExceeded("오늘 무료 사용량을 다 썼어요. 한국 시각 오후 5시쯤 다시 쓸 수 있어요.")
        for model in candidates:
            try:
                return await self._client.aio.models.generate_content(
                    model=model, contents=self._history, config=self._config)
            except errors.APIError as e:
                if _is_quota_error(e):
                    logger.warning("gemini quota exceeded for %s, trying next model", model)
                    self._pool.mark_exhausted(model)
                    continue
                logger.warning("gemini error on %s: %s %s", model, getattr(e, "code", "?"), getattr(e, "status", ""))
                raise LLMUnavailable("AI 응답을 받지 못했어요. 잠시 뒤 다시 해 주세요.") from e
        raise LLMQuotaExceeded("오늘 무료 사용량을 다 썼어요. 한국 시각 오후 5시쯤 다시 쓸 수 있어요.")

    def record_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]], reply: str) -> None:
        self._history.append(types.Content(role="user", parts=[
            types.Part.from_function_response(name=call.name, response=payload, id=call.id)
            for call, payload in results
        ]))
        self._history.append(types.Content(role="model", parts=[types.Part.from_text(text=reply)]))

    def record_exchange(self, user_text: str, reply: str) -> None:
        self._history.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))
        self._history.append(types.Content(role="model", parts=[types.Part.from_text(text=reply)]))

    async def send_user(self, text: str) -> LLMTurn:
        self._history.append(types.Content(role="user", parts=[types.Part.from_text(text=text)]))
        return await self._generate()

    async def send_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]]) -> LLMTurn:
        parts = [
            types.Part.from_function_response(name=call.name, response=payload, id=call.id)
            for call, payload in results
        ]
        self._history.append(types.Content(role="user", parts=parts))
        return await self._generate()


class GeminiChat:
    def __init__(self, api_key: str, models: list[str], timeout_ms: int = 60_000):
        # 제한이 없으면 무료 등급이 혼잡할 때 요청이 몇 분씩 매달린다.
        # SDK 자체 재시도는 끈다: 429를 몇 분씩 다시 두드리는 대신 바로 다음 모델로 넘긴다.
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(
            timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1)))
        self._pool = ModelPool(models)

    def start(self, system: str, tools: list[ToolSpec], state: list[dict[str, Any]] | None = None) -> GeminiSession:
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=_to_declarations(tools),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        history = trim_history([types.Content.model_validate(c) for c in state or []])
        return GeminiSession(self._client, self._pool, config, history)
