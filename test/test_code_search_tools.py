import pytest

from app.agent.code_search_tools import make_code_search_tools
from app.agent.tools import ToolContext, ToolRegistry
from test.conftest import FakeEmbedder, FakeLLMClient, FakeRepository


def _registry(repository, answers=()):
    return ToolRegistry(make_code_search_tools(repository, FakeEmbedder().embed, FakeLLMClient(list(answers)).query_to_llm))


@pytest.mark.asyncio
async def test_search_repo_returns_paths_and_table(fake_repository):
    result = await _registry(fake_repository).run("search_repo", {"query": "token refresh"}, ToolContext())
    assert result.for_llm["paths"][0] == "app/auth/token_service.py"
    assert result.blocks[0]["type"] == "table"


@pytest.mark.asyncio
async def test_retrieve_docs_filters_under_threshold(fake_repository):
    result = await _registry(fake_repository, ["문서 기반 답"]).run("retrieve_docs", {"query": "q"}, ToolContext())
    assert result.for_llm == {"found": True, "answer": "문서 기반 답"}
    scores = [row[2] for row in result.blocks[0]["rows"]]
    assert all(s > 0.55 for s in scores)


@pytest.mark.asyncio
async def test_retrieve_docs_without_hits():
    result = await _registry(FakeRepository()).run("retrieve_docs", {"query": "q"}, ToolContext())
    assert result.for_llm == {"found": False}
    assert result.blocks == []
