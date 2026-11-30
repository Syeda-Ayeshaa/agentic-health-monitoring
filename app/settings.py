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
    redis_enabled: bool = False
    redis_url: SecretStr = SecretStr("redis://localhost:6379/0")
    neo4j_enabled: bool = False
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_username: str = "neo4j"
    neo4j_password: SecretStr = SecretStr("change-me")
    neo4j_database: str = "neo4j"
    gemini_api_key: SecretStr = SecretStr("")
    llm_model: str = "gemini-3.5-flash-lite"
    llm_temperature: float = Field(default=0.5, ge=0, le=2)
    llm_top_p: float = Field(default=0.95, ge=0, le=1)
    llm_max_completion_tokens: int = Field(default=4096, gt=0)
    llm_reasoning_effort: Literal["low", "medium", "high"] = "medium"
    llm_timeout_seconds: float = Field(default=90, gt=0, le=300)
    dependency_timeout_seconds: float = Field(default=5, gt=0, le=60)
    graph_outbox_batch_size: int = Field(default=100, gt=0, le=1000)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimensions: int = Field(default=384, gt=0, le=4096)
    embedding_cache_dir: Path = Path("var/embeddings")
    prescription_storage_dir: Path = Path("var/prescriptions")
    prescription_max_upload_bytes: int = Field(default=10_000_000, gt=0, le=50_000_000)
    prescription_max_pages: int = Field(default=8, gt=0, le=8)


@lru_cache
def get_settings() -> Settings:
    return Settings()
