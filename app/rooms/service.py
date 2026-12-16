"""사람끼리 대화방 서비스: 참여자 확인, 글 저장, 방에서 허용된 명령어 실행.

AI 대화(AgentService)와 별개다. 명령어 결과는 방의 모두가 보므로 ToolContext.audience에 참여자 전원을 넣는다.
"""
from __future__ import annotations

import logging
from typing import Any

from app.agent.commands import run_room_command
from app.agent.tools import ToolContext, ToolRegistry
from app.rooms.store import RoomMessage, RoomStore

logger = logging.getLogger(__name__)

# 도구가 아니라 안내/거절이라 used_tools에 넣지 않는 이름
NON_TOOL_RESULTS = {"help", "unknown", "blocked"}

# 명령어가 예외로 끝났을 때 방에 남기는 안내. 보낸 글은 이미 저장됐으니 500 대신 이걸 돌려준다.
COMMAND_FAILED = "명령어를 실행하다 문제가 생겼어요. 잠시 뒤 다시 해 주세요."


class RoomService:
    def __init__(self, store: RoomStore, registry: ToolRegistry) -> None:
        self.store = store
        self.registry = registry

    async def people(self, me: str) -> list[dict[str, Any]]:
        return await self.store.people(me)

    async def open(self, me: str, other: str) -> str | None:
        return await self.store.open_pair(me, other)

    async def _members_with(self, room_id: str, me: str) -> list[str] | None:
        # MemoryRoomStore는 없는 방에도 add를 받아 주므로, 저장 전에 늘 여기서 참여자인지 본다
        members = await self.store.members(room_id)
        if members is None or me not in members:
            return None
        return members

    async def messages(self, room_id: str, me: str, after: int | None) -> list[RoomMessage] | None:
        if await self._members_with(room_id, me) is None:
            return None
        return await self.store.messages(room_id, after)

    async def send(self, room_id: str, me: str, text: str) -> list[RoomMessage] | None:
        members = await self._members_with(room_id, me)
        if members is None:
            return None
        # 잠금이나 트랜잭션을 명령어 실행 내내 잡지 않는다. 보낸 글을 먼저 저장하고(호출마다 커밋),
        # 실행하는 동안 다른 사람의 글이 들어올 수 있게 둔 뒤 결과를 따로 저장한다.
        saved = [await self.store.add(RoomMessage(room_id=room_id, sender=me, content=text))]
        if text.startswith("/"):
            try:
                tool, result = await run_room_command(text, ToolContext(me, audience=tuple(members)), self.registry)
            except Exception:
                logger.exception("방 명령어 실행 실패: room=%s text=%s", room_id, text)
                saved.append(await self.store.add(RoomMessage(
                    room_id=room_id, sender=None, content=COMMAND_FAILED, used_tools=[], ran_by=me)))
                return saved
            saved.append(await self.store.add(RoomMessage(
                room_id=room_id, sender=None, content=result.reply or "", blocks=result.blocks,
                used_tools=[] if tool in NON_TOOL_RESULTS else [tool], ran_by=me)))
        return saved
