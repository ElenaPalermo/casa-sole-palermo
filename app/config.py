"""Application settings, read from environment variables and the .env file.

Lives outside app/core on purpose: it also contains channel settings
(CORS, WhatsApp, Telegram) that the core must not know about.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    app_env: Literal["development", "production"] = "development"
    log_level: str = "INFO"

    # --- LLM ---
    llm_provider: Literal["mock", "anthropic"] = "mock"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-haiku-5-5"
    llm_max_tokens: int = Field(default=400, ge=50, le=2000)
    llm_timeout_seconds: float = Field(default=20, gt=0)
    llm_daily_limit: int = Field(default=300, ge=0)  # paid LLM calls per day (UTC)

    # --- Retrieval (RAG) ---
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    knowledge_base_dir: str = "knowledge_base"
    index_dir: str = "data/index"
    retrieval_top_k: int = Field(default=4, ge=1, le=20)
    similarity_threshold: float = Field(default=0.25, ge=-1, le=1)

    # --- Web API ---
    max_message_length: int = Field(default=500, ge=1, le=2000)
    rate_limit_per_minute: int = Field(default=20, ge=1)
    cors_origins: str = "http://localhost:8000"  # comma-separated list
    # How many proxies in front of the app append to X-Forwarded-For (Cloud Run: 1).
    # 0 = use the direct connection address (local run).
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)

    # --- WhatsApp Business (Meta Cloud API) ---
    whatsapp_dry_run: bool = True
    whatsapp_verify_token: SecretStr = SecretStr("change-me")
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_access_token: SecretStr | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_graph_api_version: str = "v27.0"

    # --- Telegram (Bot API) ---
    telegram_dry_run: bool = True
    telegram_bot_token: SecretStr | None = None  # from @BotFather
    # Random string given to setWebhook; Telegram sends it back on every call.
    telegram_webhook_secret: SecretStr | None = None
    # The hosts' chat with the bot (send /chatid to the bot to get it): handoff notifications.
    telegram_hosts_chat_id: int | None = None

    @field_validator(
        "anthropic_api_key",
        "whatsapp_app_secret",
        "whatsapp_access_token",
        "telegram_bot_token",
        "telegram_webhook_secret",
        "telegram_hosts_chat_id",
        mode="before",
    )
    @classmethod
    def _empty_secret_is_none(cls, value: object) -> object:
        """Treat `KEY=` (empty value in .env) as "not set", not as an empty key."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return the settings, created once and reused (cached)."""
    return Settings()
