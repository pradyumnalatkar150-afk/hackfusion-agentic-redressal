import json
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    APP_NAME: str = "Hackfusion Agentic Redressal API"
    ENV: str = "development"
    DEBUG: bool = True

    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "hackfusion_db"
    DATABASE_URL: str | None = None

    CORS_ORIGINS: list[str] | str = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # Deterministic policy engine thresholds
    POLICY_AUTO_ROUTE_MIN_CONFIDENCE: float = 0.75
    POLICY_AUTO_RESOLVE_MIN_CONFIDENCE: float = 0.90

    # Multilingual AI Intake (Gemini)
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_TIMEOUT_SECONDS: float = 20.0

    # Multilingual Voice-to-Text
    STT_PROVIDER: str = "sarvam"  # "sarvam" | "whisper"
    SARVAM_API_KEY: str | None = None
    SARVAM_STT_MODEL: str = "saarika:v2.5"
    OPENAI_API_KEY: str | None = None
    WHISPER_MODEL: str = "whisper-1"
    STT_TIMEOUT_SECONDS: float = 30.0
    VOICE_MAX_FILE_BYTES: int = 10 * 1024 * 1024  # 10 MB
    VOICE_MAX_DURATION_SECONDS: int = 180  # 3 minutes
    VOICE_RETAIN_RAW_AUDIO: bool = False

    # RAG & Multilingual Embeddings (Task 1)
    EMBEDDING_PROVIDER: str = "gemini"  # "gemini" | "openai"
    EMBEDDING_MODEL: str = "gemini-embedding-001"
    EMBEDDING_DIMENSIONS: int = 768
    EMBEDDING_TIMEOUT_SECONDS: float = 20.0
    RAG_DEFAULT_TOP_K: int = 5
    RAG_MAX_TOP_K: int = 20
    RAG_STRONG_SIMILARITY: float = 0.80
    RAG_MODERATE_SIMILARITY: float = 0.60

    # Duplicate Detection & Incident Grouping (Task 2)
    DUPLICATE_TIME_WINDOW_DAYS: int = 14
    DUPLICATE_MATCH_THRESHOLD: float = 0.80
    DUPLICATE_AMBIGUOUS_THRESHOLD: float = 0.60

    # Part 3 Auth / RBAC (override in production .env!)
    AUTH_SECRET_KEY: str = "dev-only-change-me-in-production-grievai-secret"
    AUTH_TOKEN_TTL_MINUTES: int = 480

    # Observability (Langfuse)
    LANGFUSE_PUBLIC_KEY: str | None = None
    LANGFUSE_SECRET_KEY: str | None = None
    LANGFUSE_HOST: str = "https://cloud.langfuse.com"

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [origin.strip() for origin in raw.split(",") if origin.strip()]
        return [str(origin).strip() for origin in value if str(origin).strip()]

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.DATABASE_URL:
            return self.DATABASE_URL
        return (
            f"postgresql+psycopg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


settings = Settings()
