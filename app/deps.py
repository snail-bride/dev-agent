from __future__ import annotations

from fastapi import Request

from app.agent.service import AgentService
from app.push.sender import PushSender
from app.rooms.service import RoomService


def get_agent_service(request: Request) -> AgentService:
    return request.app.state.agent_service


def get_room_service(request: Request) -> RoomService:
    return request.app.state.room_service


def get_push(request: Request) -> PushSender | None:
    # VAPID 키가 없거나 시작할 때 확인이 실패하면 None(알림 기능 전체가 꺼짐)
    return getattr(request.app.state, "push", None)
