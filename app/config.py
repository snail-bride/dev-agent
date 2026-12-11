from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_config = {"env_file": ".env", "extra": "ignore"}

    # LLM
    llm_backend: str = "gemini"  # 지금은 gemini만. bedrock function calling은 아직 없다
    google_api_key: str | None = None  # AI Studio 무료 등급 키
    gemini_model: str = "gemini-3.5-flash"  # 2026-12-11 무료 등급 키로 확인. 3.8-flash는 504와 2분 넘는 지연이 났다
    gemini_timeout_ms: int = 60_000

    # Bedrock — 코드 검색 도구(1단계에서 꺼 둠)를 다시 켤 때만 필요하다
    bedrock_region_name: str | None = None
    bedrock_query_model_id: str | None = None
    bedrock_embedding_model_id: str | None = None
    bedrock_api_key: str | None = None

    # OpenSearch — 코드 검색 도구(1단계에서 꺼 둠)용
    opensearch_host: str | None = None
    opensearch_index: str | None = None
    chunk_repository_backend: str = "json"

    # 업로드 상한: 이미지 한 장 20MB, 한 요청 10장
    max_upload_bytes: int = 20 * 1024 * 1024
    max_upload_files: int = 10

    cors_origins: str = "http://localhost:3000"


settings = Settings()
