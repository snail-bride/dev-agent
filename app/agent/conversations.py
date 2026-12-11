"""대화 이어가기: 대화 id → LLM 세션(대화 기록 포함)을 서버 메모리에 둔다.

계획 3단계: 처음에는 서버 메모리, 필요하면 Valkey로 옮긴다.
- 대화는 만든 사용자(email)만 이어 갈 수 있다. 다른 사람이 id를 알아도 새 대화가 된다.
- 오래 안 쓴 대화는 지운다(TTL). 개수가 넘치면 가장 오래 안 쓴 것부터 지운다.
- 파드가 재시작되면 대화는 사라진다. 화면은 새 id를 받아 새 대화로 이어 간다.
"""
from __future__ import annotations

import asyncio
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass, field

from app.llm.base import ChatSession, ToolCall

TTL_SECONDS = 2 * 60 * 60
MAX_CONVERSATIONS = 500


@dataclass
class Conversation:
    id: str
    owner: str | None
    session: ChatSession
    last_used: float
    # 같은 대화에 요청 두 개가 겹치면 기록 순서가 꼬인다. 한 번에 하나씩 처리한다.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # 10회 제한으로 멈췄을 때 모델이 부르려던 호출. 다음 사용자 메시지와 함께 응답한다.
    pending_calls: list[ToolCall] = field(default_factory=list)


class ConversationStore:
    def __init__(self, ttl: float = TTL_SECONDS, max_size: int = MAX_CONVERSATIONS, clock=time.monotonic):
        self._ttl = ttl
        self._max = max_size
        self._clock = clock
        self._items: OrderedDict[str, Conversation] = OrderedDict()

    def get(self, conversation_id: str | None, owner: str | None) -> Conversation | None:
        self._expire()
        conv = self._items.get(conversation_id) if conversation_id else None
        if conv is None or conv.owner != owner:
            return None
        conv.last_used = self._clock()
        self._items.move_to_end(conv.id)
        return conv

    def create(self, owner: str | None, session: ChatSession) -> Conversation:
        self._expire()
        conv = Conversation(id=secrets.token_urlsafe(16), owner=owner, session=session, last_used=self._clock())
        self._items[conv.id] = conv
        while len(self._items) > self._max:
            self._items.popitem(last=False)
        return conv

    def discard(self, conversation_id: str) -> None:
        self._items.pop(conversation_id, None)

    def __len__(self) -> int:
        return len(self._items)

    def _expire(self) -> None:
        cutoff = self._clock() - self._ttl
        while self._items:
            oldest = next(iter(self._items.values()))
            if oldest.last_used >= cutoff:
                break
            self._items.popitem(last=False)
