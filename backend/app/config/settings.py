from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

RecommenderPolicy = Literal["baseline", "cold_start", "hybrid"]
VALID_RECOMMENDER_POLICIES: tuple[str, ...] = ("baseline", "cold_start", "hybrid")


class Settings(BaseSettings):
    # Application & Security
    environment: str = "development"
    jwt_secret: str = "change-me-in-env"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7
    frontend_origin: str = "http://localhost:5173"

    # Legacy MongoDB fallback
    mongodb_uri: str = "mongodb://localhost:27017"
    database_name: str = "prepai"

    # PostgreSQL / SQLAlchemy
    database_url: str | None = None

    # Supabase Storage for Resumes
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_bucket_name: str = "resumes"
    supabase_signed_url_expiry_seconds: int = 900

    # Local LLM (Ollama)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"

    # Fallback LLM API (Groq / OpenAI) & Speech-to-Text (Deepgram)
    groq_api_key: str | None = None
    openai_api_key: str | None = None
    deepgram_api_key: str | None = None

    # GitHub API Token for Permitted Data Collection (Module 19)
    github_token: str | None = None

    # v4 Hybrid Recommender Feature Flag (baseline | cold_start | hybrid)
    recommender_policy: str = "baseline"
    mlflow_tracking_uri: str | None = None
    model_artifacts_dir: str = "ml/artifacts"

    @property
    def resolved_recommender_policy(self) -> RecommenderPolicy:
        val = (self.recommender_policy or "baseline").strip().lower()
        if val in VALID_RECOMMENDER_POLICIES:
            return val  # type: ignore[return-value]
        return "baseline"

    model_config = SettingsConfigDict(
        env_file=[
            Path(__file__).resolve().parents[2] / ".env",
            Path(__file__).resolve().parents[3] / ".env",
            ".env",
        ],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def async_database_url(self) -> str:
        if not self.database_url:
            return "sqlite+aiosqlite:///./prepai.db"
        url = self.database_url
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+asyncpg://", 1)
        return url

    @property
    def sync_database_url(self) -> str:
        if not self.database_url:
            return "sqlite:///./prepai.db"
        url = self.database_url
        if url.startswith("postgresql+asyncpg://"):
            return url.replace("postgresql+asyncpg://", "postgresql://", 1)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
