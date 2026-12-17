from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlsplit

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Profile(BaseModel):
    capability: int = Field(default=2, ge=0, le=3)
    cost: int = Field(default=2, ge=1, le=3)
    latency_ms: int = Field(default=2000, ge=1, le=120000)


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
    session_max_hours: int = Field(default=24, ge=1, le=168)
    auth_web_origin: str = ""
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_from: str = ""
    smtp_username: str = ""
    smtp_password: SecretStr | None = None
    smtp_security: str = Field(default="starttls", pattern=r"^(starttls|tls|none)$")
    google_client_id: str = ""
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str = ""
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
    embedding_model: str = ""
    embedding_cache_dir: str = "/models"
    embedding_batch_size: int = Field(default=16, ge=1, le=64)
    qdrant_endpoint: str = Field(
        default="http://127.0.0.1:6333",
        validation_alias="QDRANT_ENDPOINT",
    )
    qdrant_api_key: str = Field(validation_alias="QDRANT_API_KEY")
    chunk_size: int = Field(default=1000, gt=0)
    chunk_overlap: int = Field(default=200, ge=0)
    cors_origins: str = "http://127.0.0.1:3000,http://localhost:3000"

    research_cloud_enabled: bool = False
    research_semantic_memory_enabled: bool = False
    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-20b"
    gemini_model: str = "gemini-3.1-flash-lite"
    openai_model: str = "gpt-5.4-mini"
    research_allow_paid: bool = False
    research_paid_providers: str = "openai"
    research_routing_profiles: dict[str, Profile] = Field(default_factory=dict)
    research_json_providers: str = ""
    research_synthetic_traces: bool = False
    research_graph_inference_enabled: bool = False
    research_provider_calls: int = Field(default=7, ge=2, le=20)
    research_tool_calls: int = Field(default=10, ge=1, le=30)
    research_search_attempts: int = Field(default=7, ge=1, le=20)
    research_token_budget: int = Field(default=44000, ge=10000, le=150000)
    research_context_chars: int = Field(default=8500, ge=3000, le=22000)
    research_timeout: float = Field(default=45, ge=5, le=120)

    @model_validator(mode="after")
    def validate_production_auth(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("Chunk overlap must be smaller than chunk size")
        production = self.environment.lower() == "production"
        origins = [origin.strip() for origin in self.cors_origins.split(",")]
        if not self.auth_web_origin:
            self.auth_web_origin = origins[0]
        if self.auth_web_origin not in origins:
            raise ValueError("AUTH_WEB_ORIGIN must be a configured browser origin")
        for value in [*origins, *([self.google_redirect_uri] if self.google_redirect_uri else [])]:
            url = urlsplit(value)
            if (not url.hostname or url.username or url.password or url.query or url.fragment
                    or "*" in value or (url.scheme != "https" and (
                        self.secure_cookies or url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1"}
                    ))):
                raise ValueError("Production CORS requires explicit HTTPS origins")
            expected_path = "/auth/google/callback" if value == self.google_redirect_uri else ""
            if url.path != expected_path:
                raise ValueError("Configure an exact origin or Google callback URL")
        if bool(self.smtp_username) != bool(self.smtp_password and self.smtp_password.get_secret_value()):
            raise ValueError("Configure both SMTP username and password")
        if self.smtp_host and (not self.smtp_from or "\n" in self.smtp_from or "\r" in self.smtp_from):
            raise ValueError("Configure a valid SMTP sender")
        if self.secure_cookies:
            if (len(self.jwt_secret.encode()) < 32 or len(set(self.jwt_secret)) < 12
                    or self.jwt_secret.lower().startswith(("replace", "change", "example"))):
                raise ValueError("Public HTTPS mode requires a randomly generated JWT signing secret")
            if (production and not self.smtp_host) or (self.smtp_host and self.smtp_security == "none"):
                raise ValueError("Public HTTPS mode requires encrypted SMTP when account email is enabled")
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.environment.lower() in {"production", "codespaces"}

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id.endswith(".apps.googleusercontent.com")
                    and not self.google_client_id.startswith("replace-")
                    and self.google_client_secret
                    and self.google_client_secret.get_secret_value()
                    and not self.google_client_secret.get_secret_value().startswith("replace-")
                    and self.google_redirect_uri)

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
