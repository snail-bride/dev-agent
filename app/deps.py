from __future__ import annotations

from fastapi import Request

from app.agent.service import AgentService
from app.rooms.service import RoomService


def get_agent_service(request: Request) -> AgentService:
    return request.app.state.agent_service


def get_room_service(request: Request) -> RoomService:
    return request.app.state.room_service
