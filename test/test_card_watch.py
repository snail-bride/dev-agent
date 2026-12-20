"""카드 결제 감시: 기준점, 늦은 커밋, 재시작, 오래된·늦은 행, 문구, 오류에도 계속 돌기."""
import asyncio
import datetime as dt
from decimal import Decimal

import pytest

from app.push.card_watch import CardRow, CardWatcher, card_body
from app.push.sender import PushSender
from app.push.store import MemoryPushStore, Subscription
from test.test_push_sender import SUBJECT, FakeSend, _keys

NOW = dt.datetime(2026, 12, 21, 12, 0, tzinfo=dt.timezone.utc)
OWNER = "me@x"


def row(id, inserted_ago=dt.timedelta(seconds=5), approved_before=dt.timedelta(seconds=10), **kw):
    ins = NOW - inserted_ago
    base = dict(card="신한", kind="approve", merchant="스타벅스", amount_krw=4500, currency=None, amount_foreign=None)
    base.update(kw)
    return CardRow(id=id, inserted_at=ins, approved_at=ins - approved_before, **base)


class FakeSource:
    def __init__(self, rows, error_once=False):
        self.rows = list(rows)
        self.error_once = error_once
        self.calls = 0

    async def max_id(self):
        return max((r.id for r in self.rows), default=None)

    async def rows_since(self, after_id):
        self.calls += 1
        if self.error_once:
            self.error_once = False
            raise ConnectionError("db down")
        window = NOW - dt.timedelta(minutes=5)
        return sorted((r for r in self.rows if r.id > after_id or r.inserted_at > window), key=lambda r: r.id)


async def _setup(rows, **kw):
    store = MemoryPushStore()
    for email, n in ((OWNER, 1), ("w@x", 2)):
        await store.upsert(Subscription(f"https://fcm.googleapis.com/fcm/send/{n}", email, "p", "k"))
    send = FakeSend()
    push = PushSender(store, _keys()[0], SUBJECT, send=send)
    source = FakeSource(rows, **kw)
    return CardWatcher(source, store, push, OWNER, now=lambda: NOW, interval=0), source, store, send


@pytest.mark.asyncio
async def test_first_tick_starts_at_max_id():
    w, source, store, send = await _setup([row(23), row(24)])
    assert await w.tick() == 0
    assert await store.get_state("card_last_id") == "24"
    assert source.calls == 0  # 기준점을 잡기 전에 다시 보기를 돌리지 않는다
    assert await w.tick() == 0
    assert send.calls == []


@pytest.mark.asyncio
async def test_sends_new_row_to_family_not_owner():
    w, source, store, send = await _setup([row(1)])
    await w.tick()
    source.rows.append(row(2, merchant="편의점", amount_krw=3200))
    assert await w.tick() == 1
    assert [c["endpoint"][-1] for c in send.calls] == ["2"]  # w@x만, 주인(me@x)은 아님
    c = send.calls[0]
    assert c["data"] == {"kind": "card", "title": "카드 결제", "body": "편의점 3,200원 · 신한", "url": "/", "tag": "card-2"}
    assert "Topic" not in c["headers"] and c["ttl"] == 1800
    assert await store.get_state("card_last_id") == "2"


@pytest.mark.asyncio
async def test_late_commit_lower_id_in_window_is_sent_once():
    w, source, store, send = await _setup([row(1, inserted_ago=dt.timedelta(hours=1))])
    await w.tick()
    source.rows.append(row(3))
    await w.tick()
    source.rows.append(row(2))  # 번호는 작은데 늦게 커밋됨
    await w.tick()
    await w.tick()
    assert [c["data"]["tag"] for c in send.calls] == ["card-3", "card-2"]


@pytest.mark.asyncio
async def test_restart_does_not_resend_window_rows():
    w, source, store, send = await _setup([row(1, inserted_ago=dt.timedelta(hours=1))])
    await w.tick()
    source.rows.append(row(2))
    await w.tick()
    assert len(send.calls) == 1
    # 재시작: 새 감시자, 같은 저장소(마지막 id = 2), 보낸 id 기록은 비었다
    w2 = CardWatcher(source, store, w.push, OWNER, now=lambda: NOW, interval=0)
    await w2.tick()
    assert len(send.calls) == 1
    source.rows.append(row(3))
    await w2.tick()
    assert [c["data"]["tag"] for c in send.calls] == ["card-2", "card-3"]


@pytest.mark.asyncio
async def test_skips_stale_and_late_rows_but_advances():
    w, source, store, send = await _setup([row(1)])
    await w.tick()
    source.rows.append(row(2, inserted_ago=dt.timedelta(minutes=31)))           # dev-agent가 오래 꺼져 있었다
    source.rows.append(row(3, approved_before=dt.timedelta(minutes=31)))        # 다시 파싱으로 늦게 들어옴
    assert await w.tick() == 0
    assert await store.get_state("card_last_id") == "3"
    assert send.calls == []


@pytest.mark.asyncio
async def test_owner_match_ignores_case():
    w, source, store, send = await _setup([row(1)])
    w.owner_email = "Me@X"  # 설정과 로그인 email이 대소문자만 다르다
    await w.tick()
    source.rows.append(row(2))
    await w.tick()
    assert [c["endpoint"][-1] for c in send.calls] == ["2"]


@pytest.mark.asyncio
async def test_no_owner_recipient_when_only_owner_subscribed():
    w, source, store, send = await _setup([row(1)])
    await store.delete("https://fcm.googleapis.com/fcm/send/2")
    await w.tick()
    source.rows.append(row(2))
    assert await w.tick() == 0
    assert send.calls == []


def test_card_body_formats():
    assert card_body(row(1)) == "스타벅스 4,500원 · 신한"
    assert card_body(row(1, merchant="AMAZON", amount_krw=18000, currency="USD", amount_foreign=Decimal("12.50"))) \
        == "AMAZON 18,000원(12.50 USD) · 신한"
    assert card_body(row(1, merchant="AMAZON", amount_krw=None, currency="USD", amount_foreign=Decimal("12.50"))) \
        == "AMAZON 12.50 USD · 신한"
    assert card_body(row(1, kind="cancel")) == "스타벅스 4,500원 취소 · 신한"


@pytest.mark.asyncio
async def test_run_survives_tick_error():
    w, source, store, send = await _setup([row(1)], error_once=True)
    await w.tick()  # 기준점(오류 없이)
    source.rows.append(row(2))
    task = asyncio.create_task(w.run())
    for _ in range(50):
        await asyncio.sleep(0)
        if send.calls:
            break
    await asyncio.sleep(0.01)
    task.cancel()
    assert source.calls >= 2 and [c["data"]["tag"] for c in send.calls] == ["card-2"]


def test_start_card_watch_needs_all_settings():
    from app.config import Settings
    from app.main import start_card_watch
    assert start_card_watch(Settings(ledger_dsn="x", card_owner_email=None), object()) is None
    assert start_card_watch(Settings(ledger_dsn=None, card_owner_email="me@x"), object()) is None
    assert start_card_watch(Settings(ledger_dsn="x", card_owner_email="me@x"), None) is None


@pytest.mark.asyncio
async def test_store_error_while_sending_retries_next_tick():
    w, source, store, send = await _setup([row(1)])
    await w.tick()
    source.rows.append(row(2))
    orig = store.subscriber_emails
    calls = {"n": 0}

    async def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("db down")
        return await orig()

    store.subscriber_emails = flaky
    with pytest.raises(ConnectionError):
        await w.tick()
    assert await w.tick() == 1
    assert [c["data"]["tag"] for c in send.calls] == ["card-2"]
