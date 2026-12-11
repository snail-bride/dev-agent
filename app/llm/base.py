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


class LLMQuotaExceeded(Exception):
    """쓸 수 있는 모든 모델의 사용량 한도가 찼다. message는 사용자에게 보여도 되는 한국어다."""


class LLMUnavailable(Exception):
    """모델이 응답하지 않거나 요청을 거절했다. message는 사용자에게 보여도 되는 한국어다."""


class ChatSession(Protocol):
    async def send_user(self, text: str) -> LLMTurn: ...

    async def send_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]]) -> LLMTurn: ...

    def record_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]], reply: str) -> None:
        """모델을 부르지 않고 도구 결과와 우리가 정한 답을 대화 기록에만 남긴다.

        화면 블록만으로 답이 끝나는 도구(차트, 표, 링크)에서 두 번째 모델 호출을 아끼려고 쓴다.
        기록에는 남겨야 다음 메시지에서 모델이 앞의 흐름을 안다.
        """
        ...

    def record_exchange(self, user_text: str, reply: str) -> None:
        """모델을 부르지 않은 한 번의 주고받음(채팅 명령어)을 기록에만 남긴다."""
        ...

    def export_state(self) -> list[dict[str, Any]]:
        """대화 기록을 JSON으로 내보낸다. 저장했다가 ChatLLM.start(state=...)로 되살린다."""
        ...


class ChatLLM(Protocol):
    def start(self, system: str, tools: list[ToolSpec], state: list[dict[str, Any]] | None = None) -> ChatSession: ...
