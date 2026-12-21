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
import re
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
    id: int | None = None         # 저장소가 붙인다. 공유 링크가 이 id로 메시지를 가리킨다


# ---- 공유 링크 -----------------------------------------------------------------
# 에이전트 답 하나를 그 순간 그대로 복사해 두고, 추측할 수 없는 토큰으로 로그인 없이 보여 준다.
# 사진은 복사하지 않는다("사진은 dev-agent에 저장하지 않는다"). 모자이크 사진은 볼 때마다 blur에서 받아 오므로
# blur가 지우면(24시간) 링크에서도 사라진다(2026-12-11 사용자 결정). 대화를 지우면 그 대화의 링크도 사라진다.

SHARE_DAYS = (1, 7, 30)
# dev-agent의 모자이크 미리보기 경로(app/tools/blur.py preview_path). 이 모양인 사진만 공유한다
BLUR_PREVIEW = re.compile(r"^/blur/jobs/([A-Za-z0-9_-]{1,64})/files/([A-Za-z0-9_-]{1,64})/preview$")
DEFAULT_SHARE_DAYS = 7


def new_share_token() -> str:
    return secrets.token_urlsafe(32)  # 256비트. 하나씩 맞혀 보는 것으로는 찾을 수 없다


def snapshot_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """공유 화면에 넣을 블록만 남긴다. 받는 사람은 로그인하지 않은 바깥 사람이다.

    - image: dev-agent 미리보기 경로(src)와 caption만 남긴다. 공개 화면은 토큰 경로로 바꿔 내보내고
      볼 때마다 링크 만든 사람 자격으로 blur에서 받는다. 확인 전 사진도 넣는다(사용자 결정, 화면이 표시한다).
      blur 확인 화면으로 가는 link는 지운다.
    - link: 뺀다. 홈랩 앱 화면(로그인 필요)으로 가는 주소라 바깥 사람은 열지 못하고 주소만 드러난다.
    - chart: 그대로 두되 홈랩 화면으로 가는 link만 지운다.
    - table: 그대로 두되 sql은 지운다(DB 구조를 바깥에 보일 이유가 없다).
    - 모르는 블록: 뺀다. 새 블록이 생기면 공개해도 되는지 정한 뒤에 여기에 넣는다.
    """
    out = []
    for b in blocks:
        kind = b.get("type")
        if kind == "image":
            if BLUR_PREVIEW.match(str(b.get("src") or "")):
                out.append({"type": "image", "src": b["src"], "caption": b.get("caption") or ""})
        elif kind == "chart":
            out.append({k: v for k, v in b.items() if k != "link"})
        elif kind == "table":
            out.append({k: v for k, v in b.items() if k != "sql"})
    return out


@dataclass
class ShareSnapshot:
    """공유 화면에 보이는 것 전부."""
    question: str                 # 이 답 바로 앞의 사용자 질문
    content: str
    blocks: list[dict[str, Any]]
    answered_at: dt.datetime | None


def make_snapshot(question: str, agent: ChatMessage) -> ShareSnapshot:
    return ShareSnapshot(question, agent.content, snapshot_blocks(agent.blocks), agent.created_at)


def find_snapshot(messages: list[ChatMessage], message_id: int) -> ShareSnapshot | None:
    """대화의 메시지 중 message_id인 에이전트 답을 스냅숏으로. 없거나 사용자 메시지면 None."""
    for i, m in enumerate(messages):
        if m.id == message_id:
            if m.role != "agent":
                return None
            question = next((p.content for p in reversed(messages[:i]) if p.role == "user"), "")
            return make_snapshot(question, m)
    return None


class ConversationRepo(Protocol):
    async def load(self, conversation_id: str, owner: str) -> StoredConversation | None: ...

    async def save_turn(self, conv: StoredConversation, user: ChatMessage, agent: ChatMessage) -> None:
        """대화를 만들거나 LLM 상태를 바꾸고, 이번 주고받음 두 개를 붙인다. 한 트랜잭션이다."""

    async def list(self, owner: str) -> list[dict[str, Any]]:
        """[{id, title, updated_at}] 최근 것부터."""

    async def messages(self, conversation_id: str, owner: str) -> list[ChatMessage] | None: ...

    async def delete(self, conversation_id: str, owner: str) -> bool:
        """대화와 그 대화의 공유 링크를 지운다."""

    async def find_message(self, message_id: int, owner: str) -> tuple[str, ShareSnapshot] | None:
        """내 대화의 에이전트 답 하나를 (conversation_id, 스냅숏)으로. 남의 것이면 None."""

    async def create_share(self, owner: str, conversation_id: str, message_id: int,
                           snapshot: ShareSnapshot, expires_at: dt.datetime) -> str:
        """스냅숏을 저장하고 토큰을 돌려준다."""

    async def list_shares(self, owner: str) -> list[dict[str, Any]]:
        """살아 있는(끊기지 않고 만료되지 않은) 내 링크. [{token, title, question, created_at, expires_at}] 최근 것부터."""

    async def revoke_share(self, token: str, owner: str) -> bool: ...

    async def get_share(self, token: str) -> dict[str, Any] | None:
        """공개 화면용 {question, content, blocks, answered_at, expires_at, owner}.
        끊겼거나 만료됐거나 없으면 None(셋을 구분하지 않는다). owner는 사진을 blur에서 받을 때만 쓰고 밖에 내보내지 않는다."""


class MemoryConversationRepo:
    """CHAT_DB_DSN이 없을 때. 프로세스가 끝나면 사라진다."""

    def __init__(self):
        self._convs: dict[str, StoredConversation] = {}
        self._messages: dict[str, list[ChatMessage]] = {}
        self._updated: dict[str, dt.datetime] = {}
        self._shares: dict[str, dict[str, Any]] = {}
        self._next_message_id = 1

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
        for m in (user, agent):
            m.id = self._next_message_id
            self._next_message_id += 1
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
        self._shares = {t: s for t, s in self._shares.items() if s["conversation_id"] != conversation_id}
        return True

    async def find_message(self, message_id: int, owner: str) -> tuple[str, ShareSnapshot] | None:
        for conv_id, msgs in self._messages.items():
            if self._convs[conv_id].owner == owner and any(m.id == message_id for m in msgs):
                snap = find_snapshot(msgs, message_id)
                return (conv_id, snap) if snap else None
        return None

    async def create_share(self, owner: str, conversation_id: str, message_id: int,
                           snapshot: ShareSnapshot, expires_at: dt.datetime) -> str:
        token = new_share_token()
        self._shares[token] = {
            "token": token, "owner": owner, "conversation_id": conversation_id, "message_id": message_id,
            "title": self._convs[conversation_id].title, "question": snapshot.question,
            "content": snapshot.content, "blocks": list(snapshot.blocks), "answered_at": snapshot.answered_at,
            "created_at": dt.datetime.now(dt.timezone.utc), "expires_at": expires_at, "revoked_at": None,
        }
        return token

    def _alive(self, s: dict[str, Any]) -> bool:
        return s["revoked_at"] is None and s["expires_at"] > dt.datetime.now(dt.timezone.utc)

    async def list_shares(self, owner: str) -> list[dict[str, Any]]:
        mine = [s for s in self._shares.values() if s["owner"] == owner and self._alive(s)]
        mine.sort(key=lambda s: s["created_at"], reverse=True)
        return [{k: s[k] for k in ("token", "title", "question", "created_at", "expires_at")} for s in mine]

    async def revoke_share(self, token: str, owner: str) -> bool:
        s = self._shares.get(token)
        if s is None or s["owner"] != owner or s["revoked_at"] is not None:
            return False
        s["revoked_at"] = dt.datetime.now(dt.timezone.utc)
        return True

    async def get_share(self, token: str) -> dict[str, Any] | None:
        s = self._shares.get(token)
        if s is None or not self._alive(s):
            return None
        return {k: s[k] for k in ("question", "content", "blocks", "answered_at", "expires_at", "owner")}
