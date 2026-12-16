"""사람끼리 대화방 Postgres 저장소. 연결 방식은 conversations_pg.py와 같다(요청마다 연결)."""
from __future__ import annotations

from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.agent.conversations import new_id
from app.rooms.store import RoomMessage, pair_key

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_users (
    email      text PRIMARY KEY,
    first_seen timestamptz NOT NULL DEFAULT now(),
    last_seen  timestamptz NOT NULL DEFAULT now()
);

-- pair_key가 NULL이면 1:1이 아닌 방(나중의 가족방)
CREATE TABLE IF NOT EXISTS rooms (
    id         text PRIMARY KEY,
    pair_key   text UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS room_members (
    room_id text NOT NULL REFERENCES rooms (id) ON DELETE CASCADE,
    email   text NOT NULL,
    PRIMARY KEY (room_id, email)
);

CREATE TABLE IF NOT EXISTS room_messages (
    id         bigserial PRIMARY KEY,
    room_id    text NOT NULL REFERENCES rooms (id) ON DELETE CASCADE,
    sender     text,
    content    text NOT NULL,
    blocks     jsonb NOT NULL DEFAULT '[]',
    used_tools jsonb NOT NULL DEFAULT '[]',
    ran_by     text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS room_messages_room ON room_messages (room_id, id);
"""

_COLS = "id, room_id, sender, content, blocks, used_tools, ran_by, created_at"


class PostgresRoomStore:
    def __init__(self, dsn: str):
        self._dsn = dsn

    async def _connect(self) -> psycopg.AsyncConnection:
        return await psycopg.AsyncConnection.connect(self._dsn, row_factory=dict_row)

    async def migrate(self) -> None:
        async with await self._connect() as conn:
            await conn.execute(SCHEMA)

    async def touch_user(self, email: str) -> None:
        async with await self._connect() as conn:
            await conn.execute(
                """INSERT INTO chat_users (email) VALUES (%s)
                   ON CONFLICT (email) DO UPDATE SET last_seen = now()""", (email,))

    async def people(self, me: str) -> list[dict[str, Any]]:
        async with await self._connect() as conn:
            rows = await (await conn.execute(
                """SELECT u.email, r.id AS room_id, lm.content, lm.created_at, lm.id AS last_id
                   FROM chat_users u
                   LEFT JOIN (
                       SELECT r.id, o.email FROM rooms r
                       JOIN room_members m ON m.room_id = r.id AND m.email = %(me)s
                       JOIN room_members o ON o.room_id = r.id AND o.email <> %(me)s
                       WHERE r.pair_key IS NOT NULL) r ON r.email = u.email
                   LEFT JOIN LATERAL (
                       SELECT id, content, created_at FROM room_messages
                       WHERE room_id = r.id ORDER BY id DESC LIMIT 1) lm ON true
                   WHERE u.email <> %(me)s
                   ORDER BY lm.id DESC NULLS LAST, u.email""", {"me": me})).fetchall()
        return [{"email": r["email"], "room_id": r["room_id"],
                 "last": {"content": r["content"], "created_at": r["created_at"]} if r["last_id"] is not None else None}
                for r in rows]

    async def open_pair(self, me: str, other: str) -> str | None:
        if me == other:
            return None
        async with await self._connect() as conn, conn.transaction():
            known = await (await conn.execute(
                "SELECT count(*) AS n FROM chat_users WHERE email IN (%s, %s)", (me, other))).fetchone()
            if known["n"] < 2:
                return None
            key = pair_key(me, other)
            await conn.execute(
                "INSERT INTO rooms (id, pair_key) VALUES (%s, %s) ON CONFLICT (pair_key) DO NOTHING", (new_id(), key))
            row = await (await conn.execute("SELECT id FROM rooms WHERE pair_key = %s", (key,))).fetchone()
            for email in (me, other):
                await conn.execute(
                    "INSERT INTO room_members (room_id, email) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (row["id"], email))
            return row["id"]

    async def members(self, room_id: str) -> list[str] | None:
        async with await self._connect() as conn:
            if await (await conn.execute("SELECT 1 FROM rooms WHERE id = %s", (room_id,))).fetchone() is None:
                return None
            rows = await (await conn.execute(
                "SELECT email FROM room_members WHERE room_id = %s ORDER BY email", (room_id,))).fetchall()
        return [r["email"] for r in rows]

    async def add(self, msg: RoomMessage) -> RoomMessage:
        # 호출마다 자기 연결에서 바로 커밋한다(다른 연결에서 곧바로 보인다)
        async with await self._connect() as conn:
            row = await (await conn.execute(
                """INSERT INTO room_messages (room_id, sender, content, blocks, used_tools, ran_by)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, created_at""",
                (msg.room_id, msg.sender, msg.content, Jsonb(msg.blocks), Jsonb(msg.used_tools), msg.ran_by))).fetchone()
        return RoomMessage(msg.room_id, msg.sender, msg.content, list(msg.blocks), list(msg.used_tools),
                           msg.ran_by, row["id"], row["created_at"])

    async def messages(self, room_id: str, after: int | None, limit: int = 100) -> list[RoomMessage]:
        async with await self._connect() as conn:
            if after is None:
                rows = await (await conn.execute(
                    f"SELECT {_COLS} FROM room_messages WHERE room_id = %s ORDER BY id DESC LIMIT %s",
                    (room_id, limit))).fetchall()
                rows.reverse()
            else:
                rows = await (await conn.execute(
                    f"SELECT {_COLS} FROM room_messages WHERE room_id = %s AND id > %s ORDER BY id LIMIT %s",
                    (room_id, after, limit))).fetchall()
        return [RoomMessage(**r) for r in rows]
