from app.config import settings
from app.llm.base import ChatLLM


def create_embedder():
    from app.llm.embedder import Embedder
    return Embedder()


def create_llm_client():
    """Bedrock 단발 질의 클라이언트. 코드 검색 도구(retrieve_docs)가 쓴다."""
    from app.llm.llm_client import LLMClient
    import boto3

    client = boto3.client(
        service_name="bedrock-runtime",
        region_name=settings.bedrock_region_name,
    )
    return LLMClient(
        invoke_model=client.invoke_model,
        model_id=settings.bedrock_query_model_id
    )


def create_chat_llm() -> ChatLLM:
    """AgentService가 쓰는 function calling LLM. LLM_BACKEND로 고른다."""
    if settings.llm_backend == "gemini":
        from app.llm.gemini_client import GeminiChat
        if not settings.google_api_key:
            raise RuntimeError("GOOGLE_API_KEY가 없어요. .env나 Secret에 넣어 주세요.")
        models = [m.strip() for m in settings.gemini_models.split(",") if m.strip()]
        return GeminiChat(api_key=settings.google_api_key, models=models, timeout_ms=settings.gemini_timeout_ms)
    raise ValueError(f"지원하지 않는 LLM_BACKEND: {settings.llm_backend}")
