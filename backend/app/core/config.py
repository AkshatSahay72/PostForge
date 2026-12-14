from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PostForge"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173"

    # Database (Neon Postgres)
    database_url: str = "postgresql://postgres:postgres@localhost:5432/postforge"

    # Auth (JWT)
    jwt_secret_key: str = "change-me-to-a-long-random-secret"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60 * 24 * 7
    admin_api_key: str = "change-me-admin-secret"

    # Cloudflare R2 (S3-compatible)
    r2_endpoint_url: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket_name: str = "postforge"
    r2_public_base_url: str = ""

    # LLM (Groq)
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_max_tokens: int = 600
    default_daily_llm_quota: int = 10

    # Uploads & Photo Pipeline
    max_upload_size_bytes: int = 10 * 1024 * 1024  # 10 MB
    shop_storage_cap_bytes: int = 100 * 1024 * 1024  # 100 MB per shop
    photo_cleanup_days: int = 30
    enable_bg_removal: bool = False
    bg_removal_model: str = "u2netp"
    bg_removal_timeout_seconds: int = 15

    # Presence Coach & Official Instagram API (no scraping)
    token_encryption_key: str = ""
    instagram_app_id: str = ""
    instagram_app_secret: str = ""
    instagram_redirect_uri: str = "http://localhost:5173/growth"
    use_mock_instagram: bool = True
    enable_insights_screenshot_ocr: bool = False
    enable_local_benchmarking: bool = False

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        """Ensure PostgreSQL URLs use the psycopg v3 SQLAlchemy driver."""
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value[len("postgres://") :]
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value[len("postgresql://") :]
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
