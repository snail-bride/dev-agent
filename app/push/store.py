"""알림 구독·설정·상태 저장소: 모델, Protocol, 메모리 구현.

- 구독(push_subscriptions): 기기(브라우저) 하나에 endpoint 하나. 주인은 등록한 사람(email)이다.
  같은 endpoint로 다른 사람이 등록하면(같은 휴대폰에서 다른 계정으로 로그인) 주인이 바뀐다.
- 설정(push_prefs): 사람 단위. 행이 없는 종류는 켜짐이다.
- 상태(push_state): 카드 감시의 마지막 id 같은 작은 값.

CHAT_DB_DSN이 있으면 Postgres(store_pg.py), 없으면 메모리(로컬 실행과 테스트)를 쓴다.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Protocol

KINDS: tuple[str, ...] = ("answer", "room", "card")  # 답 완료, 가족 채팅, 카드 결제


@dataclass
class Subscription:
    endpoint: str
    email: str
    p256dh: str
    auth: str


class PushStore(Protocol):
    async def upsert(self, sub: Subscription) -> None: ...
    async def get(self, endpoint: str) -> Subscription | None: ...
    async def delete(self, endpoint: str, email: str | None = None) -> bool: ...  # email이 있으면 그 사람 것일 때만
    async def of(self, emails: Iterable[str]) -> list[Subscription]: ...
    async def subscriber_emails(self) -> list[str]: ...
    async def mark_success(self, endpoint: str) -> None: ...
    async def prefs(self, email: str) -> dict[str, bool]: ...                    # KINDS 모두, 없으면 True
    async def set_prefs(self, email: str, prefs: dict[str, bool]) -> None: ...   # KINDS 밖 키는 무시
    async def get_state(self, key: str) -> str | None: ...
    async def set_state(self, key: str, value: str) -> None: ...


class MemoryPushStore:
    def __init__(self) -> None:
        self._subs: dict[str, Subscription] = {}
        self._prefs: dict[tuple[str, str], bool] = {}
        self._state: dict[str, str] = {}

    async def upsert(self, sub: Subscription) -> None:
        self._subs[sub.endpoint] = replace(sub)

    async def get(self, endpoint: str) -> Subscription | None:
        s = self._subs.get(endpoint)
        return replace(s) if s else None

    async def delete(self, endpoint: str, email: str | None = None) -> bool:
        s = self._subs.get(endpoint)
        if s is None or (email is not None and s.email != email):
            return False
        del self._subs[endpoint]
        return True

    async def of(self, emails: Iterable[str]) -> list[Subscription]:
        wanted = set(emails)
        return [replace(s) for s in self._subs.values() if s.email in wanted]

    async def subscriber_emails(self) -> list[str]:
        return sorted({s.email for s in self._subs.values()})

    async def mark_success(self, endpoint: str) -> None:
        pass

    async def prefs(self, email: str) -> dict[str, bool]:
        return {k: self._prefs.get((email, k), True) for k in KINDS}

    async def set_prefs(self, email: str, prefs: dict[str, bool]) -> None:
        for k, v in prefs.items():
            if k in KINDS:
                self._prefs[(email, k)] = bool(v)

    async def get_state(self, key: str) -> str | None:
        return self._state.get(key)

    async def set_state(self, key: str, value: str) -> None:
        self._state[key] = value
