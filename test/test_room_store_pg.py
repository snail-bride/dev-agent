"""사람끼리 대화 Postgres 저장소. TEST_PG_DSN이 있을 때만 돈다(CI는 Postgres 서비스 컨테이너를 붙인다)."""
import os

import psycopg
import pytest
import pytest_asyncio

from app.rooms.store import RoomMessage
from app.rooms.store_pg import PostgresRoomStore
from test.test_room_store import (
    check_message_fields_roundtrip,
    check_messages_after_and_latest,
    check_open_pair_is_one_room_both_ways,
    check_open_pair_rejects_self_and_unknown,
    check_people_excludes_me_and_shows_last_message,
)

DSN = os.environ.get("TEST_PG_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_PG_DSN이 없어 실제 Postgres 테스트를 건너뛴다")


@pytest_asyncio.fixture
async def store():
    s = PostgresRoomStore(DSN)
    await s.migrate()
    await s.migrate()  # 두 번 불러도 괜찮아야 한다(앱 재시작)
    async with await psycopg.AsyncConnection.connect(DSN, autocommit=True) as conn:
        await conn.execute("TRUNCATE room_messages, room_members, rooms, chat_users CASCADE")
    return s


@pytest.mark.asyncio
async def test_open_pair_is_one_room_both_ways(store):
    await check_open_pair_is_one_room_both_ways(store)


@pytest.mark.asyncio
async def test_open_pair_rejects_self_and_unknown(store):
    await check_open_pair_rejects_self_and_unknown(store)


@pytest.mark.asyncio
async def test_messages_after_and_latest(store):
    await check_messages_after_and_latest(store)


@pytest.mark.asyncio
async def test_people_excludes_me_and_shows_last_message(store):
    await check_people_excludes_me_and_shows_last_message(store)


@pytest.mark.asyncio
async def test_message_fields_roundtrip(store):
    await check_message_fields_roundtrip(store)


@pytest.mark.asyncio
async def test_add_commits_each_message(store):
    await store.touch_user("a@x")
    await store.touch_user("b@x")
    rid = await store.open_pair("a@x", "b@x")
    saved = await store.add(RoomMessage(rid, "a@x", "바로 보여야 한다"))
    # 다른 저장소 인스턴스(= 다른 연결)로 읽어도 커밋돼 있어야 한다
    [seen] = await PostgresRoomStore(DSN).messages(rid, None)
    assert seen.id == saved.id and seen.content == "바로 보여야 한다"
