"""도구 레지스트리.

도구 하나 = 이름, 설명, 인자 JSON 스키마, async 실행 함수.
실행 결과는 두 갈래로 나뉜다.
- for_llm: 모델에 돌려줄 최소 요약. OCR 결과, DB 행, 시계열 점은 넣지 않는다(원칙 3).
- blocks: 채팅 화면에 그대로 보여 줄 것(텍스트, 링크 카드, 표, 차트). 모델은 보지 않는다.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app import family
from app.llm.base import ToolSpec


@dataclass(frozen=True)
class Attachment:
    filename: str
    content_type: str
    data: bytes


@dataclass(frozen=True)
class ToolContext:
    """요청마다 하나. 이미지 바이트와 사용자 email은 모델을 거치지 않고 여기로만 흐른다(원칙 1, 4)."""
    user_email: str | None = None
    attachments: list[Attachment] = field(default_factory=list)
    # 결과를 보게 될 사람들. AI 대화는 비워 두고, 방은 참여자 전원.
    audience: tuple[str, ...] = ()


@dataclass
class ToolResult:
    for_llm: dict[str, Any]
    blocks: list[dict[str, Any]] = field(default_factory=list)
    # 화면 블록만으로 답이 끝날 때 보여 줄 짧은 문장. 이 턴의 모든 도구가 reply를 주면
    # 모델을 다시 부르지 않고 이 문장으로 답한다(무료 등급 하루 호출 수를 아낀다).
    # 실패했거나 결과를 해석해야 하면 None으로 두어 모델이 답하게 한다.
    reply: str | None = None


ToolFn = Callable[[dict[str, Any], ToolContext], Awaitable[ToolResult]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    run: ToolFn
    label: str | None = None  # 사용자에게 보여 줄 짧은 이름(예: "모자이크"). 없으면 description을 쓴다

    def spec(self) -> ToolSpec:
        return ToolSpec(self.name, self.description, self.parameters)


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None):
        self._tools: dict[str, Tool] = {}
        for tool in tools or []:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"duplicate tool: {tool.name}")
        self._tools[tool.name] = tool

    def specs(self) -> list[ToolSpec]:
        return [t.spec() for t in self._tools.values()]

    def names(self) -> list[str]:
        return list(self._tools)

    def label(self, name: str) -> str:
        tool = self._tools.get(name)
        if tool is None:
            return name
        return tool.label or tool.description

    async def run(self, name: str, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            # 모델이 없는 도구를 지어낸 경우. 예외 대신 모델에 알려서 스스로 고치게 한다.
            return ToolResult(for_llm={"error": f"unknown tool: {name}", "available": self.names()})
        if name in family.FAMILY_TOOLS and not family.may_see_family_data(ctx.user_email, ctx.audience):
            msg = "이 방에서는 가족 데이터를 볼 수 없어요." if ctx.audience else "가족만 볼 수 있는 데이터예요."
            return ToolResult(for_llm={"error": msg})
        return await tool.run(args, ctx)
