"""대화 기록 Postgres 저장소(pg-rw.postgres.svc/devagent, role devagent_app).

테이블은 앱이 시작할 때 만든다(CREATE TABLE IF NOT EXISTS). 지금은 트래픽이 작아
요청마다 연결을 연다. 사용자가 늘면 psycopg_pool로 바꾼다.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.agent.conversations import ChatMessage, ShareSnapshot, StoredConversation, find_snapshot, new_share_token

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

-- 공유 링크: 에이전트 답 하나를 그 순간 그대로 복사해 둔다(사진은 경로만, 볼 때 blur에서 받는다). 대화를 지우면 같이 지운다.
CREATE TABLE IF NOT EXISTS shares (
    token           text PRIMARY KEY,
    owner           text NOT NULL,
    conversation_id text NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    message_id      bigint NOT NULL,
    title           text NOT NULL,
    question        text NOT NULL,
    content         text NOT NULL,
    blocks          jsonb NOT NULL DEFAULT '[]',
    answered_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    revoked_at      timestamptz
);
CREATE INDEX IF NOT EXISTS shares_owner_created ON shares (owner, created_at DESC);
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
                row = await (await conn.execute(
                    """INSERT INTO messages (conversation_id, role, content, blocks, used_tools, image_count)
                       VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, created_at""",
                    (conv.id, m.role, m.content, Jsonb(m.blocks), Jsonb(m.used_tools), m.image_count))).fetchone()
                m.id, m.created_at = row["id"], row["created_at"]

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
                """SELECT id, role, content, blocks, used_tools, image_count, created_at
                   FROM messages WHERE conversation_id = %s ORDER BY id""", (conversation_id,))).fetchall()
        return [ChatMessage(**r) for r in rows]

    async def delete(self, conversation_id: str, owner: str) -> bool:
        async with await self._connect() as conn:
            cur = await conn.execute("DELETE FROM conversations WHERE id = %s AND owner = %s", (conversation_id, owner))
            return cur.rowcount > 0

    # ---- 공유 링크 ----

    async def find_message(self, message_id: int, owner: str) -> tuple[str, ShareSnapshot] | None:
        async with await self._connect() as conn:
            row = await (await conn.execute(
                """SELECT m.conversation_id FROM messages m JOIN conversations c ON c.id = m.conversation_id
                   WHERE m.id = %s AND c.owner = %s""", (message_id, owner))).fetchone()
            if row is None:
                return None
            # 바로 앞 사용자 질문을 찾으려고 그 메시지까지의 메시지를 읽는다
            rows = await (await conn.execute(
                """SELECT id, role, content, blocks, used_tools, image_count, created_at
                   FROM messages WHERE conversation_id = %s AND id <= %s ORDER BY id""",
                (row["conversation_id"], message_id))).fetchall()
        snap = find_snapshot([ChatMessage(**r) for r in rows], message_id)
        return (row["conversation_id"], snap) if snap else None

    async def create_share(self, owner: str, conversation_id: str, message_id: int,
                           snapshot: ShareSnapshot, expires_at: dt.datetime) -> str:
        token = new_share_token()
        async with await self._connect() as conn:
            saved = await (await conn.execute(
                """INSERT INTO shares (token, owner, conversation_id, message_id, title, question, content, blocks,
                                       answered_at, expires_at)
                   SELECT %s, %s, id, %s, title, %s, %s, %s, %s, %s FROM conversations WHERE id = %s AND owner = %s
                   RETURNING token""",
                (token, owner, message_id, snapshot.question, snapshot.content, Jsonb(snapshot.blocks),
                 snapshot.answered_at, expires_at, conversation_id, owner))).fetchone()
        if saved is None:
            raise PermissionError("다른 사용자의 대화예요")
        return token

    async def list_shares(self, owner: str) -> list[dict[str, Any]]:
        async with await self._connect() as conn:
            rows = await (await conn.execute(
                """SELECT token, title, question, created_at, expires_at FROM shares
                   WHERE owner = %s AND revoked_at IS NULL AND expires_at > now()
                   ORDER BY created_at DESC LIMIT 200""", (owner,))).fetchall()
        return list(rows)

    async def revoke_share(self, token: str, owner: str) -> bool:
        async with await self._connect() as conn:
            cur = await conn.execute(
                "UPDATE shares SET revoked_at = now() WHERE token = %s AND owner = %s AND revoked_at IS NULL",
                (token, owner))
            return cur.rowcount > 0

    async def get_share(self, token: str) -> dict[str, Any] | None:
        async with await self._connect() as conn:
            return await (await conn.execute(
                """SELECT question, content, blocks, answered_at, expires_at, owner FROM shares
                   WHERE token = %s AND revoked_at IS NULL AND expires_at > now()""", (token,))).fetchone()
