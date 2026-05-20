"""
Configuration module — all settings loaded from environment variables.

Uses Pydantic Settings for validation, type coercion, and .env file support.
Single source of truth for all configuration values.
"""

from pathlib import Path

from pydantic_settings import BaseSettings
from pydantic import Field
from functools import lru_cache

# Project root — two levels up from this file (app/config.py → backend/ → root/)
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # --- Grok (xAI) — default LLM provider ---
    grok_api_key: str = Field(..., description="xAI Grok API key")
    grok_model: str = Field("grok-4.3", description="Grok model to use")
    grok_base_url: str = Field("https://api.x.ai/v1", description="xAI API base URL")

    # --- OpenAI (optional fallback) ---
    openai_api_key: str = Field("", description="OpenAI API key (optional)")
    openai_model: str = Field("gpt-4o-mini", description="OpenAI model (optional)")

    # --- Google OAuth 2.0 ---
    google_client_id: str = Field(..., description="Google OAuth client ID")
    google_client_secret: str = Field(..., description="Google OAuth client secret")
    google_redirect_uri: str = Field(
        "http://localhost:8000/api/auth/google/callback",
        description="OAuth redirect URI",
    )

    # --- Security ---
    encryption_key: str = Field(..., description="Fernet key for token encryption")
    secret_key: str = Field(..., description="Session signing secret")

    # --- App ---
    cors_origins: str = Field(
        "http://localhost:5173", description="Comma-separated CORS origins"
    )
    log_level: str = Field("INFO", description="Logging level")

    # --- Database ---
    database_url: str = Field(
        "sqlite+aiosqlite:///./calendar_bot.db",
        description="SQLite database path",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a list."""
        return [origin.strip() for origin in self.cors_origins.split(",")]

    @property
    def google_scopes(self) -> list[str]:
        """Google Calendar OAuth scopes — minimal required permissions."""
        return [
            "https://www.googleapis.com/auth/calendar.readonly",
            "https://www.googleapis.com/auth/calendar.events",
        ]

    model_config = {
        "env_file": str(ENV_FILE),
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        "extra": "ignore",  # Ignore unknown env vars (e.g. ANTHROPIC_API_KEY from other projects)
    }


@lru_cache()
def get_settings() -> Settings:
    """Cached settings singleton — loaded once, reused everywhere."""
    return Settings()
