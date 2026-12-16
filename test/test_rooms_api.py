"""사람끼리 대화 API: 목록, 방 열기, 보내기, 받아 오기. 메모리 저장소와 spy 도구로 돈다."""
import asyncio

import pytest
from starlette.testclient import TestClient

from app.agent.tools import Tool, ToolContext, ToolRegistry, ToolResult
from app.deps import get_room_service
from app.main import app
from app.rooms.service import RoomService
from app.rooms.store import MemoryRoomStore

ME = {"X-Forwarded-Email": "me@x"}
W = {"X-Forwarded-Email": "w@x"}
C = {"X-Forwarded-Email": "c@x"}

TABLE = {"type": "table", "title": "카드", "columns": ["가게", "금액"], "rows": [["편의점", 3200]], "sql": "SELECT 1"}


def _registry(calls, gate: asyncio.Event | None = None):
    async def card(args, ctx):
        calls.append(("card_payments", args, ctx))
        return ToolResult(for_llm={}, blocks=[TABLE], reply="최근 7일 카드 결제 1건")

    async def climate(args, ctx):
        calls.append(("climate", args, ctx))
        if gate is not None:
            await gate.wait()
        return ToolResult(for_llm={}, reply="온습도예요")

    empty = {"type": "object", "properties": {}}
    return ToolRegistry([Tool("card_payments", "카드", empty, card), Tool("climate", "온습도", empty, climate)])


@pytest.fixture
def calls():
    return []


@pytest.fixture
def store():
    return MemoryRoomStore()


@pytest.fixture
def client(store, calls):
    service = RoomService(store, _registry(calls))
    app.dependency_overrides[get_room_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


def _open(client, me=ME, other="w@x"):
    client.get("/people", headers=W)  # 상대가 한 번 들어와야 목록에 보인다
    client.get("/people", headers=me)
    res = client.post("/rooms", json={"with": other}, headers=me)
    assert res.status_code == 200
    return res.json()["id"]


def test_people_lists_others_after_they_visit(client):
    client.get("/people", headers=W)
    assert client.get("/people", headers=ME).json() == [{"email": "w@x", "name": "w", "room_id": None, "last": None}]


def test_open_room_rejects_self_and_unknown(client):
    client.get("/people", headers=ME)
    assert client.post("/rooms", json={"with": "me@x"}, headers=ME).status_code == 404
    res = client.post("/rooms", json={"with": "nobody@x"}, headers=ME)
    assert res.status_code == 404 and res.json() == {"detail": "대화할 사람을 찾을 수 없어요"}
    assert client.post("/rooms", json={"with": "w@x"}).status_code == 401


def test_text_goes_to_other_member(client, calls):
    rid = _open(client)
    res = client.post(f"/rooms/{rid}/messages", json={"text": "저녁 뭐 먹어?"}, headers=ME)
    assert res.status_code == 200 and len(res.json()["messages"]) == 1
    body = client.get(f"/rooms/{rid}/messages", headers=W).json()
    assert body["id"] == rid and body["members"] == ["me@x", "w@x"]
    [msg] = body["messages"]
    assert msg["mine"] is False and msg["sender_name"] == "me" and msg["content"] == "저녁 뭐 먹어?"
    assert set(msg) == {"id", "sender", "sender_name", "mine", "content", "blocks", "used_tools", "ran_by",
                        "ran_by_name", "created_at"}
    assert calls == []  # 평범한 글은 도구를 돌리지 않는다


def test_command_result_is_shared(client, calls):
    rid = _open(client)
    res = client.post(f"/rooms/{rid}/messages", json={"text": "/가계부"}, headers=ME).json()["messages"]
    assert [m["content"] for m in res] == ["/가계부", "최근 7일 카드 결제 1건"]
    result = res[1]
    assert result["sender"] is None and result["ran_by"] == "me@x" and result["ran_by_name"] == "me"
    assert result["used_tools"] == ["card_payments"] and result["blocks"] == [TABLE]
    assert calls[0][2].audience == ("me@x", "w@x")
    seen = client.get(f"/rooms/{rid}/messages", headers=W).json()["messages"]
    assert [m["content"] for m in seen] == ["/가계부", "최근 7일 카드 결제 1건"]


def test_blocked_command_is_saved_with_notice(client):
    rid = _open(client)
    res = client.post(f"/rooms/{rid}/messages", json={"text": "/모자이크"}, headers=ME).json()["messages"]
    assert len(res) == 2 and res[1]["content"] == "이 명령어는 하모하모 대화에서만 써요."
    assert res[1]["used_tools"] == []


def test_non_member_gets_404_and_nothing_saved(client, store):
    rid = _open(client)
    assert client.get(f"/rooms/{rid}/messages", headers=C).status_code == 404
    assert client.post(f"/rooms/{rid}/messages", json={"text": "안녕"}, headers=C).status_code == 404
    assert client.post(f"/rooms/{rid}/messages", json={"text": "/가계부"}, headers=C).status_code == 404
    assert asyncio.run(store.messages(rid, None)) == []


def test_send_rejects_empty_and_too_long(client):
    rid = _open(client)
    for text in ["   ", "가" * 2001]:
        res = client.post(f"/rooms/{rid}/messages", json={"text": text}, headers=ME)
        assert res.status_code == 400 and res.json() == {"detail": "글은 1~2000자로 써 주세요"}


@pytest.mark.asyncio
async def test_other_member_message_lands_while_command_runs():
    store, calls, gate = MemoryRoomStore(), [], asyncio.Event()
    service = RoomService(store, _registry(calls, gate))
    await store.touch_user("me@x")
    await store.touch_user("w@x")
    rid = await store.open_pair("me@x", "w@x")

    task = asyncio.create_task(service.send(rid, "me@x", "/온습도"))

    async def started():
        while not calls:
            await asyncio.sleep(0)  # 명령어가 돌기 시작할 때까지

    await asyncio.wait_for(started(), 2)  # 회귀가 나면 멈추지 않고 실패하게
    await service.send(rid, "w@x", "잠깐")
    mid = [m.content for m in await service.messages(rid, "w@x", None)]
    assert mid == ["/온습도", "잠깐"]

    gate.set()
    await task
    assert [m.content for m in await service.messages(rid, "w@x", None)] == ["/온습도", "잠깐", "온습도예요"]


def test_command_that_raises_saves_apology(store, calls, caplog):
    async def broken(args, ctx):
        raise RuntimeError("db down")

    empty = {"type": "object", "properties": {}}
    service = RoomService(store, ToolRegistry([Tool("climate", "온습도", empty, broken)]))
    app.dependency_overrides[get_room_service] = lambda: service
    try:
        client = TestClient(app)
        rid = _open(client)
        with caplog.at_level("ERROR"):
            res = client.post(f"/rooms/{rid}/messages", json={"text": "/온습도"}, headers=ME)
        seen = client.get(f"/rooms/{rid}/messages", headers=W).json()["messages"]
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 200
    sent, reply = res.json()["messages"]
    assert sent["content"] == "/온습도"
    assert reply["sender"] is None and reply["ran_by"] == "me@x" and reply["used_tools"] == []
    assert reply["content"] == "명령어를 실행하다 문제가 생겼어요. 잠시 뒤 다시 해 주세요."
    assert any(r.exc_info for r in caplog.records)
    assert [m["content"] for m in seen] == ["/온습도", reply["content"]]
