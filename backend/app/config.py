"""Static configuration from environment variables.

Values that the user can change at runtime (LLM model, schedule times, ...) live in the
`app_settings` table; see `app.services.settings_store`.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://asi:asi@localhost:5432/asi"
    redis_url: str = "redis://localhost:6379/0"

    ollama_url: str = "http://192.168.0.84:11434"
    ollama_model: str = "gpt-oss:20b"
    ollama_embed_model: str = "bge-m3"
    ollama_num_ctx: int = 16384
    ollama_think: str = "low"
    ollama_timeout_s: int = 600

    data_dir: str = "./data"
    timezone: str = "Asia/Kolkata"

    # Sent to public feeds; identifies the tool, not the user.
    http_user_agent: str = "Mozilla/5.0 (compatible; AIStockIntelligence/0.1; research tool)"

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        for sub in ("reports", "charts", "uploads"):
            (p / sub).mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()


DISCLAIMER = (
    "For research and information purposes only. This is not investment advice or a "
    "recommendation to buy or sell any security. Data is from public sources and may be "
    "delayed, incomplete or inaccurate; verify with original filings before acting."
)
