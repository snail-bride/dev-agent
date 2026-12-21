"""Web Push 보내기: 허용 주소, VAPID 확인, 헤더·TTL·Topic, 설정, 사라진 구독 지우기."""
import base64
import json

import pytest
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid

from app.push.sender import PushSender, allowed_endpoint, check_vapid, clip, make_payload
from app.push.store import MemoryPushStore, Subscription

SUBJECT = "https://chat.hahamomo.com"


def _keys() -> tuple[str, str]:
    v = Vapid()
    v.generate_keys()
    raw_priv = v.private_key.private_numbers().private_value.to_bytes(32, "big")
    raw_pub = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
    return b64(raw_priv), b64(raw_pub)


class FakeSend:
    def __init__(self, status=201, error: Exception | None = None):
        self.status = status
        self.error = error
        self.calls = []

    def __call__(self, sub_info, data, claims, ttl, headers):
        self.calls.append({"endpoint": sub_info["endpoint"], "data": json.loads(data), "claims": claims,
                           "ttl": ttl, "headers": headers})
        if self.error:
            raise self.error
        return self.status


def _ep(n):
    return f"https://fcm.googleapis.com/fcm/send/{n}"


async def _sender(send, subs=(("a@x", 1),)):
    store = MemoryPushStore()
    for email, n in subs:
        await store.upsert(Subscription(_ep(n), email, "p", "k"))
    priv, _ = _keys()
    return PushSender(store, priv, SUBJECT, send=send), store


def test_allowed_endpoint():
    assert allowed_endpoint("https://fcm.googleapis.com/fcm/send/abc")
    assert allowed_endpoint("https://updates.push.services.mozilla.com/wpush/v2/x")
    assert not allowed_endpoint("https://web.push.apple.com/abc")  # Safari는 알림 없는 푸시 3번이면 구독을 지운다
    assert allowed_endpoint("https://db5p.notify.windows.com/w/?token=x")
    assert not allowed_endpoint("http://fcm.googleapis.com/fcm/send/abc")
    assert not allowed_endpoint("https://10.0.0.1/fcm/send")
    assert not allowed_endpoint("https://evil.com/fcm.googleapis.com")
    assert not allowed_endpoint("https://notify.windows.com.evil.com/x")
    assert not allowed_endpoint("https://fcm.googleapis.com:8443/x")
    assert not allowed_endpoint("not a url")


def test_allowed_endpoint_rejects_parser_confusion():
    # urlsplit과 requests(urllib3)가 호스트를 다르게 읽는 주소(검토 Important 2)
    assert not allowed_endpoint("https://10.0.0.5\\@fcm.googleapis.com/x")
    assert not allowed_endpoint("https://internal.svc:8443\\@fcm.googleapis.com/x")
    assert not allowed_endpoint("https://evil.example\\.notify.windows.com/x")
    assert not allowed_endpoint("https://user@fcm.googleapis.com/x")
    assert not allowed_endpoint("https://fcm.googleapis.com/x y")
    assert not allowed_endpoint("https://fcm.googleapis.com/x\tz")


def test_default_send_does_not_follow_redirects():
    from app.push.sender import _no_redirect_session
    assert _no_redirect_session().max_redirects == 0


def test_check_vapid_ok_and_mismatch():
    priv, pub = _keys()
    _, other_pub = _keys()
    assert check_vapid(priv, pub, SUBJECT) is None
    assert check_vapid(priv, other_pub, SUBJECT)
    assert check_vapid(priv, pub, "https://chat.hahamomo.com/")
    assert check_vapid(priv, pub, "mailto:someone@example.com")
    assert check_vapid("not-a-key", pub, SUBJECT)


def test_clip():
    assert clip("  짧은   글\n둘째 줄 ") == "짧은 글 둘째 줄"
    assert clip("가" * 80) == "가" * 80
    assert clip("가" * 81) == "가" * 79 + "…"


@pytest.mark.asyncio
async def test_notify_headers_ttl_topic_and_fresh_claims():
    send = FakeSend()
    sender, _ = await _sender(send)
    p = make_payload("answer", "제목", "본문", "/?c=abc", "abc")
    assert await sender.notify(["a@x"], "answer", p, topic="abc") == 1
    assert await sender.notify(["a@x"], "card", make_payload("card", "카드 결제", "x", "/", "card-1")) == 1
    a, c = send.calls
    assert a["ttl"] == 86400 and a["headers"] == {"Urgency": "high", "Topic": "abc"}
    assert a["data"] == {"kind": "answer", "title": "제목", "body": "본문", "url": "/?c=abc", "tag": "abc"}
    assert c["ttl"] == 1800 and c["headers"] == {"Urgency": "high"}
    assert a["claims"] == {"sub": SUBJECT} and c["claims"] == {"sub": SUBJECT}
    assert a["claims"] is not c["claims"]


@pytest.mark.asyncio
async def test_notify_skips_disabled_kind():
    send = FakeSend()
    sender, store = await _sender(send, (("a@x", 1), ("b@x", 2)))
    await store.set_prefs("a@x", {"room": False})
    assert await sender.notify(["a@x", "b@x"], "room", make_payload("room", "t", "b", "/", "r")) == 1
    assert [c["endpoint"] for c in send.calls] == [_ep(2)]


@pytest.mark.asyncio
@pytest.mark.parametrize("status,kept", [(410, False), (404, False), (500, True)])
async def test_gone_subscription_is_deleted(status, kept):
    sender, store = await _sender(FakeSend(status=status))
    assert await sender.notify(["a@x"], "card", make_payload("card", "t", "b", "/", "x")) == 0
    assert (await store.get(_ep(1)) is not None) is kept


@pytest.mark.asyncio
async def test_notify_endpoint_requires_owner_and_pref():
    send = FakeSend()
    sender, store = await _sender(send, (("a@x", 1), ("b@x", 2)))
    p = make_payload("answer", "t", "b", "/", "c")
    assert await sender.notify_endpoint("a@x", _ep(2), "answer", p) is False  # 남의 구독
    assert await sender.notify_endpoint("a@x", _ep(9), "answer", p) is False  # 없는 구독
    assert await sender.notify_endpoint("a@x", _ep(1), "answer", p) is True
    await store.set_prefs("a@x", {"answer": False})
    assert await sender.notify_endpoint("a@x", _ep(1), "answer", p) is False
    assert [c["endpoint"] for c in send.calls] == [_ep(1)]


@pytest.mark.asyncio
async def test_send_error_is_logged_not_raised(caplog):
    sender, store = await _sender(FakeSend(error=ConnectionError("down")))
    assert await sender.notify(["a@x"], "card", make_payload("card", "t", "b", "/", "x")) == 0
    assert await store.get(_ep(1)) is not None
    assert "down" in caplog.text


@pytest.mark.asyncio
async def test_spawn_logs_exception_and_drains(caplog):
    sender, _ = await _sender(FakeSend())

    async def boom():
        raise RuntimeError("boom")

    sender.spawn(boom())
    await sender.drain()
    assert "boom" in caplog.text


@pytest.mark.asyncio
async def test_bookkeeping_error_does_not_stop_other_sends():
    send = FakeSend()
    sender, store = await _sender(send, (("a@x", 1), ("b@x", 2)))

    async def broken(endpoint):
        raise ConnectionError("db write failed")

    store.mark_success = broken
    assert await sender.notify(["a@x", "b@x"], "card", make_payload("card", "t", "b", "/", "x")) == 2
    assert len(send.calls) == 2
