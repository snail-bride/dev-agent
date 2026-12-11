"""LLM 포트: AgentService가 기대는 최소한의 대화 인터페이스.

공급자별 대화 기록(예: Gemini의 thought signature)은 ChatSession 구현 안에 숨긴다.
AgentService는 여기 정의된 타입만 본다. 그래서 테스트에서는 가짜 세션을 끼울 수 있고,
나중에 로컬 LLM으로 바꿀 때도 서비스 코드는 그대로 둔다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]
    id: str | None = None


@dataclass(frozen=True)
class LLMTurn:
    """모델의 한 번 응답. calls가 비어 있으면 text가 최종 답이다."""
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)


@dataclass(frozen=True)
class ToolSpec:
    """모델에 알려 줄 도구 정의. parameters는 JSON 스키마다."""
    name: str
    description: str
    parameters: dict[str, Any]


class ChatSession(Protocol):
    async def send_user(self, text: str) -> LLMTurn: ...

    async def send_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]]) -> LLMTurn: ...


class ChatLLM(Protocol):
    def start(self, system: str, tools: list[ToolSpec]) -> ChatSession: ...
