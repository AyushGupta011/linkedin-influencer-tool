"""Application configuration loaded from environment variables and YAML configs."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings sourced from .env and environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'app.db').as_posix()}"
    log_level: str = "INFO"
    demo_test_only: bool = False
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    cors_origin_regex: str = r"https://.*\.vercel\.app"

    # Search API configuration
    search_provider: str = "serper"
    profile_enrich_provider: str = "auto"
    serper_api_key: str = ""
    tavily_api_key: str = ""

    # LLM provider chain configuration
    llm_provider_chain: str = "groq,gemini,ollama"
    llm_timeout_seconds: float = 20.0
    llm_max_retries: int = 1

    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_fallback_model: str = "llama-3.1-8b-instant"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_fallback_model: str = "gemini-2.5-flash-lite"
    gemini_extra_models: str = "gemini-3-flash-preview,gemini-2.5-pro,gemini-3-pro-preview"

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:3b"

    # Embeddings (gemini | sentence_transformer)
    embedding_provider: str = "gemini"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = 768
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_device: str = "cpu"

    # Personas config path
    personas_config_path: Path = Field(default=PROJECT_ROOT / "config" / "personas.yaml")

    @property
    def provider_chain_list(self) -> list[str]:
        return [p.strip().lower() for p in self.llm_provider_chain.split(",") if p.strip()]

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_profile_enrich_provider(self) -> str:
        """Use explicit PROFILE_ENRICH_PROVIDER, else prefer serper when SERPER_API_KEY is set."""
        explicit = self.profile_enrich_provider.strip().lower()
        if explicit and explicit != "auto":
            return explicit
        if self.serper_api_key.strip():
            return "serper"
        return self.search_provider.strip().lower()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


def load_personas_config(path: Path | None = None) -> dict[str, Any]:
    """Load persona descriptions, scoring weights, and baseline keywords."""
    target = path or get_settings().personas_config_path
    with target.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)
