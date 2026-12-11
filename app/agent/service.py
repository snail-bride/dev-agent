"""Function calling 에이전트 루프.

1. 사용자 질문(+ "첨부 이미지 n장" 메타데이터)을 모델에 보낸다. 이미지 바이트는 보내지 않는다(원칙 1).
2. 모델이 도구를 부르면 레지스트리로 실행하고, for_llm 요약만 모델에 돌려준다(원칙 3).
   blocks는 모아 두었다가 응답에 그대로 붙인다.
3. 모델이 도구 없이 텍스트로 답하면 끝. 최대 MAX_ITERATIONS번 돈다.
"""
from __future__ import annotations

import datetime as dt
import logging
from collections import Counter

from app.agent.dto import ChatResponse
from app.agent.tools import ToolContext, ToolRegistry, ToolResult
from app.llm.base import ChatLLM, LLMTurn

logger = logging.getLogger(__name__)

MAX_ITERATIONS = 10

SYSTEM_PROMPT = """너는 홈랩 앱들을 대신 써 주는 한국어 비서다.
- 사용자의 요청에 맞는 도구가 있으면 도구를 부른다. 맞는 도구가 없으면 직접 짧게 답한다.
- 도구 결과의 표, 링크, 차트는 화면에 따로 보여지므로 답에서 다시 나열하지 않는다.
- 자동 결과를 확정된 것처럼 말하지 않는다. 확인 화면이 있으면 거기서 확인하라고 안내한다.
- 첨부 이미지는 너에게 보이지 않는다. 개수만 알려 준다.
- 표의 숫자는 너에게 보이지 않을 수 있다. 그럴 때는 숫자를 지어내지 말고 화면의 표를 보라고 한다."""

KST = dt.timezone(dt.timedelta(hours=9))


def _system_prompt(now: dt.datetime | None = None) -> str:
    # "이번 달", "어제"를 SQL과 기간 인자로 바꾸려면 오늘 날짜가 필요하다
    now = now or dt.datetime.now(KST)
    return f"{SYSTEM_PROMPT}\n지금은 {now:%Y-%m-%d %H:%M} (한국 시각, {'월화수목금토일'[now.weekday()]}요일)이다."


def _user_message(question: str, ctx: ToolContext) -> str:
    if not ctx.attachments:
        return question
    return f"{question}\n\n[첨부 이미지 {len(ctx.attachments)}장]"


class AgentService:
    def __init__(self, llm: ChatLLM, registry: ToolRegistry):
        self.llm = llm
        self.registry = registry

    async def answer(self, question: str, ctx: ToolContext | None = None) -> ChatResponse:
        ctx = ctx or ToolContext()
        session = self.llm.start(_system_prompt(), self.registry.specs())
        blocks: list[dict] = []
        used_tools: list[str] = []

        turn: LLMTurn = await session.send_user(_user_message(question, ctx))
        for _ in range(MAX_ITERATIONS):
            if not turn.calls:
                return ChatResponse(answer=turn.text, blocks=blocks, used_tools=used_tools)

            results = []
            for call in turn.calls:
                result = await self._run_tool(call.name, call.args, ctx)
                used_tools.append(call.name)
                blocks.extend(result.blocks)
                results.append((call, result.for_llm))
            turn = await session.send_tool_results(results)

        return self._finish_without_answer(turn, blocks, used_tools)

    async def _run_tool(self, name: str, args: dict, ctx: ToolContext) -> ToolResult:
        try:
            return await self.registry.run(name, args, ctx)
        except Exception:
            # 도구 하나가 실패해도 대화는 이어 간다. 모델이 사용자에게 설명하게 한다.
            logger.exception("tool %s failed", name)
            return ToolResult(for_llm={"error": f"{name} 도구 실행에 실패했어요"})

    def _finish_without_answer(
            self,
            last_turn: LLMTurn,
            blocks: list[dict],
            used_tools: list[str],
    ) -> ChatResponse:
        """MAX_ITERATIONS번 돌았는데도 모델이 계속 도구를 부를 때의 응답.

        멈추고 사용자에게 묻는다(2026-12-11 사용자 결정): 지금까지 한 일과 더 하려던 일을 보여 주고,
        이어서 할지 사용자가 정하게 한다. 이미 만든 블록(예: blur 확인 링크)은 버리지 않는다.
        """
        pending = [call.name for call in last_turn.calls]
        logger.warning("max iterations reached: used=%s pending=%s", used_tools, pending)

        lines = [f"{MAX_ITERATIONS}번 시도했는데 아직 끝내지 못해서 여기서 멈췄어요."]
        if used_tools:
            lines.append("한 일: " + ", ".join(self._count_labels(used_tools)))
        if pending:
            lines.append("더 하려던 일: " + ", ".join(self._count_labels(pending)))
        lines.append("계속할까요? 아니면 요청을 조금 더 구체적으로 말씀해 주세요.")
        return ChatResponse(answer="\n".join(lines), blocks=blocks, used_tools=used_tools)

    def _count_labels(self, names: list[str]) -> list[str]:
        # 같은 도구를 여러 번 불렀으면 "거실 온습도 조회 ×3"처럼 묶는다. 순서는 처음 부른 순서다.
        counts = Counter(names)
        return [
            self.registry.label(n) + (f" ×{counts[n]}" if counts[n] > 1 else "")
            for n in dict.fromkeys(names)
        ]
