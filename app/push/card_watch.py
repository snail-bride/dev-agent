"""카드 결제 알림: ledger 뷰 agent_card_tx를 10초마다 읽어 새 결제를 가족에게 알린다.

ledger의 "결제를 빠짐없이 쌓기" 경로는 dev-agent를 모른다. 여기서는 읽기 전용 role로 뷰만 읽는다.

새 결제 찾기(설계 "카드 결제" 절):
- id > 마지막으로 본 id. 동시에 들어온 배치는 커밋 순서가 번호와 어긋날 수 있어 최근 5분(inserted_at) 안의 행도
  다시 보고, 이미 보낸 id 기록(메모리)으로 거른다.
- 처음 켤 때(push_state에 값이 없을 때) 마지막 id를 그때의 max(id)로 잡는다. 기준점을 잡기 전에는 다시 보기를 돌리지 않는다.
- 프로세스가 시작한 뒤 첫 확인에서는 마지막 id 이하의 행을 보낸 것으로 친다. 보낸 id 기록이 메모리라 재시작하면
  비어서, 5분 창 안의 이미 보낸 결제를 다시 보낼 수 있기 때문이다.
- 보내는 시점에 inserted_at이 30분 넘게 지난 행(dev-agent가 오래 꺼져 있었다)과 inserted_at - approved_at이
  30분 넘는 행(다시 파싱, 마이그레이션)은 보내지 않는다.

파드 1개 전제다(AgentService의 대화 잠금과 같다). 2개가 되면 알림이 두 번 간다.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

import psycopg

from app.family import is_family
from app.push.sender import PushSender, make_payload
from app.push.store import PushStore

logger = logging.getLogger(__name__)

STATE_KEY = "card_last_id"
WINDOW = dt.timedelta(minutes=5)       # 늦은 커밋을 다시 보는 창
SENT_KEEP = dt.timedelta(minutes=6)    # 보낸 id 기록을 들고 있는 시간(창보다 조금 길게)
STALE = dt.timedelta(minutes=30)       # 들어온 지 이만큼 지난 행은 보내지 않는다
LATE = dt.timedelta(minutes=30)        # 승인보다 이만큼 늦게 들어온 행은 보내지 않는다
STATEMENT_TIMEOUT_MS = 5000

ROWS_SQL = """SELECT id, inserted_at, approved_at, card, kind, merchant, amount_krw, currency, amount_foreign
FROM agent_card_tx
WHERE id > %(after)s OR inserted_at > now() - interval '5 minutes'
ORDER BY id"""


@dataclass
class CardRow:
    id: int
    inserted_at: dt.datetime
    approved_at: dt.datetime
    card: str
    kind: str
    merchant: str
    amount_krw: int | None
    currency: str | None
    amount_foreign: Decimal | None


class CardSource(Protocol):
    async def max_id(self) -> int | None: ...
    async def rows_since(self, after_id: int) -> list[CardRow]: ...  # id > after_id 또는 최근 5분, id 순


class PostgresCardSource:
    def __init__(self, dsn: str):
        self._dsn = dsn

    async def _connect(self) -> psycopg.AsyncConnection:
        return await psycopg.AsyncConnection.connect(
            self._dsn, autocommit=True, options=f"-c statement_timeout={STATEMENT_TIMEOUT_MS}")

    async def max_id(self) -> int | None:
        async with await self._connect() as conn:
            row = await (await conn.execute("SELECT max(id) FROM agent_card_tx")).fetchone()
        return row[0]

    async def rows_since(self, after_id: int) -> list[CardRow]:
        async with await self._connect() as conn:
            rows = await (await conn.execute(ROWS_SQL, {"after": after_id})).fetchall()
        return [CardRow(*r) for r in rows]


def _won(n: int) -> str:
    return f"{n:,}원"


def card_body(row: CardRow) -> str:
    """'스타벅스 4,500원 · 신한'. 해외 결제는 외화 금액을 붙이고, 취소는 '취소'를 붙인다(금액 부호에 기대지 않는다)."""
    foreign = f"{row.amount_foreign} {row.currency}" if row.amount_foreign is not None and row.currency else None
    if row.amount_krw is not None:
        amount = _won(row.amount_krw) + (f"({foreign})" if foreign else "")
    else:
        amount = foreign or ""
    if row.kind == "cancel":
        amount += " 취소"
    return f"{row.merchant} {amount} · {row.card}"


def card_owner(row: CardRow, owner_email: str) -> str:
    """결제 주인 찾기. 지금은 모든 결제가 CARD_OWNER_EMAIL의 것이다.

    하모수집을 다른 휴대폰에도 깔면 ledger 뷰에 owner(짧은 키)가 생기고, 여기서 키를 email로 바꾼다.
    """
    return owner_email


class CardWatcher:
    def __init__(self, source: CardSource, store: PushStore, push: PushSender, owner_email: str,
                 now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
                 interval: float = 10.0, family: Callable[[str], bool] = is_family):
        self.source = source
        self.store = store
        self.push = push
        self.owner_email = owner_email
        self.now = now
        self.interval = interval
        self.family = family
        self._sent: dict[int, dt.datetime] = {}  # 보냈거나 보내지 않기로 한 id -> 기록 시각
        self._primed = False                     # 시작 후 첫 확인을 했는지

    async def tick(self) -> int:
        saved = await self.store.get_state(STATE_KEY)
        if saved is None:
            start = await self.source.max_id() or 0
            await self.store.set_state(STATE_KEY, str(start))
            logger.info("카드 알림 기준점: id %s", start)
            return 0
        last = int(saved)
        now = self.now()
        rows = await self.source.rows_since(last)
        if not self._primed:
            for r in rows:
                if r.id <= last:
                    self._sent[r.id] = now
            self._primed = True

        sent = 0
        for r in rows:
            if r.id in self._sent:
                continue
            if now - r.inserted_at > STALE or r.inserted_at - r.approved_at > LATE:
                self._sent[r.id] = now
                continue
            # 보내기가 끝난 뒤에 적는다. 저장소 오류면 예외가 tick 밖으로 나가 마지막 id도 그대로라,
            # 다음 확인이 id > 마지막 id로 다시 집는다(들어온 지 30분이 될 때까지)
            sent += await self._send(r)
            self._sent[r.id] = now

        if rows:
            top = max(r.id for r in rows)
            if top > last:
                await self.store.set_state(STATE_KEY, str(top))
        for i, at in list(self._sent.items()):
            if now - at > SENT_KEEP:
                del self._sent[i]
        return sent

    async def _send(self, row: CardRow) -> int:
        owner = card_owner(row, self.owner_email)
        # email은 대소문자를 가리지 않는다(설정과 로그인 email이 대소문자만 달라도 내 결제가 나에게 가면 안 된다)
        to = [e for e in await self.store.subscriber_emails() if e.lower() != owner.lower() and self.family(e)]
        if not to:
            return 0
        payload = make_payload("card", "카드 결제", card_body(row), "/", f"card-{row.id}")
        return await self.push.notify(to, "card", payload)

    async def run(self) -> None:
        logger.info("카드 알림 감시 시작(%s초마다)", self.interval)
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("카드 알림 확인 실패")
            await asyncio.sleep(self.interval)
