"""대화 기록 Postgres 저장소(pg-rw.postgres.svc/devagent, role devagent_app).

테이블은 앱이 시작할 때 만든다(CREATE TABLE IF NOT EXISTS). 지금은 트래픽이 작아
요청마다 연결을 연다. 사용자가 늘면 psycopg_pool로 바꾼다.
"""
from __future__ import annotations

from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.agent.conversations import ChatMessage, StoredConversation

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id            text PRIMARY KEY,
    owner         text NOT NULL,
    title         text NOT NULL,
    llm_state     jsonb NOT NULL DEFAULT '[]',
    pending_calls jsonb NOT NULL DEFAULT '[]',
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversations_owner_updated ON conversations (owner, updated_at DESC);

CREATE TABLE IF NOT EXISTS messages (
    id              bigserial PRIMARY KEY,
    conversation_id text NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    role            text NOT NULL,
    content         text NOT NULL,
    blocks          jsonb NOT NULL DEFAULT '[]',
    used_tools      jsonb NOT NULL DEFAULT '[]',
    image_count     integer NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_conversation ON messages (conversation_id, id);
"""


class PostgresConversationRepo:
    def __init__(self, dsn: str):
        self._dsn = dsn

    async def _connect(self) -> psycopg.AsyncConnection:
        return await psycopg.AsyncConnection.connect(self._dsn, row_factory=dict_row)

    async def migrate(self) -> None:
        async with await self._connect() as conn:
            await conn.execute(SCHEMA)

    async def load(self, conversation_id: str, owner: str) -> StoredConversation | None:
        async with await self._connect() as conn:
            row = await (await conn.execute(
                "SELECT id, owner, title, llm_state, pending_calls FROM conversations WHERE id = %s AND owner = %s",
                (conversation_id, owner))).fetchone()
        if row is None:
            return None
        return StoredConversation(row["id"], row["owner"], row["title"], row["llm_state"], row["pending_calls"])

    async def save_turn(self, conv: StoredConversation, user: ChatMessage, agent: ChatMessage) -> None:
        async with await self._connect() as conn, conn.transaction():
            saved = await (await conn.execute(
                """INSERT INTO conversations (id, owner, title, llm_state, pending_calls)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (id) DO UPDATE
                   SET llm_state = EXCLUDED.llm_state, pending_calls = EXCLUDED.pending_calls, updated_at = now()
                   WHERE conversations.owner = EXCLUDED.owner
                   RETURNING id""",
                (conv.id, conv.owner, conv.title, Jsonb(conv.llm_state), Jsonb(conv.pending_calls)))).fetchone()
            if saved is None:
                # 같은 id의 남의 대화가 있으면 아무것도 붙이지 않는다(트랜잭션이 되돌린다)
                raise PermissionError("다른 사용자의 대화예요")
            for m in (user, agent):
                await conn.execute(
                    """INSERT INTO messages (conversation_id, role, content, blocks, used_tools, image_count)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (conv.id, m.role, m.content, Jsonb(m.blocks), Jsonb(m.used_tools), m.image_count))

    async def list(self, owner: str) -> list[dict[str, Any]]:
        async with await self._connect() as conn:
            rows = await (await conn.execute(
                "SELECT id, title, updated_at FROM conversations WHERE owner = %s ORDER BY updated_at DESC LIMIT 500",
                (owner,))).fetchall()
        return list(rows)

    async def messages(self, conversation_id: str, owner: str) -> list[ChatMessage] | None:
        async with await self._connect() as conn:
            owned = await (await conn.execute(
                "SELECT 1 FROM conversations WHERE id = %s AND owner = %s", (conversation_id, owner))).fetchone()
            if owned is None:
                return None
            rows = await (await conn.execute(
                """SELECT role, content, blocks, used_tools, image_count, created_at
                   FROM messages WHERE conversation_id = %s ORDER BY id""", (conversation_id,))).fetchall()
        return [ChatMessage(**r) for r in rows]

    async def delete(self, conversation_id: str, owner: str) -> bool:
        async with await self._connect() as conn:
            cur = await conn.execute("DELETE FROM conversations WHERE id = %s AND owner = %s", (conversation_id, owner))
            return cur.rowcount > 0
