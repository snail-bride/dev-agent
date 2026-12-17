"""대화 기록 Postgres 저장소. TEST_PG_DSN이 있을 때만 돈다(CI는 Postgres 서비스 컨테이너를 붙인다)."""
import datetime as dt
import os

import psycopg
import pytest
import pytest_asyncio

from app.agent.conversations import ChatMessage, StoredConversation
from app.agent.conversations_pg import PostgresConversationRepo

DSN = os.environ.get("TEST_PG_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_PG_DSN이 없어 실제 Postgres 테스트를 건너뛴다")


@pytest_asyncio.fixture
async def repo():
    async with await psycopg.AsyncConnection.connect(DSN, autocommit=True) as conn:
        await conn.execute("DROP TABLE IF EXISTS shares; DROP TABLE IF EXISTS messages; DROP TABLE IF EXISTS conversations")
    r = PostgresConversationRepo(DSN)
    await r.migrate()
    await r.migrate()  # 두 번 불러도 괜찮아야 한다(앱 재시작)
    return r


def _turn(q, a, **kw):
    return ChatMessage("user", q, image_count=kw.get("images", 0)), ChatMessage(
        "agent", a, blocks=kw.get("blocks", []), used_tools=kw.get("tools", []))


@pytest.mark.asyncio
async def test_save_load_list_messages_delete(repo):
    sig_state = [{"role": "model", "parts": [{"thought_signature": "AP9zaWc=", "text": "답"}]}]
    conv = StoredConversation("c1", "me@x", "첫 질문", llm_state=sig_state, pending_calls=[{"name": "blur", "args": {}, "id": "p"}])
    chart = {"type": "chart", "series": [{"name": "거실", "points": [{"t": "2026-12-11T00:00:00+09:00", "v": 22.4}]}]}
    await repo.save_turn(conv, *_turn("첫 질문", "첫 답", images=2, blocks=[chart], tools=["climate"]))

    loaded = await repo.load("c1", "me@x")
    assert loaded.llm_state == sig_state and loaded.pending_calls == conv.pending_calls
    assert await repo.load("c1", "other@x") is None

    conv.llm_state = [{"role": "user", "parts": [{"text": "둘째"}]}]
    conv.pending_calls = []
    await repo.save_turn(conv, *_turn("둘째", "둘째 답"))
    assert (await repo.load("c1", "me@x")).llm_state == conv.llm_state  # 상태는 덮어쓴다

    msgs = await repo.messages("c1", "me@x")
    assert [(m.role, m.content) for m in msgs] == [("user", "첫 질문"), ("agent", "첫 답"), ("user", "둘째"), ("agent", "둘째 답")]
    assert msgs[0].image_count == 2 and msgs[1].blocks == [chart] and msgs[1].used_tools == ["climate"]
    assert msgs[0].created_at is not None

    assert [c["id"] for c in await repo.list("me@x")] == ["c1"]
    assert await repo.list("other@x") == []
    assert await repo.messages("c1", "other@x") is None

    assert await repo.delete("c1", "other@x") is False
    assert await repo.delete("c1", "me@x") is True
    assert await repo.messages("c1", "me@x") is None


@pytest.mark.asyncio
async def test_cannot_append_to_someone_elses_conversation(repo):
    await repo.save_turn(StoredConversation("c2", "me@x", "내 것"), *_turn("q", "a"))

    with pytest.raises(PermissionError):
        await repo.save_turn(StoredConversation("c2", "other@x", "가로채기"), *_turn("훔치기", "x"))

    msgs = await repo.messages("c2", "me@x")
    assert [m.content for m in msgs] == ["q", "a"]  # 트랜잭션이 되돌려서 아무것도 붙지 않았다


@pytest.mark.asyncio
async def test_list_orders_by_recent_update(repo):
    await repo.save_turn(StoredConversation("old", "me@x", "옛 대화"), *_turn("q", "a"))
    await repo.save_turn(StoredConversation("new", "me@x", "새 대화"), *_turn("q", "a"))
    await repo.save_turn(StoredConversation("old", "me@x", "옛 대화"), *_turn("다시", "b"))
    assert [c["id"] for c in await repo.list("me@x")] == ["old", "new"]


@pytest.mark.asyncio
async def test_shares_snapshot_list_revoke_and_cascade(repo):
    chart = {"type": "chart", "title": "온습도", "link": "https://x", "series": []}
    image = {"type": "image", "src": "/blur/jobs/j/files/f/preview"}
    user, agent = _turn("온습도 보여줘", "22도예요", blocks=[chart, image])
    await repo.save_turn(StoredConversation("c3", "me@x", "온습도 보여줘"), user, agent)
    assert isinstance(agent.id, int) and user.id < agent.id
    assert [m.id for m in await repo.messages("c3", "me@x")] == [user.id, agent.id]

    assert await repo.find_message(agent.id, "other@x") is None
    assert await repo.find_message(user.id, "me@x") is None  # 사용자 질문은 공유하지 않는다
    conv_id, snap = await repo.find_message(agent.id, "me@x")
    assert conv_id == "c3" and snap.question == "온습도 보여줘"
    # 홈랩 링크는 빠지고 사진은 경로만 남는다
    assert snap.blocks == [{"type": "chart", "title": "온습도", "series": []},
                           {"type": "image", "src": "/blur/jobs/j/files/f/preview", "caption": ""}]

    later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=7)
    token = await repo.create_share("me@x", conv_id, agent.id, snap, later)
    with pytest.raises(PermissionError):
        await repo.create_share("other@x", conv_id, agent.id, snap, later)

    shared = await repo.get_share(token)
    assert shared["content"] == "22도예요" and shared["blocks"] == snap.blocks and shared["owner"] == "me@x"
    assert [s["token"] for s in await repo.list_shares("me@x")] == [token]
    assert await repo.list_shares("other@x") == []

    past = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1)
    expired = await repo.create_share("me@x", conv_id, agent.id, snap, past)
    assert await repo.get_share(expired) is None
    assert [s["token"] for s in await repo.list_shares("me@x")] == [token]

    assert await repo.revoke_share(token, "other@x") is False
    assert await repo.revoke_share(token, "me@x") is True
    assert await repo.revoke_share(token, "me@x") is False
    assert await repo.get_share(token) is None

    alive = await repo.create_share("me@x", conv_id, agent.id, snap, later)
    assert await repo.delete("c3", "me@x") is True
    assert await repo.get_share(alive) is None  # 대화를 지우면 링크도 사라진다
