from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.service import AgentService
from app.agent.tools import ToolRegistry
from app.api import agent, health
from app.api.exception_handler import generic_exception_handler
from app.config import settings
from app.llm.factory import create_chat_llm
from app.middleware.request_id import RequestIdMiddleware


def build_registry() -> ToolRegistry:
    # 1단계: 등록된 도구가 없다. blur, receipt, receipt_query, climate는 2단계에서 붙인다.
    # 코드 검색 도구는 app/agent/code_search_tools.py에 남아 있고 등록만 뺐다.
    return ToolRegistry()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.agent_service = AgentService(llm=create_chat_llm(), registry=build_registry())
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
