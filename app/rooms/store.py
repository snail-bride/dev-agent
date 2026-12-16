"""사람끼리 대화방 저장소: 모델, Protocol, 메모리 구현.

AI 대화(conversations, messages)와는 별개 테이블/저장소다. 1:1 방은 두 사람 조합당 하나만 둔다.
"""
from __future__ import annotations

import copy
import datetime as dt
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from app.agent.conversations import new_id


@dataclass
class RoomMessage:
    room_id: str
    sender: str | None              # 보낸 사람 email. 하모하모 결과면 None
    content: str
    blocks: list[dict[str, Any]] = field(default_factory=list)
    used_tools: list[str] = field(default_factory=list)
    ran_by: str | None = None       # 하모하모 결과일 때 명령어를 친 사람
    id: int | None = None
    created_at: dt.datetime | None = None


class RoomStore(Protocol):
    async def touch_user(self, email: str) -> None: ...          # chat_users에 넣거나 last_seen 갱신
    async def people(self, me: str) -> list[dict[str, Any]]: ... # [{email, room_id|None, last: {content, created_at}|None}], 나 제외, 최근 메시지 순 → 이름 순
    async def open_pair(self, me: str, other: str) -> str | None: ...  # 1:1 방 id. other가 나거나 chat_users에 없으면 None
    async def members(self, room_id: str) -> list[str] | None: ...     # 방이 없으면 None
    async def add(self, msg: RoomMessage) -> RoomMessage: ...          # id, created_at을 채워 돌려준다. 호출마다 따로 커밋
    async def messages(self, room_id: str, after: int | None, limit: int = 100) -> list[RoomMessage]: ...
    # after가 None이면 최근 limit개, 있으면 id > after인 것 limit개. 늘 id 오름차순


def pair_key(a: str, b: str) -> str:
    return "\n".join(sorted([a, b]))


class MemoryRoomStore:
    """테스트와 DB 없는 개발용. 반환값은 복사본이라 호출 쪽이 고쳐도 저장값은 그대로다."""

    def __init__(self) -> None:
        self._users: set[str] = set()
        self._rooms: dict[str, list[str]] = {}      # room_id -> 정렬된 멤버
        self._pairs: dict[str, str] = {}            # pair_key -> room_id
        self._messages: list[RoomMessage] = []
        self._next_id = 1

    async def touch_user(self, email: str) -> None:
        self._users.add(email)

    async def people(self, me: str) -> list[dict[str, Any]]:
        out = []
        for email in self._users - {me}:
            rid = self._pairs.get(pair_key(me, email))
            last = None
            if rid:
                msgs = [m for m in self._messages if m.room_id == rid]
                if msgs:
                    last = {"content": msgs[-1].content, "created_at": msgs[-1].created_at, "_id": msgs[-1].id}
            out.append({"email": email, "room_id": rid, "last": last})
        # 최근 메시지가 있는 사람 먼저(새 것부터), 나머지는 이름 순
        out.sort(key=lambda p: (p["last"] is None, -(p["last"]["_id"] if p["last"] else 0), p["email"]))
        for p in out:
            if p["last"]:
                p["last"].pop("_id")
        return out

    async def open_pair(self, me: str, other: str) -> str | None:
        if me == other or me not in self._users or other not in self._users:
            return None
        key = pair_key(me, other)
        rid = self._pairs.get(key)
        if rid is None:
            rid = new_id()
            self._pairs[key] = rid
            self._rooms[rid] = sorted([me, other])
        return rid

    async def members(self, room_id: str) -> list[str] | None:
        m = self._rooms.get(room_id)
        return list(m) if m is not None else None

    async def add(self, msg: RoomMessage) -> RoomMessage:
        saved = replace(copy.deepcopy(msg), id=self._next_id, created_at=dt.datetime.now(dt.timezone.utc))
        self._next_id += 1
        self._messages.append(saved)
        return copy.deepcopy(saved)

    async def messages(self, room_id: str, after: int | None, limit: int = 100) -> list[RoomMessage]:
        msgs = [m for m in self._messages if m.room_id == room_id]
        if after is None:
            msgs = msgs[-limit:]
        else:
            msgs = [m for m in msgs if m.id > after][:limit]
        return [copy.deepcopy(m) for m in msgs]
