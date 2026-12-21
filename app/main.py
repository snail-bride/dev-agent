import asyncio
import logging
import mimetypes
from pathlib import Path
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.agent.conversations import MemoryConversationRepo
from app.agent.conversations_pg import PostgresConversationRepo
from app.agent.service import AgentService
from app.agent.tools import ToolRegistry
from app.api import agent, health, push, rooms, shares, well_known
from app.api.exception_handler import generic_exception_handler
from app.config import Settings, settings
from app.llm.factory import create_chat_llm
from app.middleware.request_id import RequestIdMiddleware
from app.push.card_watch import CardWatcher, PostgresCardSource
from app.push.sender import PushSender, check_vapid
from app.push.store import MemoryPushStore
from app.push.store_pg import PostgresPushStore
from app.rooms.service import RoomService
from app.rooms.store import MemoryRoomStore
from app.rooms.store_pg import PostgresRoomStore
from app.tools.app_client import AppClient
from app.tools.blur import make_blur_tool
from app.tools import card_payments
from app.tools.climate import make_climate_tool
from app.tools.receipt import make_receipt_tool
from app.tools.receipt_query import make_postgres_runner, make_receipt_query_tool
from app.tools.service_token import ServiceTokenProvider

# uvicorn은 자기 로거만 설정한다. 앱 로거(app.*)의 INFO가 버려지지 않게 앱 쪽 로깅을 켠다.
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s - %(message)s")
logger = logging.getLogger(__name__)


def build_app_clients(cfg: Settings, http: httpx.AsyncClient) -> dict[str, AppClient]:
    """주소와 secret이 있는 앱만. 서비스 계정 토큰 하나를 같이 쓴다."""
    if not cfg.agent_client_secret:
        return {}
    tokens = ServiceTokenProvider(http, cfg.keycloak_token_url, cfg.agent_client_id, cfg.agent_client_secret)
    urls = {"blur": cfg.blur_url, "receipt-ocr": cfg.receipt_url, "room-climate": cfg.climate_url}
    return {name: AppClient(http, tokens, url, name) for name, url in urls.items() if url}


def build_registry(cfg: Settings, http: httpx.AsyncClient, clients: dict[str, AppClient] | None = None) -> ToolRegistry:
    """설정이 있는 도구만 등록한다. 로컬에서는 secret이 없어 앱 도구가 빠질 수 있다.

    코드 검색 도구(app/agent/code_search_tools.py)는 1단계부터 등록하지 않는다.
    """
    registry = ToolRegistry()
    clients = build_app_clients(cfg, http) if clients is None else clients
    if "blur" in clients:
        registry.register(make_blur_tool(clients["blur"]))
    if "receipt-ocr" in clients:
        registry.register(make_receipt_tool(clients["receipt-ocr"]))
    if "room-climate" in clients:
        registry.register(make_climate_tool(clients["room-climate"]))
    if cfg.receipts_dsn:
        registry.register(make_receipt_query_tool(make_postgres_runner(cfg.receipts_dsn)))
    if cfg.ledger_dsn:
        registry.register(card_payments.make_card_payments_tool(card_payments.make_postgres_runner(cfg.ledger_dsn)))

    logger.info("registered tools: %s", registry.names())
    return registry


async def build_conversations(cfg: Settings):
    if not cfg.chat_db_dsn:
        logger.warning("CHAT_DB_DSN이 없어 대화 기록을 메모리에 둔다(재시작하면 사라진다)")
        return MemoryConversationRepo()
    repo = PostgresConversationRepo(cfg.chat_db_dsn)
    await repo.migrate()
    logger.info("conversation store: postgres")
    return repo


async def build_room_store(cfg: Settings):
    if not cfg.chat_db_dsn:
        logger.warning("CHAT_DB_DSN이 없어 사람끼리 대화를 메모리에 둔다(재시작하면 사라진다)")
        return MemoryRoomStore()
    store = PostgresRoomStore(cfg.chat_db_dsn)
    await store.migrate()
    logger.info("room store: postgres")
    return store


async def build_push(cfg: Settings) -> tuple[PushSender | None, object | None, str | None]:
    """(보내기, 저장소, VAPID 공개 키). 키가 없거나 서명 시험이 실패하면 (None, None, None): 알림 기능 전체를 끈다.

    알림 켜기가 성공하는데 알림이 하나도 안 오는 상태를 막으려고 시작할 때 한 번 서명해 본다.
    """
    if not (cfg.vapid_private_key and cfg.vapid_public_key):
        logger.warning("VAPID 키가 없어 알림을 끈다")
        return None, None, None
    problem = check_vapid(cfg.vapid_private_key, cfg.vapid_public_key, cfg.vapid_subject)
    if problem:
        logger.error("알림을 끈다: %s", problem)
        return None, None, None
    if cfg.chat_db_dsn:
        store = PostgresPushStore(cfg.chat_db_dsn)
        await store.migrate()
    else:
        logger.warning("CHAT_DB_DSN이 없어 알림 구독을 메모리에 둔다(재시작하면 사라진다)")
        store = MemoryPushStore()
    logger.info("push: on")
    return PushSender(store, cfg.vapid_private_key, cfg.vapid_subject), store, cfg.vapid_public_key


def start_card_watch(cfg: Settings, push: PushSender | None) -> asyncio.Task | None:
    """카드 결제 알림 감시. 알림, LEDGER_DSN, CARD_OWNER_EMAIL이 모두 있을 때만 돈다(주인이 비면 내 결제가 나에게 가므로)."""
    if push is None or not cfg.ledger_dsn or not cfg.card_owner_email:
        logger.info("카드 알림 감시를 돌리지 않는다(알림·LEDGER_DSN·CARD_OWNER_EMAIL 중 빠진 것이 있다)")
        return None
    watcher = CardWatcher(PostgresCardSource(cfg.ledger_dsn), push.store, push, cfg.card_owner_email)
    return asyncio.create_task(watcher.run())


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # blur 동영상 업로드는 오래 걸릴 수 있어 쓰기 제한을 넉넉히 둔다
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, write=300.0)) as http:
        clients = build_app_clients(settings, http)
        app.state.blur_client = clients.get("blur")  # 모자이크 미리보기를 본인에게 내보낼 때 쓴다
        registry = build_registry(settings, http, clients)  # AI 대화와 방이 같은 도구 레지스트리를 쓴다
        app.state.push, _, app.state.push_public_key = await build_push(settings)
        app.state.agent_service = AgentService(
            llm=create_chat_llm(), registry=registry, conversations=await build_conversations(settings),
            push=app.state.push)
        app.state.room_service = RoomService(await build_room_store(settings), registry, push=app.state.push)
        card_watch = start_card_watch(settings, app.state.push)
        try:
            yield
        finally:
            if card_watch is not None:
                card_watch.cancel()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestIdMiddleware)
app.add_exception_handler(Exception, generic_exception_handler)

app.include_router(health.router)
app.include_router(agent.router)
app.include_router(shares.router)
app.include_router(rooms.router)
app.include_router(push.router)
app.include_router(well_known.router)  # 정적 마운트보다 앞

# 채팅 화면(web/ 빌드 결과). API와 같은 주소에서 내보내야 oauth2-proxy 하나로 로그인과 X-Forwarded-Email이 이어진다.
# 라우터보다 뒤에 둬야 /agent, /health가 먼저 잡힌다.
WEB_DIST = Path(settings.web_dist) if settings.web_dist else Path(__file__).resolve().parent.parent / "web" / "dist"
app.state.web_dist = WEB_DIST  # 공유 화면(/s/{token})도 같은 index.html을 내보낸다
# PWA manifest. 이미지(python:3.12-slim)에는 /etc/mime.types가 없어 .webmanifest를 모를 수 있다
mimetypes.add_type("application/manifest+json", ".webmanifest")
if WEB_DIST.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
