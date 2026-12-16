"""사람끼리 대화 저장소. check_* 함수는 Postgres 테스트(test_room_store_pg.py)도 그대로 쓴다."""
import pytest

from app.rooms.store import MemoryRoomStore, RoomMessage


async def check_open_pair_is_one_room_both_ways(store):
    await store.touch_user("a@x")
    await store.touch_user("b@x")
    rid = await store.open_pair("a@x", "b@x")
    assert rid and rid == await store.open_pair("b@x", "a@x")
    assert await store.members(rid) == ["a@x", "b@x"]
    assert await store.members("없는방") is None


async def check_open_pair_rejects_self_and_unknown(store):
    await store.touch_user("a@x")
    assert await store.open_pair("a@x", "a@x") is None
    assert await store.open_pair("a@x", "nobody@x") is None


async def check_messages_after_and_latest(store):
    await store.touch_user("a@x")
    await store.touch_user("b@x")
    rid = await store.open_pair("a@x", "b@x")
    ids = []
    for i in range(105):
        saved = await store.add(RoomMessage(rid, "a@x", f"m{i}"))
        ids.append(saved.id)
    latest = await store.messages(rid, None)
    assert len(latest) == 100 and latest[0].id == ids[5] and latest[-1].id == ids[104]
    assert [m.id for m in latest] == sorted(m.id for m in latest)
    tail = await store.messages(rid, after=ids[102])
    assert [m.id for m in tail] == ids[103:]
    assert tail[0].created_at is not None


async def check_people_excludes_me_and_shows_last_message(store):
    for e in ("a@x", "b@x", "c@x"):
        await store.touch_user(e)
    rid = await store.open_pair("a@x", "b@x")
    await store.add(RoomMessage(rid, "b@x", "안녕"))
    people = await store.people("a@x")
    for p in people:
        if p["last"]:
            assert p["last"].pop("created_at") is not None
    assert people == [
        {"email": "b@x", "room_id": rid, "last": {"content": "안녕"}},
        {"email": "c@x", "room_id": None, "last": None},
    ]


async def check_message_fields_roundtrip(store):
    await store.touch_user("a@x")
    await store.touch_user("b@x")
    rid = await store.open_pair("a@x", "b@x")
    block = {"type": "chart", "series": []}
    await store.add(RoomMessage(rid, None, "결과", blocks=[block], used_tools=["climate"], ran_by="a@x"))
    [m] = await store.messages(rid, None)
    assert (m.sender, m.content, m.blocks, m.used_tools, m.ran_by) == (None, "결과", [block], ["climate"], "a@x")


@pytest.mark.asyncio
async def test_open_pair_is_one_room_both_ways():
    await check_open_pair_is_one_room_both_ways(MemoryRoomStore())


@pytest.mark.asyncio
async def test_open_pair_rejects_self_and_unknown():
    await check_open_pair_rejects_self_and_unknown(MemoryRoomStore())


@pytest.mark.asyncio
async def test_messages_after_and_latest():
    await check_messages_after_and_latest(MemoryRoomStore())


@pytest.mark.asyncio
async def test_people_excludes_me_and_shows_last_message():
    await check_people_excludes_me_and_shows_last_message(MemoryRoomStore())


@pytest.mark.asyncio
async def test_message_fields_roundtrip():
    await check_message_fields_roundtrip(MemoryRoomStore())


@pytest.mark.asyncio
async def test_returned_values_are_copies():
    store = MemoryRoomStore()
    await store.touch_user("a@x")
    await store.touch_user("b@x")
    rid = await store.open_pair("a@x", "b@x")
    await store.add(RoomMessage(rid, "a@x", "원본", blocks=[{"type": "t"}]))
    got = await store.messages(rid, None)
    got[0].content = "바뀜"
    got[0].blocks.append({"type": "x"})
    again = await store.messages(rid, None)
    assert again[0].content == "원본" and again[0].blocks == [{"type": "t"}]
