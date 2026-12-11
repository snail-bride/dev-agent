import json

import pytest
from starlette.testclient import TestClient

from app.repository.base import ChunkRepository
from app.agent.service import AgentService
from app.agent.tools import ToolRegistry
from app.llm.base import LLMTurn
from app.main import app
from app.deps import get_agent_service
from app.repository.json_chunk_repository import JsonChunkRepository
from app.repository.models import ChunkSearchHit
from app.repository.opensearch_chunk_repository import OpenSearchChunkRepository


@pytest.fixture(scope="session")
def sample_rows():
    return [
        {
            "chunk_id": "a",
            "source_path": "app/auth/token_service.py",
            "text": "token refresh logic",
            "start": 1,
            "end": 10,
            "embedding": [1.0, 0.0],
        },
        {
            "chunk_id": "b",
            "source_path": "app/user/service.py",
            "text": "user login flow",
            "start": 11,
            "end": 20,
            "embedding": [0.8, 0.2],
        },
        {
            "chunk_id": "c",
            "source_path": "app/docs/readme.md",
            "text": "authentication document",
            "start": 21,
            "end": 30,
            "embedding": [0.0, 1.0],
        },
    ]


@pytest.fixture(scope="session")
def vector_store_path(tmp_path_factory, sample_rows):
    root = tmp_path_factory.mktemp("vector_store_test")
    path = root / "vector_store_test.json"
    path.write_text(json.dumps(sample_rows, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture(scope="session")
def json_repo(vector_store_path):
    return JsonChunkRepository(path=str(vector_store_path))


@pytest.fixture(scope="session")
def opensearch_repo(vector_store_path):
    return OpenSearchChunkRepository(host="http://localhost:9200", index_name="code_chunks")


class FakeEmbedder:
    async def embed(self, text):
        return [1.0, 0.0]


class FakeLLMClient:
    def __init__(self, answers: list[str]):
        self.call_count = 0
        self.answers = answers

    async def query_to_llm(self, prompt: str) -> str:
        result = self.answers[self.call_count]
        self.call_count += 1
        return result


@pytest.fixture
def fake_repository():
    hits = [
        ChunkSearchHit(
            source_path="app/auth/token_service.py",
            score=0.90,
            start=1,
            end=1,
            text="token refresh logic_a",
            chunk_id="a"
        ),
        ChunkSearchHit(
            source_path="app/auth/token_service.py",
            score=1.0,
            start=1,
            end=1,
            text="token refresh logic_b",
            chunk_id="b"
        ),
        ChunkSearchHit(
            source_path="app/auth/token_service.py",
            score=0.35,
            start=1,
            end=1,
            text="token refresh logic_c",
            chunk_id="c"
        ),
        ChunkSearchHit(
            source_path="app/auth/token_service.py",
            score=0.45,
            start=12,
            end=13,
            text="token refresh logic_ddddd",
            chunk_id="d"
        ),
    ]
    return FakeRepository(hits=hits)


class FakeRepository(ChunkRepository):
    def __init__(self, hits: list[ChunkSearchHit] = None):
        self.hits = hits or []

    async def search_similar(self, query_embedding, top_k=3) -> list[ChunkSearchHit]:
        if len(self.hits) == 0:
            return []
        return self.hits

    async def search_by_term(self, terms, top_k=5) -> list[ChunkSearchHit]:
        if len(self.hits) == 0:
            return []
        return self.hits

    async def count(self):
        return 1


class FakeSession:
    """LLMTurn을 미리 정한 순서대로 돌려주는 가짜 대화. 받은 메시지를 기록한다."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.user_messages = []
        self.tool_results = []
        self.recorded = []
        self.exchanges = []

    async def send_user(self, text):
        self.user_messages.append(text)
        return self.turns.pop(0)

    async def send_tool_results(self, results):
        self.tool_results.append(results)
        return self.turns.pop(0)

    def record_tool_results(self, results, reply):
        self.recorded.append((results, reply))

    def record_exchange(self, user_text, reply):
        self.exchanges.append((user_text, reply))

    def export_state(self):
        # 저장과 되살리기를 확인할 수 있게 지금까지 받은 사용자 메시지 수를 상태로 내보낸다
        return [{"user_messages": len(self.user_messages)}]


class FakeChatLLM:
    def __init__(self, turns):
        self.session = FakeSession(turns)
        self.system = None
        self.tool_specs = None
        self.started_with = []

    def start(self, system, tools, state=None):
        self.system = system
        self.tool_specs = tools
        self.started_with.append(state)
        return self.session


@pytest.fixture
def fake_llm():
    return FakeChatLLM([LLMTurn(text="안녕하세요")])


@pytest.fixture
def client(fake_llm):
    service = AgentService(llm=fake_llm, registry=ToolRegistry())  # 요청끼리 대화 저장소를 공유한다
    app.dependency_overrides[get_agent_service] = lambda: service
    # lifespan은 실제 Gemini 클라이언트를 만들므로 TestClient를 with 없이 써서 건너뛴다
    yield TestClient(app)
    app.dependency_overrides.clear()
