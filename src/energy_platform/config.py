"""Application settings, read from environment variables (see ``.env.example``)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://energy:energy@localhost:5432/energy"

    ote_endpoint: str = "https://www.ote-cr.cz/pw-data/services/PublicDataService"
    ote_http_timeout_seconds: float = Field(default=30, gt=0)
    ote_lookback_days: int = Field(default=1, ge=0)
    ote_publication_offset_seconds: int = Field(default=60, ge=0)

    worker_retry_seconds: int = Field(default=60, ge=1)
    worker_max_sleep_seconds: int = Field(default=30, ge=1)
    worker_heartbeat_path: str = "/tmp/worker-heartbeat"

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
