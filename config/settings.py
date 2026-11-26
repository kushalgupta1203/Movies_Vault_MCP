"""Application settings loaded from environment / .env (secrets are SecretStr)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # TMDB
    tmdb_api_key: SecretStr | None = Field(default=None, alias="TMDB_API_KEY")
    tmdb_api_read_access_token: SecretStr | None = Field(
        default=None, alias="TMDB_API_READ_ACCESS_TOKEN"
    )
    tmdb_base_url: str = "https://api.themoviedb.org/3"
    tmdb_image_base_url: str = "https://image.tmdb.org/t/p"
    tmdb_connect_timeout: float = 5.0
    tmdb_read_timeout: float = 15.0
    tmdb_max_retries: int = Field(default=6, alias="TMDB_MAX_RETRIES")
    tmdb_cache_ttl_seconds: int = 3600

    # LLM
    gemini_api_key: SecretStr | None = Field(default=None, alias="GEMINI_API_KEY")
    llm_provider: str = Field(default="gemini", alias="LLM_PROVIDER")
    llm_model: str = Field(default="gemini-3.5-flash", alias="LLM_MODEL")
    llm_fallback_models: str = Field(
        default="gemini-3.5-flash-lite,gemini-3.1-flash-lite", alias="LLM_FALLBACK_MODELS"
    )
    llm_temperature: float = Field(default=0.2, alias="LLM_TEMPERATURE")
    llm_timeout_seconds: float = Field(default=120.0, alias="LLM_TIMEOUT_SECONDS")

    # MCP
    mcp_transport: Literal["stdio", "http"] = Field(default="http", alias="MCP_TRANSPORT")
    mcp_host: str = Field(default="127.0.0.1", alias="MCP_HOST")
    mcp_port: int = Field(default=8765, alias="MCP_PORT")
    mcp_autostart_server: bool = Field(default=True, alias="MCP_AUTOSTART_SERVER")

    # Agent
    max_agent_iterations: int = Field(default=6, alias="MAX_AGENT_ITERATIONS")

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @property
    def mcp_url(self) -> str:
        return f"http://{self.mcp_host}:{self.mcp_port}/mcp"

    def config_status(self) -> dict[str, bool]:
        """Booleans only; never exposes secret values."""
        return {
            "TMDB_API_KEY": self.tmdb_api_key is not None,
            "TMDB_API_READ_ACCESS_TOKEN": self.tmdb_api_read_access_token is not None,
            "GEMINI_API_KEY": self.gemini_api_key is not None,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
