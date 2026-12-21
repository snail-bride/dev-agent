"""Function calling 에이전트 루프.

1. 사용자 질문(+ "첨부 이미지 n장" 메타데이터)을 모델에 보낸다. 이미지 바이트는 보내지 않는다(원칙 1).
2. 모델이 도구를 부르면 레지스트리로 실행하고, for_llm 요약만 모델에 돌려준다(원칙 3).
   blocks는 모아 두었다가 응답에 그대로 붙인다.
3. 모델이 도구 없이 텍스트로 답하면 끝. 최대 MAX_ITERATIONS번 돈다.
"""
from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import logging
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from app.agent import commands
from app.agent.conversations import (ChatMessage, ConversationRepo, MemoryConversationRepo, StoredConversation,
                                     make_title, new_id)
from app.agent.dto import ChatResponse
from app.agent.tools import ToolContext, ToolRegistry, ToolResult
from app.llm.base import ChatLLM, ChatSession, LLMTurn, ToolCall
from app.push.sender import PushSender, clip, make_payload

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


@dataclass
class Conversation:
    """요청 하나 동안 쓰는 대화. 저장소에서 되살리고, 성공하면 다시 저장한다."""
    stored: StoredConversation
    session: ChatSession
    # 10회 제한으로 멈췄을 때 모델이 부르려던 호출. 다음 메시지에서 응답한다.
    pending_calls: list[ToolCall] = field(default_factory=list)


class AgentService:
    def __init__(self, llm: ChatLLM, registry: ToolRegistry, conversations: ConversationRepo | None = None,
                 push: PushSender | None = None):
        self.llm = llm
        self.push = push
        self.registry = registry
        self.conversations = conversations or MemoryConversationRepo()
        # 같은 대화에 요청 두 개가 겹치면 뒤의 저장이 앞의 것을 덮는다. 대화마다 하나씩 처리한다(파드 1개 전제).
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def answer(
            self,
            question: str,
            ctx: ToolContext | None = None,
            conversation_id: str | None = None,
            push_endpoint: str | None = None,
    ) -> ChatResponse:
        ctx = ctx or ToolContext()
        owner = ctx.user_email or ""
        # 새 대화는 아직 아무도 id를 모르니 잠글 필요가 없다. 이어 가는 대화만 대화별로 잠근다.
        lock = self._locks[conversation_id] if conversation_id else contextlib.nullcontext()
        async with lock:
            conv = await self._open(conversation_id, owner, question)
            if question.lstrip().startswith("/"):
                response = await self._command(conv, question.strip(), ctx)
            else:
                response = await self._answer(conv, question, ctx)
            # 성공했을 때만 저장한다. 실패하면 저장된 기록은 실패 전 그대로라 다음 메시지가 정상으로 이어진다.
            conv.stored.llm_state = conv.session.export_state()
            conv.stored.pending_calls = [{"name": c.name, "args": c.args, "id": c.id} for c in conv.pending_calls]
            agent_msg = ChatMessage("agent", response.answer, blocks=response.blocks, used_tools=response.used_tools)
            await self.conversations.save_turn(
                conv.stored, ChatMessage("user", question, image_count=len(ctx.attachments)), agent_msg)
        self._notify_answered(owner, push_endpoint, conv.stored, response.answer)
        response.conversation_id = conv.stored.id
        response.message_id = agent_msg.id
        return response

    def _notify_answered(self, owner: str, endpoint: str | None, stored: StoredConversation, answer: str) -> None:
        """답 완료 알림: 질문한 기기(화면이 넘긴 구독 endpoint)로만 보낸다(2026-12-20 사용자 결정).

        그 endpoint가 질문한 사람의 구독인지, 답 완료를 켰는지는 PushSender.notify_endpoint가 본다.
        그 대화를 지금 보고 있으면 띄우지 않는 것은 서비스 워커가 정한다.
        """
        if self.push is None or not endpoint or not owner:
            return
        first = next((line for line in (answer or "").splitlines() if line.strip()), "")
        payload = make_payload("answer", "하모하모 답이 왔어요", f"{stored.title}\n{clip(first)}",
                               f"/?c={stored.id}", stored.id)
        self.push.spawn(self.push.notify_endpoint(owner, endpoint, "answer", payload, topic=stored.id))

    async def _open(self, conversation_id: str | None, owner: str, question: str) -> Conversation:
        stored = await self.conversations.load(conversation_id, owner) if conversation_id else None
        if stored is None:
            # 없는 id나 남의 대화 id면 새 대화로 시작한다(남의 기록은 읽지도 잇지도 않는다)
            stored = StoredConversation(id=new_id(), owner=owner, title=make_title(question))
        session = self.llm.start(_system_prompt(), self.registry.specs(), stored.llm_state or None)
        pending = [ToolCall(name=c["name"], args=c.get("args") or {}, id=c.get("id")) for c in stored.pending_calls]
        return Conversation(stored=stored, session=session, pending_calls=pending)

    async def _command(self, conv: Conversation, text: str, ctx: ToolContext) -> ChatResponse:
        """채팅 명령어: 모델을 부르지 않는다. 기록에는 남겨서 이어지는 자유 질문이 흐름을 알게 한다."""
        name, result = await commands.run_command(text, ctx, self.registry)
        if conv.pending_calls:
            # 10회 제한으로 멈춘 호출에는 응답이 있어야 기록이 이어진다
            conv.session.record_tool_results(
                [(c, {"paused": "사용자가 다른 명령을 실행했어요"}) for c in conv.pending_calls], "멈춘 작업은 건너뛰었어요.")
            conv.pending_calls = []
        conv.session.record_exchange(_user_message(text, ctx), result.reply or "")
        used = [] if name in ("help", "unknown") else [name]
        return ChatResponse(answer=result.reply or "", blocks=result.blocks, used_tools=used)

    async def _answer(self, conv: Conversation, question: str, ctx: ToolContext) -> ChatResponse:
        session = conv.session
        blocks: list[dict] = []
        used_tools: list[str] = []

        if conv.pending_calls:
            # 지난번에 10회 제한으로 멈추며 실행하지 않은 호출이 있다. 모델은 그 응답을 기다리고 있으므로
            # "실행하지 않았다"는 결과에 사용자의 답을 실어 보낸다. 모델이 이어 갈지 스스로 정한다.
            paused = [(call, {"paused": "사용자에게 계속할지 묻느라 실행하지 않았어요",
                              "userReply": _user_message(question, ctx)})
                      for call in conv.pending_calls]
            conv.pending_calls = []
            turn = await session.send_tool_results(paused)
        else:
            turn = await session.send_user(_user_message(question, ctx))

        for _ in range(MAX_ITERATIONS):
            if not turn.calls:
                return ChatResponse(answer=turn.text, blocks=blocks, used_tools=used_tools)

            results = []
            replies: list[str | None] = []
            for call in turn.calls:
                result = await self._run_tool(call.name, call.args, ctx)
                used_tools.append(call.name)
                blocks.extend(result.blocks)
                results.append((call, result.for_llm))
                replies.append(result.reply)

            if all(replies):
                # 화면 블록으로 답이 끝났다. 모델을 다시 부르지 않고 기록만 남긴다.
                answer = "\n".join(dict.fromkeys(replies))
                session.record_tool_results(results, answer)
                return ChatResponse(answer=answer, blocks=blocks, used_tools=used_tools)
            turn = await session.send_tool_results(results)

        conv.pending_calls = list(turn.calls)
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
