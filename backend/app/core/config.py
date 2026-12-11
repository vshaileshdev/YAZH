from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    app_name: str = "Earn-to-Unlock API"
    environment: str = "development"
    database_url: str = "sqlite:///./yazh_dev.db"
    redis_url: str = "redis://localhost:6379/0"

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_postgres_driver(cls, v: str) -> str:
        val = str(v or "").strip()
        if val.startswith("postgres://"):
            return "postgresql+psycopg://" + val[len("postgres://"):]
        if val.startswith("postgresql://") and not val.startswith("postgresql+"):
            return "postgresql+psycopg://" + val[len("postgresql://"):]
        return val

    jwt_secret_key: str = "dev-only-change-me-32-bytes-minimum-secret"
    jwt_algorithm: str = "HS256"
    jwt_access_token_minutes: int = 15
    jwt_refresh_token_days: int = 30

    grant_hmac_secret: str = "dev-grant-signing-secret-change-me"
    media_encryption_key: str = ""
    legacy_media_encryption_keys: str = ""
    media_storage_dir: str = "encrypted_media"

    elevenlabs_api_key: str = ""
    elevenlabs_agent_id: str = ""
    elevenlabs_webhook_secret: str = ""
    elevenlabs_tts_model: str = "eleven_flash_v2_5"
    elevenlabs_voice_id: str = "EXAVITQu4vr4xnSDxMaL"
    fcm_credentials_json: str = ""
    emergent_api_key: str = ""
    emergent_llm_key: str = ""
    emergent_base_url: str = "https://integrations.emergentagent.com/llm"
    emergent_model: str = "gemini-2.5-flash"
    emergent_timeout_secs: float = 12.0
    gemini_api_key: str = ""
    llm_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"
    llm_fallback_model: str = "gemini-2.0-flash-lite"
    llm_max_calls_per_min: int = 6

    @property
    def resolved_emergent_key(self) -> str:
        key = (self.emergent_api_key or self.emergent_llm_key or "").strip()
        if not key and self.llm_api_key.strip().startswith("sk-emergent-"):
            return self.llm_api_key.strip()
        return key

    @property
    def resolved_gemini_key(self) -> str:
        key = (self.gemini_api_key or "").strip()
        if key:
            return key
        fb = (self.llm_api_key or "").strip()
        if fb and not fb.startswith(("sk-emergent-", "sk-or-")):
            return fb
        return ""

    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_ENV_FILE) if _BACKEND_ENV_FILE.exists() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
