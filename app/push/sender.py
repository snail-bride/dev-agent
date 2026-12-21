"""Web Push 보내기 한 곳. 답 완료, 가족 채팅, 카드 결제가 모두 여기를 거친다.

- notify: 받을 사람 중 그 종류를 끈 사람을 빼고 그 사람들의 모든 구독으로 보낸다(가족 채팅, 카드).
- notify_endpoint: 구독 하나로만 보낸다(답 완료는 질문한 기기로만). 그 사람의 구독이고 그 종류를 켰을 때만.
- 푸시 서비스가 404/410을 주면 구독을 지운다. 다른 실패는 로그만 남기고 다시 보내지 않는다.
- spawn: 보내기는 답·방 응답을 늦추지 않게 백그라운드 작업으로 돈다.

pywebpush는 넘겨받은 vapid_claims dict에 aud, exp를 채워 넣는다. 하나를 계속 쓰면 다른 푸시 서비스로 가는
요청의 aud가 틀려 거절되므로 보낼 때마다 새로 만든다.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from collections.abc import Callable, Coroutine, Iterable
from typing import Any
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization

from app.push.store import PushStore, Subscription

logger = logging.getLogger(__name__)

# 종류별 수명(초). 받는 기기가 꺼져 있어도 이 시간 동안은 푸시 서비스가 들고 있다가 전한다.
# 카드는 늦은 결제 규칙(30분)과 같은 기준이다.
TTL: dict[str, int] = {"answer": 86400, "room": 86400, "card": 1800}

# 구독 endpoint로 서버가 나중에 요청을 보낸다. 클러스터 안쪽 주소로 보내게 만들 수 없게 알려진 푸시 서비스만 받는다.
# Apple(web.push.apple.com)은 뺀다: Safari는 알림을 띄우지 않은 푸시를 세 번 받으면 구독을 지우는데,
# 우리 서비스 워커는 "보고 있으면 띄우지 않는다". Apple 기기를 지원할 때 다시 정한다(2026-12-21 검토세션 추천).
_EXACT_HOSTS = {"fcm.googleapis.com", "updates.push.services.mozilla.com"}
_SUFFIX_HOSTS = (".notify.windows.com",)

CLIP = 80

# (subscription_info, data_json, vapid_claims, ttl, headers) -> HTTP 상태
SendFn = Callable[[dict, str, dict, int, dict], int]


def allowed_endpoint(url: str) -> bool:
    # 실제로 요청을 보내는 requests(urllib3)와 urlsplit은 역슬래시, userinfo(@)를 다르게 읽는다.
    # 그런 글자가 있으면 거절하고, 두 파서가 같은 호스트를 읽을 때만 받는다.
    if not url or any(ch in url for ch in "\\@") or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        return False
    try:
        from urllib3.util import parse_url
        parts = urlsplit(url)
        port = parts.port
        other = parse_url(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or port not in (None, 443) or not host:
        return False
    if (other.host or "").lower() != host or other.port not in (None, 443) or other.auth:
        return False
    return host in _EXACT_HOSTS or any(host.endswith(s) for s in _SUFFIX_HOSTS)


def clip(text: str, limit: int = CLIP) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def make_payload(kind: str, title: str, body: str, url: str, tag: str) -> dict:
    return {"kind": kind, "title": title, "body": body, "url": url, "tag": tag}


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def check_vapid(private_key: str, public_key: str, subject: str) -> str | None:
    """시작할 때 한 번. 문제가 없으면 None, 있으면 이유.

    py_vapid는 subject에 끝 '/', 경로, 포트가 붙으면 보낼 때마다 예외를 낸다. email(mailto:)은 보낼 때마다
    푸시 서비스로 가므로 쓰지 않는다. 그래서 'https://호스트' 모양만 받는다.
    """
    parts = urlsplit(subject or "")
    if parts.scheme != "https" or not parts.hostname or parts.port or parts.path or parts.query or parts.fragment:
        return f"VAPID_SUBJECT는 'https://호스트' 모양이어야 해요(끝 '/' 없이): {subject!r}"
    try:
        from py_vapid import Vapid
        v = Vapid.from_string(private_key)
        v.sign({"sub": subject, "aud": "https://fcm.googleapis.com", "exp": int(time.time()) + 3600})
        derived = _b64(v.public_key.public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    except Exception as e:  # 키 모양이 틀리면 여러 종류의 예외가 난다
        return f"VAPID 개인 키로 서명하지 못했어요: {type(e).__name__}"
    if derived != (public_key or "").rstrip("="):
        return "VAPID_PUBLIC_KEY가 개인 키와 짝이 아니에요"
    return None


def _no_redirect_session():
    """푸시 서비스가 리다이렉트로 다른 곳(클러스터 안쪽 주소)에 넘기더라도 따라가지 않는다."""
    import requests
    session = requests.Session()
    session.max_redirects = 0
    return session


def _webpush_send(private_key: str) -> SendFn:
    session = _no_redirect_session()

    def send(sub_info: dict, data: str, claims: dict, ttl: int, headers: dict) -> int:
        from pywebpush import WebPushException, webpush
        try:
            res = webpush(sub_info, data=data, vapid_private_key=private_key, vapid_claims=claims,
                          ttl=ttl, headers=headers, timeout=10, requests_session=session)
            return res.status_code
        except WebPushException as e:
            if e.response is not None:
                return e.response.status_code
            raise

    return send


class PushSender:
    def __init__(self, store: PushStore, private_key: str, subject: str, send: SendFn | None = None):
        self.store = store
        self._subject = subject
        self._send = send or _webpush_send(private_key)
        self._tasks: set[asyncio.Task] = set()

    async def notify(self, emails: Iterable[str], kind: str, payload: dict, topic: str | None = None) -> int:
        wanted = [e for e in dict.fromkeys(emails) if e and (await self.store.prefs(e)).get(kind, True)]
        sent = 0
        for sub in await self.store.of(wanted):
            sent += await self._deliver(sub, kind, payload, topic)
        return sent

    async def notify_endpoint(self, email: str, endpoint: str, kind: str, payload: dict,
                              topic: str | None = None) -> bool:
        sub = await self.store.get(endpoint)
        if sub is None or sub.email != email or not (await self.store.prefs(email)).get(kind, True):
            return False
        return bool(await self._deliver(sub, kind, payload, topic))

    async def _deliver(self, sub: Subscription, kind: str, payload: dict, topic: str | None) -> int:
        headers: dict[str, Any] = {"Urgency": "high"}
        if topic:
            headers["Topic"] = topic
        info = {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}
        data = json.dumps(payload, ensure_ascii=False)
        try:
            status = await asyncio.to_thread(self._send, info, data, {"sub": self._subject}, TTL[kind], headers)
        except Exception as e:
            logger.warning("push %s 보내기 실패(%s): %s", kind, urlsplit(sub.endpoint).hostname, e)
            return 0
        if status in (404, 410):
            logger.info("push 구독이 사라져 지운다(%s)", status)
            await self._record(self.store.delete(sub.endpoint))
            return 0
        if not 200 <= status < 300:
            logger.warning("push %s 거절됨: HTTP %s (%s)", kind, status, urlsplit(sub.endpoint).hostname)
            return 0
        await self._record(self.store.mark_success(sub.endpoint))
        return 1

    @staticmethod
    async def _record(coro) -> None:
        # 보낸 뒤의 기록(성공 시각, 사라진 구독 지우기)이 실패해도 나머지 구독에는 계속 보낸다
        try:
            await coro
        except Exception as e:
            logger.warning("push 기록 실패: %s", e)

    def spawn(self, coro: Coroutine[Any, Any, Any]) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._done)

    def _done(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logger.error("알림 작업 실패", exc_info=task.exception())

    async def drain(self) -> None:
        """테스트와 종료 때: 지금 돌고 있는 보내기 작업이 끝날 때까지 기다린다."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
