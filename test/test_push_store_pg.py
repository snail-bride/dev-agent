"""알림 저장소 Postgres 구현. TEST_PG_DSN이 있을 때만 돈다(CI는 Postgres 서비스 컨테이너를 붙인다)."""
import os

import psycopg
import pytest
import pytest_asyncio

from app.push.store_pg import PostgresPushStore
from test.test_push_store import CHECKS

DSN = os.environ.get("TEST_PG_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_PG_DSN이 없어 실제 Postgres 테스트를 건너뛴다")


@pytest_asyncio.fixture
async def store():
    s = PostgresPushStore(DSN)
    await s.migrate()
    await s.migrate()  # 두 번 불러도 괜찮아야 한다(앱 재시작)
    async with await psycopg.AsyncConnection.connect(DSN, autocommit=True) as conn:
        await conn.execute("TRUNCATE push_subscriptions, push_prefs, push_state")
    return s


@pytest.mark.asyncio
@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
async def test_pg_store(store, check):
    await check(store)
