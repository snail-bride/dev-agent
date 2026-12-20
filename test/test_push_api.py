"""알림 API: 설정 키, 구독 등록·삭제, 종류별 설정. 메모리 저장소와 가짜 보내기로 돈다."""
import pytest
from starlette.testclient import TestClient

from app.config import Settings
from app.deps import get_push
from app.main import app, build_push
from app.push.sender import PushSender
from app.push.store import MemoryPushStore
from test.test_push_sender import SUBJECT, FakeSend, _keys

A = {"X-Forwarded-Email": "a@x"}
B = {"X-Forwarded-Email": "b@x"}
EP = "https://fcm.googleapis.com/fcm/send/abc"


def _body(endpoint=EP):
    return {"endpoint": endpoint, "keys": {"p256dh": "p", "auth": "k"}}


@pytest.fixture
def store():
    return MemoryPushStore()


@pytest.fixture
def client(store):
    priv, pub = _keys()
    sender = PushSender(store, priv, SUBJECT, send=FakeSend())
    app.dependency_overrides[get_push] = lambda: sender
    app.state.push_public_key = pub
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def off_client():
    app.dependency_overrides[get_push] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_config_disabled_when_no_push(off_client):
    assert off_client.get("/push/config", headers=A).json() == {"enabled": False, "public_key": None}
    assert off_client.post("/push/subscriptions", json=_body(), headers=A).status_code == 404
    assert off_client.get("/push/prefs", headers=A).status_code == 404


def test_config_enabled(client):
    r = client.get("/push/config", headers=A).json()
    assert r["enabled"] is True and r["public_key"] == app.state.push_public_key


def test_requires_login(client):
    assert client.get("/push/config").status_code == 401
    assert client.post("/push/subscriptions", json=_body()).status_code == 401
    assert client.get("/push/prefs").status_code == 401


@pytest.mark.asyncio
async def test_register_and_reregister_changes_owner(client, store):
    assert client.post("/push/subscriptions", json=_body(), headers=A).status_code == 204
    assert (await store.get(EP)).email == "a@x"
    assert client.post("/push/subscriptions", json=_body(), headers=B).status_code == 204
    assert (await store.get(EP)).email == "b@x"


def test_rejects_unknown_endpoint_host(client):
    for ep in ("https://10.0.0.1/x", "http://fcm.googleapis.com/x", "https://fcm.googleapis.com/" + "a" * 2100):
        r = client.post("/push/subscriptions", json=_body(ep), headers=A)
        assert r.status_code == 400, ep
    assert client.post("/push/subscriptions", json=_body(), headers=A).status_code == 204


@pytest.mark.asyncio
async def test_delete_only_own_subscription(client, store):
    client.post("/push/subscriptions", json=_body(), headers=A)
    assert client.request("DELETE", "/push/subscriptions", json={"endpoint": EP}, headers=B).status_code == 204
    assert await store.get(EP) is not None
    assert client.request("DELETE", "/push/subscriptions", json={"endpoint": EP}, headers=A).status_code == 204
    assert await store.get(EP) is None


def test_prefs_roundtrip_partial_put(client):
    assert client.get("/push/prefs", headers=A).json() == {"answer": True, "room": True, "card": True}
    r = client.put("/push/prefs", json={"card": False}, headers=A)
    assert r.json() == {"answer": True, "room": True, "card": False}
    assert client.get("/push/prefs", headers=B).json()["card"] is True
    assert client.put("/push/prefs", json={"card": "nope"}, headers=A).status_code == 422


@pytest.mark.asyncio
async def test_build_push_off_without_keys_or_bad_subject():
    priv, pub = _keys()
    assert (await build_push(Settings(vapid_private_key=None, vapid_public_key=None)))[0] is None
    bad = Settings(vapid_private_key=priv, vapid_public_key=pub, vapid_subject="https://chat.hahamomo.com/")
    assert (await build_push(bad))[0] is None
    ok, store, public = await build_push(Settings(vapid_private_key=priv, vapid_public_key=pub, chat_db_dsn=None))
    assert isinstance(ok, PushSender) and public == pub
