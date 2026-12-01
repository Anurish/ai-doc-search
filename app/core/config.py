from functools import lru_cache
from pathlib import Path
from urllib.parse import quote
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore", hide_input_in_errors=True,
    )

    app_name: str = "DocuMind AI"
    environment: str = "local"
    postgres_db: str = Field(validation_alias="POSTGRES_DB")
    postgres_user: str = Field(validation_alias="POSTGRES_USER")
    postgres_password: str = Field(validation_alias="POSTGRES_PASSWORD")
    postgres_host: str = Field(default="127.0.0.1", validation_alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5433, validation_alias="POSTGRES_PORT")
    jwt_secret: str = Field(min_length=1, validation_alias="JWT_SECRET", repr=False)
    access_token_minutes: int = Field(default=60, gt=0, le=60)
    rustfs_endpoint: str = Field(
        default="http://127.0.0.1:9000",
        validation_alias="RUSTFS_ENDPOINT",
    )
    rustfs_access_key: str = Field(validation_alias="RUSTFS_ACCESS_KEY")
    rustfs_secret_key: str = Field(validation_alias="RUSTFS_SECRET_KEY")
    rustfs_bucket: str = "documind"
    rustfs_region: str = "us-east-1"
    max_upload_bytes: int = 100 * 1024 * 1024
    redis_host: str = Field(default="127.0.0.1", validation_alias="REDIS_HOST")
    redis_port: int = Field(default=6379, validation_alias="REDIS_PORT")
    redis_password: str = Field(validation_alias="REDIS_PASSWORD")
    document_queue_name: str = "documind:documents"
    gemini_api_key: str = Field(default="", validation_alias="GEMINI_API_KEY", repr=False)
    groq_api_key: str = Field(default="", validation_alias="GROQ_API_KEY", repr=False)
    groq_model: str = "openai/gpt-oss-120b"
    llm_provider: Literal["disabled", "gemini", "groq"] = "disabled"
    llm_fallback_provider: Literal["disabled", "gemini"] = "disabled"

    def configured_providers(self) -> tuple[str, ...]:
        if self.llm_provider == "groq":
            if not self.groq_api_key:
                return ()
            return ("groq", "gemini") if self.llm_fallback_provider == "gemini" and self.gemini_api_key else ("groq",)
        return ("gemini",) if self.llm_provider == "gemini" and self.gemini_api_key else ()
    gemini_model: str = "gemini-3.1-flash-lite"
    embedding_model: str = ""
    embedding_cache_dir: str = "/models"
    embedding_batch_size: int = Field(default=16, ge=1, le=64)
    max_agent_iterations: int = Field(default=4, ge=1, le=8)
    max_context_tokens: int = Field(default=4096, ge=2200, le=12000)
    max_output_tokens: int = Field(default=768, ge=128, le=2048)
    agent_timeout: float = Field(default=35, gt=0, le=90)
    request_timeout: float = Field(default=12, gt=0, le=30)
    redact_cloud_text: bool = True
    cloud_blocked_workspaces: str = ""
    max_cloud_payload_bytes: int = Field(default=12000, ge=1024, le=64000)

    def allows_workspace_cloud(self, workspace_id: object) -> bool:
        blocked = {item.strip().casefold() for item in self.cloud_blocked_workspaces.split(",")}
        return "*" not in blocked and str(workspace_id).casefold() not in blocked
    dense_relevance_threshold: float = Field(default=0.55, ge=0.20, le=1)
    lexical_relevance_threshold: float = Field(default=0.35, ge=0, le=1)
    qdrant_endpoint: str = Field(
        default="http://127.0.0.1:6333",
        validation_alias="QDRANT_ENDPOINT",
    )
    qdrant_api_key: str = Field(validation_alias="QDRANT_API_KEY")
    chunk_size: int = 1000
    chunk_overlap: int = 200
    cors_origins: str = "http://127.0.0.1:3000,http://localhost:3000"

    @model_validator(mode="after")
    def validate_production_auth(self):
        if self.environment.lower() == "production":
            if len(self.jwt_secret.encode()) < 32:
                raise ValueError("Production JWT signing requires at least 32 bytes")
            origins = [origin.strip() for origin in self.cors_origins.split(",")]
            if any(not origin.startswith("https://") or "*" in origin for origin in origins):
                raise ValueError("Production CORS requires explicit HTTPS origins")
        return self

    @property
    def redis_url(self) -> str:
        password = quote(self.redis_password, safe="")
        return f"redis://:{password}@{self.redis_host}:{self.redis_port}/0"

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{quote(self.postgres_user, safe='')}:{quote(self.postgres_password, safe='')}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
