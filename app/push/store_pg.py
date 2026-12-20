"""알림 저장소 Postgres 구현(devagent DB). 연결 방식은 rooms/store_pg.py와 같다(요청마다 연결)."""
from __future__ import annotations

from collections.abc import Iterable

import psycopg
from psycopg.rows import dict_row

from app.push.store import KINDS, Subscription

SCHEMA = """
CREATE TABLE IF NOT EXISTS push_subscriptions (
    endpoint        text PRIMARY KEY,
    email           text NOT NULL,
    p256dh          text NOT NULL,
    auth            text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    last_success_at timestamptz
);
CREATE INDEX IF NOT EXISTS push_subscriptions_email ON push_subscriptions (email);

-- 사람 단위 설정. 행이 없는 종류는 켜짐이다.
CREATE TABLE IF NOT EXISTS push_prefs (
    email   text NOT NULL,
    kind    text NOT NULL,
    enabled boolean NOT NULL,
    PRIMARY KEY (email, kind)
);

CREATE TABLE IF NOT EXISTS push_state (
    key   text PRIMARY KEY,
    value text NOT NULL
);
"""


class PostgresPushStore:
    def __init__(self, dsn: str):
        self._dsn = dsn

    async def _connect(self) -> psycopg.AsyncConnection:
        return await psycopg.AsyncConnection.connect(self._dsn, row_factory=dict_row)

    async def migrate(self) -> None:
        async with await self._connect() as conn:
            await conn.execute(SCHEMA)

    async def upsert(self, sub: Subscription) -> None:
        async with await self._connect() as conn:
            await conn.execute(
                """INSERT INTO push_subscriptions (endpoint, email, p256dh, auth) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (endpoint) DO UPDATE
                   SET email = EXCLUDED.email, p256dh = EXCLUDED.p256dh, auth = EXCLUDED.auth""",
                (sub.endpoint, sub.email, sub.p256dh, sub.auth))

    async def get(self, endpoint: str) -> Subscription | None:
        async with await self._connect() as conn:
            r = await (await conn.execute(
                "SELECT endpoint, email, p256dh, auth FROM push_subscriptions WHERE endpoint = %s",
                (endpoint,))).fetchone()
        return Subscription(**r) if r else None

    async def delete(self, endpoint: str, email: str | None = None) -> bool:
        async with await self._connect() as conn:
            if email is None:
                cur = await conn.execute("DELETE FROM push_subscriptions WHERE endpoint = %s", (endpoint,))
            else:
                cur = await conn.execute(
                    "DELETE FROM push_subscriptions WHERE endpoint = %s AND email = %s", (endpoint, email))
            return cur.rowcount > 0

    async def of(self, emails: Iterable[str]) -> list[Subscription]:
        emails = list(emails)
        if not emails:
            return []
        async with await self._connect() as conn:
            rows = await (await conn.execute(
                """SELECT endpoint, email, p256dh, auth FROM push_subscriptions
                   WHERE email = ANY(%s) ORDER BY created_at""", (emails,))).fetchall()
        return [Subscription(**r) for r in rows]

    async def subscriber_emails(self) -> list[str]:
        async with await self._connect() as conn:
            rows = await (await conn.execute(
                "SELECT DISTINCT email FROM push_subscriptions ORDER BY email")).fetchall()
        return [r["email"] for r in rows]

    async def mark_success(self, endpoint: str) -> None:
        async with await self._connect() as conn:
            await conn.execute(
                "UPDATE push_subscriptions SET last_success_at = now() WHERE endpoint = %s", (endpoint,))

    async def prefs(self, email: str) -> dict[str, bool]:
        async with await self._connect() as conn:
            rows = await (await conn.execute(
                "SELECT kind, enabled FROM push_prefs WHERE email = %s", (email,))).fetchall()
        saved = {r["kind"]: r["enabled"] for r in rows}
        return {k: saved.get(k, True) for k in KINDS}

    async def set_prefs(self, email: str, prefs: dict[str, bool]) -> None:
        async with await self._connect() as conn:
            for k, v in prefs.items():
                if k in KINDS:
                    await conn.execute(
                        """INSERT INTO push_prefs (email, kind, enabled) VALUES (%s, %s, %s)
                           ON CONFLICT (email, kind) DO UPDATE SET enabled = EXCLUDED.enabled""",
                        (email, k, bool(v)))

    async def get_state(self, key: str) -> str | None:
        async with await self._connect() as conn:
            r = await (await conn.execute("SELECT value FROM push_state WHERE key = %s", (key,))).fetchone()
        return r["value"] if r else None

    async def set_state(self, key: str, value: str) -> None:
        async with await self._connect() as conn:
            await conn.execute(
                """INSERT INTO push_state (key, value) VALUES (%s, %s)
                   ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""", (key, value))
