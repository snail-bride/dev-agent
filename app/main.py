import logging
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
from app.api import agent, health
from app.api.exception_handler import generic_exception_handler
from app.config import Settings, settings
from app.llm.factory import create_chat_llm
from app.middleware.request_id import RequestIdMiddleware
from app.tools.app_client import AppClient
from app.tools.blur import make_blur_tool
from app.tools.climate import make_climate_tool
from app.tools.receipt import make_receipt_tool
from app.tools.receipt_query import make_postgres_runner, make_receipt_query_tool
from app.tools.service_token import ServiceTokenProvider

# uvicorn은 자기 로거만 설정한다. 앱 로거(app.*)의 INFO가 버려지지 않게 앱 쪽 로깅을 켠다.
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s - %(message)s")
logger = logging.getLogger(__name__)


def build_registry(cfg: Settings, http: httpx.AsyncClient) -> ToolRegistry:
    """설정이 있는 도구만 등록한다. 로컬에서는 secret이 없어 앱 도구가 빠질 수 있다.

    코드 검색 도구(app/agent/code_search_tools.py)는 1단계부터 등록하지 않는다.
    """
    registry = ToolRegistry()

    if cfg.agent_client_secret:
        tokens = ServiceTokenProvider(http, cfg.keycloak_token_url, cfg.agent_client_id, cfg.agent_client_secret)
        if cfg.blur_url:
            registry.register(make_blur_tool(AppClient(http, tokens, cfg.blur_url, "blur")))
        if cfg.receipt_url:
            registry.register(make_receipt_tool(AppClient(http, tokens, cfg.receipt_url, "receipt-ocr")))
        if cfg.climate_url:
            registry.register(make_climate_tool(AppClient(http, tokens, cfg.climate_url, "room-climate")))
    if cfg.receipts_dsn:
        registry.register(make_receipt_query_tool(make_postgres_runner(cfg.receipts_dsn)))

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


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # blur 동영상 업로드는 오래 걸릴 수 있어 쓰기 제한을 넉넉히 둔다
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, write=300.0)) as http:
        app.state.agent_service = AgentService(
            llm=create_chat_llm(), registry=build_registry(settings, http),
            conversations=await build_conversations(settings))
        yield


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

# 채팅 화면(web/ 빌드 결과). API와 같은 주소에서 내보내야 oauth2-proxy 하나로 로그인과 X-Forwarded-Email이 이어진다.
# 라우터보다 뒤에 둬야 /agent, /health가 먼저 잡힌다.
WEB_DIST = Path(settings.web_dist) if settings.web_dist else Path(__file__).resolve().parent.parent / "web" / "dist"
if WEB_DIST.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
