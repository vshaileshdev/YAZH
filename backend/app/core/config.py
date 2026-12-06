from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    app_name: str = "Earn-to-Unlock API"
    environment: str = "development"
    database_url: str = "sqlite:///./yazh_dev.db"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret_key: str = "dev-only-change-me-32-bytes-minimum-secret"
    jwt_algorithm: str = "HS256"
    jwt_access_token_minutes: int = 15
    jwt_refresh_token_days: int = 30

    grant_hmac_secret: str = "dev-grant-signing-secret-change-me"
    media_encryption_key: str = ""
    media_storage_dir: str = "encrypted_media"

    elevenlabs_api_key: str = ""
    elevenlabs_agent_id: str = ""
    elevenlabs_webhook_secret: str = ""
    elevenlabs_tts_model: str = "eleven_flash_v2_5"
    fcm_credentials_json: str = ""
    llm_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"
    llm_fallback_model: str = "gemini-2.0-flash-lite"
    llm_max_calls_per_min: int = 6

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
