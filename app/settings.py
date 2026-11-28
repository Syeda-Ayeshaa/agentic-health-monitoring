from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Agentic Health Monitoring"
    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    postgres_enabled: bool = False
    postgres_url: SecretStr = SecretStr(
        "postgresql+asyncpg://postgres:postgres@localhost:5432/agentic_health"
    )
    neo4j_enabled: bool = False
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_username: str = "neo4j"
    neo4j_password: SecretStr = SecretStr("change-me")
    neo4j_database: str = "neo4j"
    openai_api_key: SecretStr = SecretStr("")
    llm_model: str = "gpt-4.1-mini"
    dependency_timeout_seconds: float = Field(default=5, gt=0, le=60)


@lru_cache
def get_settings() -> Settings:
    return Settings()
