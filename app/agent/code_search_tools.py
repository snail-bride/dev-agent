"""코드 검색 도구(search_repo, retrieve_docs).

계획 1단계: Bedrock 임베딩과 OpenSearch에 묶여 있어 지금은 레지스트리에 등록하지 않는다.
코드는 지우지 않고 남겨 둔다. 다시 켤 때는 main.py에서 make_code_search_tools()의 결과를 등록하면 된다.
예전 AgentService.execute_tools / retrieve_docs의 동작을 그대로 옮겼다.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable

from app.agent.tools import Tool, ToolContext, ToolResult
from app.repository.base import ChunkRepository
from app.repository.models import ChunkSearchHit

STOPWORDS = {"어디", "설명", "해줘", "해주세요", "무엇", "뭐", "찾아줘", "찾아", "관련", "있는", "인가", "이거"}
SIMILARITY_THRESHOLD = 0.55

_QUERY_SCHEMA = {
    "type": "object",
    "properties": {"query": {"type": "string", "description": "검색할 질문이나 키워드"}},
    "required": ["query"],
}


def _snippet(text: str, limit: int = 220) -> str:
    normalized = text.replace("\n", " ").strip()
    return normalized if len(normalized) <= limit else normalized[:limit] + " ..."


def _extract_terms(question: str) -> list[str]:
    terms = re.findall(r"[a-zA-Z0-9_]+|[가-힣]+", question.lower())
    return [t for t in terms if len(t) >= 2 and t not in STOPWORDS]


def _sources_block(hits: list[ChunkSearchHit]) -> dict:
    return {
        "type": "table",
        "columns": ["path", "snippet", "score"],
        "rows": [[h.source_path, _snippet(h.text), h.score] for h in hits],
    }


def make_code_search_tools(
        repository: ChunkRepository,
        embed: Callable[[str], Awaitable[list[float]]],
        query_to_llm: Callable[[str], Awaitable[str]],
) -> list[Tool]:
    async def search_repo(args: dict, ctx: ToolContext) -> ToolResult:
        hits = await repository.search_by_term(_extract_terms(args.get("query", "")))
        paths = [h.source_path for h in hits[:3]]
        return ToolResult(for_llm={"paths": paths}, blocks=[_sources_block(hits)] if hits else [])

    async def retrieve_docs(args: dict, ctx: ToolContext) -> ToolResult:
        question = args.get("query", "")
        hits = await repository.search_similar(await embed(question))
        hits = [h for h in hits if h.score > SIMILARITY_THRESHOLD]
        if not hits:
            return ToolResult(for_llm={"found": False})
        prompt = f"아래의 문서를 참고하여 답하라. {question}\n" + "".join(h.text for h in hits)
        answer = await query_to_llm(prompt)
        return ToolResult(for_llm={"found": True, "answer": answer}, blocks=[_sources_block(hits[:3])])

    return [
        Tool("search_repo", "프로젝트 코드에서 키워드로 파일 위치를 찾는다", _QUERY_SCHEMA, search_repo),
        Tool("retrieve_docs", "프로젝트 문서를 임베딩으로 검색해 답한다", _QUERY_SCHEMA, retrieve_docs),
    ]
