"""대화 기록 저장소. 기한 없이 보관한다(2026-12-11 사용자 결정).

대화 하나에 두 가지를 저장한다.
- 화면 메시지(messages): 사용자 질문, 에이전트 답, 블록(표·차트·링크), 사용한 도구, 사진 장수. 사진 자체는 저장하지 않는다.
- LLM 상태(llm_state): 대화를 이어 가기 위한 모델 대화 기록(JSON)과 10회 제한으로 멈춘 호출.

요청마다 저장소에서 읽어 세션을 되살리고, 성공하면 저장한다. 실패하면 저장하지 않아서
"호출만 있고 결과가 없는" 기록이 남지 않는다. 파드가 재시작돼도 대화가 이어진다.
대화는 만든 사용자(email)만 읽고 이어 가고 지울 수 있다.

CHAT_DB_DSN이 있으면 Postgres(conversations_pg.py), 없으면 메모리(로컬 실행과 테스트)를 쓴다.
"""
from __future__ import annotations

import datetime as dt
import secrets
from dataclasses import dataclass, field
from typing import Any, Protocol

TITLE_LIMIT = 40


def new_id() -> str:
    return secrets.token_urlsafe(16)


def make_title(question: str) -> str:
    title = " ".join(question.split())
    return title if len(title) <= TITLE_LIMIT else title[:TITLE_LIMIT] + "…"


@dataclass
class StoredConversation:
    id: str
    owner: str
    title: str
    llm_state: list[dict[str, Any]] = field(default_factory=list)
    pending_calls: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ChatMessage:
    role: str                     # "user" | "agent"
    content: str
    blocks: list[dict[str, Any]] = field(default_factory=list)
    used_tools: list[str] = field(default_factory=list)
    image_count: int = 0
    created_at: dt.datetime | None = None


class ConversationRepo(Protocol):
    async def load(self, conversation_id: str, owner: str) -> StoredConversation | None: ...

    async def save_turn(self, conv: StoredConversation, user: ChatMessage, agent: ChatMessage) -> None:
        """대화를 만들거나 LLM 상태를 바꾸고, 이번 주고받음 두 개를 붙인다. 한 트랜잭션이다."""

    async def list(self, owner: str) -> list[dict[str, Any]]:
        """[{id, title, updated_at}] 최근 것부터."""

    async def messages(self, conversation_id: str, owner: str) -> list[ChatMessage] | None: ...

    async def delete(self, conversation_id: str, owner: str) -> bool: ...


class MemoryConversationRepo:
    """CHAT_DB_DSN이 없을 때. 프로세스가 끝나면 사라진다."""

    def __init__(self):
        self._convs: dict[str, StoredConversation] = {}
        self._messages: dict[str, list[ChatMessage]] = {}
        self._updated: dict[str, dt.datetime] = {}

    async def load(self, conversation_id: str, owner: str) -> StoredConversation | None:
        conv = self._convs.get(conversation_id)
        if conv is None or conv.owner != owner:
            return None
        # 호출하는 쪽이 고쳐도 저장된 값이 바뀌지 않게 복사한다(Postgres와 같은 동작)
        return StoredConversation(conv.id, conv.owner, conv.title, list(conv.llm_state), list(conv.pending_calls))

    async def save_turn(self, conv: StoredConversation, user: ChatMessage, agent: ChatMessage) -> None:
        existing = self._convs.get(conv.id)
        if existing is not None and existing.owner != conv.owner:
            raise PermissionError("다른 사용자의 대화예요")
        now = dt.datetime.now(dt.timezone.utc)
        self._convs[conv.id] = StoredConversation(conv.id, conv.owner, conv.title,
                                                  list(conv.llm_state), list(conv.pending_calls))
        user.created_at = agent.created_at = now
        self._messages.setdefault(conv.id, []).extend([user, agent])
        self._updated[conv.id] = now

    async def list(self, owner: str) -> list[dict[str, Any]]:
        mine = [c for c in self._convs.values() if c.owner == owner]
        mine.sort(key=lambda c: self._updated[c.id], reverse=True)
        return [{"id": c.id, "title": c.title, "updated_at": self._updated[c.id]} for c in mine]

    async def messages(self, conversation_id: str, owner: str) -> list[ChatMessage] | None:
        conv = self._convs.get(conversation_id)
        if conv is None or conv.owner != owner:
            return None
        return list(self._messages.get(conversation_id, []))

    async def delete(self, conversation_id: str, owner: str) -> bool:
        conv = self._convs.get(conversation_id)
        if conv is None or conv.owner != owner:
            return False
        del self._convs[conversation_id]
        self._messages.pop(conversation_id, None)
        self._updated.pop(conversation_id, None)
        return True
