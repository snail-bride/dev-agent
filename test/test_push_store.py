"""알림 구독·설정·상태 저장소. check_*는 Postgres 테스트(test_push_store_pg.py)도 같이 쓴다."""
import pytest

from app.push.store import MemoryPushStore, Subscription


def _sub(endpoint="https://fcm.googleapis.com/fcm/send/a", email="a@x", p256dh="p", auth="k"):
    return Subscription(endpoint=endpoint, email=email, p256dh=p256dh, auth=auth)


async def check_upsert_moves_owner(store):
    await store.upsert(_sub(email="a@x"))
    await store.upsert(_sub(email="b@x", p256dh="p2", auth="k2"))
    got = await store.get("https://fcm.googleapis.com/fcm/send/a")
    assert (got.email, got.p256dh, got.auth) == ("b@x", "p2", "k2")
    assert await store.of(["a@x"]) == []
    assert [s.endpoint for s in await store.of(["b@x"])] == ["https://fcm.googleapis.com/fcm/send/a"]


async def check_delete_only_owner(store):
    ep = "https://fcm.googleapis.com/fcm/send/a"
    await store.upsert(_sub(email="a@x"))
    assert await store.delete(ep, "b@x") is False
    assert await store.get(ep) is not None
    assert await store.delete(ep) is True
    assert await store.get(ep) is None
    assert await store.delete(ep) is False


async def check_prefs_default_on_and_ignore_unknown(store):
    assert await store.prefs("a@x") == {"answer": True, "room": True, "card": True}
    await store.set_prefs("a@x", {"card": False, "x": False})
    assert await store.prefs("a@x") == {"answer": True, "room": True, "card": False}
    await store.set_prefs("a@x", {"card": True})
    assert (await store.prefs("a@x"))["card"] is True
    assert await store.prefs("b@x") == {"answer": True, "room": True, "card": True}


async def check_state_roundtrip(store):
    assert await store.get_state("card_last_id") is None
    await store.set_state("card_last_id", "5")
    await store.set_state("card_last_id", "7")
    assert await store.get_state("card_last_id") == "7"


async def check_subscriber_emails_distinct(store):
    await store.upsert(_sub("https://fcm.googleapis.com/fcm/send/1", "a@x"))
    await store.upsert(_sub("https://fcm.googleapis.com/fcm/send/2", "a@x"))
    await store.upsert(_sub("https://fcm.googleapis.com/fcm/send/3", "b@x"))
    assert sorted(await store.subscriber_emails()) == ["a@x", "b@x"]
    assert len(await store.of(["a@x", "b@x"])) == 3
    await store.mark_success("https://fcm.googleapis.com/fcm/send/1")  # 없는 칸 오류 없이 돈다


CHECKS = [check_upsert_moves_owner, check_delete_only_owner, check_prefs_default_on_and_ignore_unknown,
          check_state_roundtrip, check_subscriber_emails_distinct]


@pytest.mark.asyncio
@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
async def test_memory_store(check):
    await check(MemoryPushStore())
