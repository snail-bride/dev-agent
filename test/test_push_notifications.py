"""답 완료(질문한 기기로만)와 가족 채팅(보고 있던 사람 빼고) 알림."""
import asyncio

import pytest
from starlette.testclient import TestClient

from app.agent.service import AgentService
from app.agent.tools import ToolContext, ToolRegistry
from app.deps import get_room_service
from app.llm.base import LLMTurn
from app.main import app
from app.push.sender import PushSender
from app.push.store import MemoryPushStore, Subscription
from app.rooms.service import RoomService
from app.rooms.store import MemoryRoomStore
from test.conftest import FakeChatLLM
from test.test_push_sender import SUBJECT, FakeSend, _keys


def _ep(n):
    return f"https://fcm.googleapis.com/fcm/send/{n}"


@pytest.fixture
def send():
    return FakeSend()


@pytest.fixture
def push(send):
    store = MemoryPushStore()
    for email, n in (("me@x", 1), ("me@x", 2), ("w@x", 3)):
        asyncio.run(store.upsert(Subscription(_ep(n), email, "p", "k")))  # 메모리 저장소라 루프에 묶이지 않는다
    return PushSender(store, _keys()[0], SUBJECT, send=send)


def _agent(push, turns=None):
    return AgentService(llm=FakeChatLLM(turns or [LLMTurn(text="첫 줄 답\n둘째 줄")]), registry=ToolRegistry(), push=push)


# ---- 답 완료 -------------------------------------------------------------------

@pytest.mark.asyncio
async def test_answer_push_to_question_device_only(push, send):
    res = await _agent(push).answer("이번 달 얼마 썼어?", ToolContext("me@x"), push_endpoint=_ep(2))
    await push.drain()
    assert [c["endpoint"] for c in send.calls] == [_ep(2)]
    c = send.calls[0]
    assert c["data"] == {"kind": "answer", "title": "하모하모 답이 왔어요", "body": "이번 달 얼마 썼어?\n첫 줄 답",
                         "url": f"/?c={res.conversation_id}", "tag": res.conversation_id}
    assert c["headers"]["Topic"] == res.conversation_id


@pytest.mark.asyncio
async def test_answer_push_skips_foreign_endpoint(push, send):
    await _agent(push).answer("질문", ToolContext("me@x"), push_endpoint=_ep(3))  # w@x의 구독
    await push.drain()
    assert send.calls == []


@pytest.mark.asyncio
async def test_answer_push_respects_pref_and_missing_field(push, send):
    await _agent(push).answer("질문", ToolContext("me@x"))
    await push.store.set_prefs("me@x", {"answer": False})
    await _agent(push).answer("질문", ToolContext("me@x"), push_endpoint=_ep(1))
    await _agent(push).answer("질문", ToolContext(None), push_endpoint=_ep(1))
    await push.drain()
    assert send.calls == []


@pytest.mark.asyncio
async def test_command_answer_also_pushes(push, send):
    await _agent(push).answer("/도움말", ToolContext("me@x"), push_endpoint=_ep(1))
    await push.drain()
    assert [c["endpoint"] for c in send.calls] == [_ep(1)]


def test_agent_api_passes_push_endpoint(push, send):
    from app.deps import get_agent_service
    service = _agent(push)
    seen = {}
    orig = service.answer

    async def spy(question, ctx=None, conversation_id=None, push_endpoint=None):
        seen["ep"] = push_endpoint
        return await orig(question, ctx, conversation_id, push_endpoint)

    service.answer = spy
    app.dependency_overrides[get_agent_service] = lambda: service
    try:
        r = TestClient(app).post("/agent", data={"question": "안녕", "push_endpoint": _ep(1)},
                                 headers={"X-Forwarded-Email": "me@x"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200 and seen["ep"] == _ep(1)


# ---- 가족 채팅 -----------------------------------------------------------------

async def _room(push):
    store = MemoryRoomStore()
    for e in ("me@x", "w@x"):
        await store.touch_user(e)
    service = RoomService(store, ToolRegistry(), push=push, notify_delay=0)
    return service, await store.open_pair("me@x", "w@x")


@pytest.mark.asyncio
async def test_room_push_to_other_member_not_sender(push, send):
    service, rid = await _room(push)
    await service.send(rid, "me@x", "저녁 뭐 먹어?")
    await push.drain()
    assert [c["endpoint"] for c in send.calls] == [_ep(3)]
    assert send.calls[0]["data"] == {"kind": "room", "title": "me", "body": "저녁 뭐 먹어?",
                                     "url": f"/?room={rid}", "tag": rid}
    assert send.calls[0]["headers"]["Topic"] == rid


@pytest.mark.asyncio
async def test_room_push_skipped_for_active_reader(push, send):
    service, rid = await _room(push)
    service.notify_delay = 0.05
    await service.send(rid, "me@x", "하나")
    await service.messages(rid, "w@x", None, active=True)  # 5초 안에 쓰는 중인 화면이 받아 감
    await push.drain()
    assert send.calls == []

    await service.send(rid, "me@x", "둘")
    await service.messages(rid, "w@x", None, active=False)  # 열려만 있고 쓰는 중이 아님
    await push.drain()
    assert [c["data"]["body"] for c in send.calls] == ["둘"]


@pytest.mark.asyncio
async def test_room_command_sends_one_push_judged_by_last_id(push, send):
    service, rid = await _room(push)
    service.notify_delay = 0.05
    saved = await service.send(rid, "me@x", "/도움말")
    assert len(saved) == 2
    # 상대가 보낸 글까지만 받아 가고 결과는 아직 → 알림이 간다(하나만)
    service._seen[(rid, "w@x")] = saved[0].id
    await push.drain()
    assert len(send.calls) == 1 and send.calls[0]["data"]["body"] == "/도움말"


def test_rooms_api_passes_active_flag(push):
    store = MemoryRoomStore()
    service = RoomService(store, ToolRegistry(), push=push)
    calls = []
    orig = service.messages

    async def spy(room_id, me, after, active=False):
        calls.append(active)
        return await orig(room_id, me, after, active)

    service.messages = spy
    app.dependency_overrides[get_room_service] = lambda: service
    try:
        c = TestClient(app)
        c.get("/people", headers={"X-Forwarded-Email": "w@x"})
        c.get("/people", headers={"X-Forwarded-Email": "me@x"})
        rid = c.post("/rooms", json={"with": "w@x"}, headers={"X-Forwarded-Email": "me@x"}).json()["id"]
        c.get(f"/rooms/{rid}/messages?after=0&active=1", headers={"X-Forwarded-Email": "me@x"})
        c.get(f"/rooms/{rid}/messages?after=0", headers={"X-Forwarded-Email": "me@x"})
    finally:
        app.dependency_overrides.clear()
    assert calls == [True, False]
