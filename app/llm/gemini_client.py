"""Gemini function calling 구현 (google-genai SDK).

자동 함수 호출은 끈다. 도구 실행은 AgentService가 직접 하고,
모델에는 도구가 고른 요약(ToolResult.for_llm)만 돌려준다(계획 원칙 3).
"""
from __future__ import annotations

from typing import Any

from google import genai
from google.genai import types

from app.llm.base import LLMTurn, ToolCall, ToolSpec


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


class GeminiSession:
    def __init__(self, client: genai.Client, model: str, config: types.GenerateContentConfig):
        self._client = client
        self._model = model
        self._config = config
        self._history: list[types.Content] = []

    async def _generate(self) -> LLMTurn:
        try:
            response = await self._client.aio.models.generate_content(
                model=self._model,
                contents=self._history,
                config=self._config,
            )
        except Exception:
            # 실패한 요청의 입력을 기록에서 빼야 다음 메시지가 같은 대화에서 정상으로 이어진다
            self._history.pop()
            raise
        candidates = response.candidates or []
        if candidates and candidates[0].content is not None:
            # 모델 응답을 그대로 기록한다. Gemini 3은 thought signature가 빠지면 다음 요청을 거절한다.
            self._history.append(candidates[0].content)
        return _to_turn(response)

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
    def __init__(self, api_key: str, model: str, timeout_ms: int = 60_000):
        # 제한이 없으면 무료 등급이 혼잡할 때 요청이 몇 분씩 매달린다
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_ms))
        self._model = model

    def start(self, system: str, tools: list[ToolSpec]) -> GeminiSession:
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=_to_declarations(tools),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        return GeminiSession(self._client, self._model, config)
