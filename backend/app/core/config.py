from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BASE_DIR.parent


class Settings(BaseSettings):
    """Centralized application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BASE_DIR / ".env")),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "ResolveAI"
    APP_VERSION: str = "0.1.0"
    APP_ENV: Literal["development", "testing", "production"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000
    FRONTEND_URL: str = "http://localhost:5173"
    # NoDecode keeps comma-separated values readable from .env instead of
    # being JSON-decoded by pydantic-settings before validation.
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    LOG_LEVEL: str = "INFO"

    # Security & JWT
    JWT_SECRET_KEY: str = Field(..., min_length=16)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=1, le=1440)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    RATE_LIMIT_PER_MINUTE: int = Field(default=60, ge=1)

    # Database
    DATABASE_URL: str = Field(..., min_length=1)
    DATABASE_ECHO: bool = False
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0, le=100)

    # Future AI/RAG configuration
    KNOWLEDGE_BASE_DIR: str = str(ROOT_DIR / "knowledge_base")
    UPLOAD_DIR: str = str(BASE_DIR / "uploads")
    MAX_UPLOAD_SIZE_MB: int = Field(default=10, ge=1, le=100)
    RAG_ENABLED: bool = True
    LLM_PROVIDER: str = "google_genai"
    LLM_MODEL: str = "gemini-3.5-flash-lite"
    LLM_TEMPERATURE: float = Field(default=0.2, ge=0.0, le=1.0)
    LLM_MAX_OUTPUT_TOKENS: int = Field(default=1024, ge=64, le=8192)
    GOOGLE_API_KEY: str | None = None
    EMBEDDING_PROVIDER: str = "local"
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_DIMENSION: int = Field(default=384, ge=64, le=4096)
    EMBEDDING_BATCH_SIZE: int = Field(default=64, ge=1, le=512)
    RERANKER_MODEL: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    RERANKER_ENABLED: bool = True
    RAG_CHUNK_SIZE: int = Field(default=512, ge=64, le=4096)
    RAG_CHUNK_OVERLAP: int = Field(default=64, ge=0, le=1024)
    RAG_TOP_K_BM25: int = Field(default=20, ge=1, le=100)
    RAG_TOP_K_DENSE: int = Field(default=20, ge=1, le=100)
    RAG_RRF_K: int = Field(default=60, ge=1, le=200)
    RAG_TOP_K_RERANK: int = Field(default=5, ge=1, le=50)
    RAG_MIN_DENSE_SCORE: float = Field(default=0.0, ge=0.0, le=1.0)
    RAG_MIN_BM25_SCORE: float = Field(default=0.0, ge=0.0)
    RAG_MIN_FINAL_SCORE: float | None = None

    # Answer generation and grounding
    AI_ENABLED: bool = True
    AI_RETRIEVAL_K: int = Field(default=5, ge=1, le=20)
    # Minimum cross-encoder rerank score a chunk must reach to count as
    # evidence. Relevant (query, passage) pairs score well above zero while
    # unrelated passages score below zero, so a positive floor stops
    # out-of-scope questions being answered from weak matches.
    AI_MIN_EVIDENCE_SCORE: float = Field(default=0.5, ge=0.0)
    AI_MAX_CONTEXT_CHARS: int = Field(default=12000, ge=1000, le=100000)
    AI_MAX_QUERY_CHARS: int = Field(default=2000, ge=10, le=20000)
    AI_MAX_HISTORY_MESSAGES: int = Field(default=6, ge=0, le=20)
    AI_ENABLE_GUARDRAILS: bool = True
    AI_LOG_REDACT_PII: bool = True
    # Streaming is supported by the SSE endpoint; disable if a client cannot
    # consume server-sent events.
    AI_STREAM_ENABLED: bool = True

    # MCP server
    MCP_ENABLED: bool = True
    MCP_SERVER_NAME: str = "resolveai-knowledge"

    @field_validator("RAG_CHUNK_OVERLAP")
    @classmethod
    def validate_chunk_overlap(cls, value: int, info: Any) -> int:
        chunk_size = info.data.get("RAG_CHUNK_SIZE", 512)
        if value >= chunk_size:
            raise ValueError("RAG_CHUNK_OVERLAP must be smaller than RAG_CHUNK_SIZE.")
        return value

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                import json

                parsed = json.loads(stripped)
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return ["http://localhost:5173"]

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, value: str, info: Any) -> str:
        app_env = info.data.get("APP_ENV", "development")
        insecure_placeholders = {
            "change-me",
            "change-me-to-a-long-random-secret",
            "secret",
            "your-secret-key",
        }
        if app_env == "production" and value.lower() in insecure_placeholders:
            raise ValueError("JWT_SECRET_KEY must be replaced with a strong secret in production.")
        return value


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
