from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_config = {"env_file": ".env", "extra": "ignore"}

    # LLM
    llm_backend: str = "gemini"  # 지금은 gemini만. bedrock function calling은 아직 없다
    google_api_key: str | None = None  # AI Studio 무료 등급 키
    # 쉼표로 구분한 모델 목록. 앞에서부터 쓰고, 한도(429)가 찬 모델은 건너뛴다.
    # 무료 등급은 모델마다 하루 약 20회라 여러 개를 이어 쓴다. 3.8-flash는 504와 2분 넘는 지연이 나서 뺐다.
    gemini_models: str = "gemini-3.5-flash,gemini-3.1-flash-lite,gemini-2.5-flash,gemini-2.5-flash-lite"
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
    web_dist: str | None = None  # 채팅 화면 빌드 폴더. 비우면 web/dist

    # 서비스 계정(Keycloak client_credentials). secret은 Secret dev-agent-oidc(키 client-secret)에서 온다
    keycloak_token_url: str = "https://keycloak.hahamomo.com/realms/homelab/protocol/openid-connect/token"
    agent_client_id: str = "dev-agent"
    agent_client_secret: str | None = None

    # 앱 주소. 비어 있으면 그 도구는 등록하지 않는다
    blur_url: str | None = None       # 클러스터 안: http://blur.blur.svc
    receipt_url: str | None = None    # receipt-ocr PR #1 배포 뒤에 정한다
    climate_url: str | None = None    # 클러스터 안: http://room-climate-web.room-climate.svc
    receipts_dsn: str | None = None   # pg-rw.postgres.svc:5432/receipts, role receipts_ro
    ledger_dsn: str | None = None     # pg-rw.postgres.svc:5432/card, 읽기 전용 role(뷰 agent_card_tx만)

    # 대화 기록 저장(기한 없음). 비우면 메모리에 둔다(재시작하면 사라진다)
    chat_db_dsn: str | None = None    # pg-rw.postgres.svc:5432/devagent, role devagent_app

    # 알림(Web Push). 키는 Secret dev-agent-push. 키가 없거나 시작할 때 서명 시험이 실패하면 알림 기능 전체를 끈다
    vapid_private_key: str | None = None
    vapid_public_key: str | None = None
    vapid_subject: str = "https://chat.hahamomo.com"  # 끝 '/' 없이. email은 보낼 때마다 푸시 서비스로 가서 쓰지 않는다
    # 카드 결제 주인. 비면 카드 알림을 돌리지 않는다(주인이 비면 내 결제가 나에게 가므로)
    card_owner_email: str | None = None
    # 하모하모 앱 서명 인증서 SHA-256(쉼표로 여러 개). /.well-known/assetlinks.json에 넣는다
    twa_cert_sha256: str | None = None


settings = Settings()
