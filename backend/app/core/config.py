from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DEV_SECRET_KEY = "dev-secret-key-change-in-production-min-32-chars"
PROJECT_ROOT = Path(__file__).resolve().parents[3]
ROOT_ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_ENV_FILE), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "AI Interview Arena"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"

    SECRET_KEY: str = DEFAULT_DEV_SECRET_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    DATABASE_URL: str = "postgresql+psycopg://mockai:mockai_dev_password@localhost:5432/mockai_db"
    REDIS_URL: str = "redis://localhost:6379/0"

    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # AI / LLM Provider settings (never expose keys to frontend)
    LLM_PROVIDER: str = "gemini"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    LLM_TIMEOUT_SECONDS: int = 45
    LLM_MAX_RETRIES: int = 2
    AI_MAX_QUESTIONS_PER_JOB: int = 20
    AI_DAILY_JOB_LIMIT: int = 25

    # Phase 4 / Batch 3: Document Storage, Celery & Semantic RAG Embeddings
    DOCUMENT_STORAGE_DIR: str = "./storage/documents"
    MAX_UPLOAD_SIZE_BYTES: int = 15 * 1024 * 1024  # 15 MB
    EMBEDDING_PROVIDER: str = "gemini"
    EMBEDDING_MODEL: str = ""
    EMBEDDING_DIMENSIONS: int = 768
    EMBEDDING_TIMEOUT_SECONDS: int = 30
    EMBEDDING_MAX_RETRIES: int = 2

    # ChromaDB Vector Store
    CHROMA_MODE: str = "persistent"  # "persistent" | "http"
    CHROMA_HOST: str = "localhost"
    CHROMA_PORT: int = 8000
    CHROMA_COLLECTION_NAME: str = "mockai_documents"
    CHROMA_PERSIST_DIRECTORY: str = "./chroma_data"

    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # Phase 5: Secure Coding Sandbox
    SANDBOX_DOCKER_IMAGE: str = "mockai-python-sandbox:latest"
    SANDBOX_DEFAULT_TIMEOUT_SECONDS: int = 3
    SANDBOX_DEFAULT_MEMORY_MB: int = 128
    SANDBOX_CPU_LIMIT: str = "0.5"
    SANDBOX_PIDS_LIMIT: int = 32

    @model_validator(mode="after")
    def validate_production_secret_key(self) -> "Settings":
        env = self.ENVIRONMENT.strip().lower()
        if env not in ("development", "dev", "test"):
            if self.SECRET_KEY == DEFAULT_DEV_SECRET_KEY or len(self.SECRET_KEY.strip()) < 32:
                raise ValueError(
                    "Unsafe SECRET_KEY for non-development environment. "
                    "Set a unique SECRET_KEY of at least 32 characters."
                )
        return self


settings = Settings()
