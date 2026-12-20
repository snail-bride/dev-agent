"""사람끼리 대화(가족 채팅). 로그인한 사람(X-Forwarded-Email)만 쓰고, 방 참여자만 읽고 쓴다.

참여자가 아니면 방이 있는지도 알려 주지 않고 404다.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.deps import get_room_service
from app.rooms.service import RoomService
from app.rooms.store import RoomMessage

router = APIRouter()

MAX_TEXT = 2000


async def current_user(
        x_forwarded_email: Annotated[str | None, Header()] = None,
        service: RoomService = Depends(get_room_service),
) -> str:
    if not x_forwarded_email:
        raise HTTPException(status_code=401, detail="로그인이 필요해요")
    await service.store.touch_user(x_forwarded_email)  # 한 번이라도 들어온 사람만 목록에 보인다
    return x_forwarded_email


def _name(email: str | None) -> str | None:
    return email.split("@")[0] if email else None


def _msg(m: RoomMessage, me: str) -> dict:
    return {
        "id": m.id, "sender": m.sender, "sender_name": _name(m.sender), "mine": m.sender == me,
        "content": m.content, "blocks": m.blocks, "used_tools": m.used_tools,
        "ran_by": m.ran_by, "ran_by_name": _name(m.ran_by), "created_at": m.created_at,
    }


class OpenRoom(BaseModel):
    with_: str = Field(alias="with")  # 'with'는 파이썬 예약어라 alias로 받는다


class SendMessage(BaseModel):
    text: str


@router.get("/people", summary="대화할 수 있는 사람들")
async def people(me: str = Depends(current_user), service: RoomService = Depends(get_room_service)) -> list[dict]:
    return [{"email": p["email"], "name": _name(p["email"]), "room_id": p["room_id"], "last": p["last"]}
            for p in await service.people(me)]


@router.post("/rooms", summary="1:1 방 열기(있으면 그 방)")
async def open_room(body: OpenRoom, me: str = Depends(current_user),
                    service: RoomService = Depends(get_room_service)) -> dict:
    room_id = await service.open(me, body.with_)
    if room_id is None:
        raise HTTPException(status_code=404, detail="대화할 사람을 찾을 수 없어요")
    return {"id": room_id}


@router.get("/rooms/{room_id}/messages", summary="방의 글 받아 오기(after 뒤의 것만)")
async def get_messages(room_id: str, after: int | None = None, active: int = 0, me: str = Depends(current_user),
                       service: RoomService = Depends(get_room_service)) -> dict:
    # active=1: 화면에 포커스가 있고 최근 60초 안에 입력이 있었다(쓰는 중). 이때 받아 간 글은 알림을 보내지 않는다
    msgs = await service.messages(room_id, me, after, bool(active))
    if msgs is None:
        raise HTTPException(status_code=404, detail="대화방을 찾을 수 없어요")
    members = await service.store.members(room_id) or []
    return {"id": room_id, "members": members, "messages": [_msg(m, me) for m in msgs]}


@router.post("/rooms/{room_id}/messages", summary="방에 글 보내기(/로 시작하면 명령어)")
async def send_message(room_id: str, body: SendMessage, me: str = Depends(current_user),
                       service: RoomService = Depends(get_room_service)) -> dict:
    text = body.text.strip()
    if not text or len(text) > MAX_TEXT:
        raise HTTPException(status_code=400, detail="글은 1~2000자로 써 주세요")
    saved = await service.send(room_id, me, text)
    if saved is None:
        raise HTTPException(status_code=404, detail="대화방을 찾을 수 없어요")
    return {"messages": [_msg(m, me) for m in saved]}
