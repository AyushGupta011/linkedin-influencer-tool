"""Framework-independent adapter interfaces (Protocols)."""

from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel

from app.domain.models import (
    AnalyzedCommenter,
    CommenterImportRow,
    CommenterRecord,
    DataLabel,
    LLMCallMetadata,
    PostCandidate,
    PostRecord,
    RunRecord,
    RunStatus,
)

TModel = TypeVar("TModel", bound=BaseModel)


class PostSource(Protocol):
    """Interface for discovering candidate LinkedIn posts."""

    def fetch_posts(self, phrase: str, limit: int = 10) -> list[PostCandidate]:
        """Return candidate posts for the given phrase without scraping LinkedIn."""
        ...


class CommenterSource(Protocol):
    """Interface for loading commenter rows from user-supplied CSV or test data."""

    def load_rows(self) -> tuple[list[CommenterImportRow], list[tuple[int, str, str | None]]]:
        """Return (valid_rows, raw_rejected_tuples[(row_num, reason, raw_id)])."""
        ...


class LLMProvider(Protocol):
    """Interface for an individual LLM backend capable of structured JSON output."""

    name: str
    model: str

    def is_configured(self) -> bool:
        """Return True when required credentials or local URL are configured."""
        ...

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        timeout_seconds: float,
    ) -> tuple[TModel, str]:
        """Call provider and return (validated_model, model_version)."""
        ...


class LLMCache(Protocol):
    """Prompt-hash cache for LLM structured responses."""

    def get(self, prompt_hash: str) -> tuple[str, str, str, str] | None:
        """Return (raw_json, provider, model, model_version) if cached."""
        ...

    def put(
        self,
        prompt_hash: str,
        raw_json: str,
        provider: str,
        model: str,
        model_version: str,
    ) -> None:
        """Store raw validated JSON keyed by prompt hash."""
        ...


class LLMRouterProtocol(Protocol):
    """Interface for the multi-provider LLM router."""

    def complete_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
    ) -> tuple[TModel, LLMCallMetadata]:
        """Return structured response and privacy-safe call metadata."""
        ...


class EmbeddingProvider(Protocol):
    """Interface for local text embeddings."""

    model_name: str
    license_name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Return dense L2-normalized vectors for the input texts."""
        ...


class RunRepository(Protocol):
    """Storage interface for runs, posts, commenters, and analysis outputs."""

    def create_run(self, run_id: str, phrase: str, data_label: DataLabel) -> RunRecord: ...
    def get_run(self, run_id: str) -> RunRecord | None: ...
    def list_runs(self) -> list[RunRecord]: ...
    def update_run_status(
        self,
        run_id: str,
        status: RunStatus,
        error_message: str | None = None,
        data_label: DataLabel | None = None,
    ) -> RunRecord: ...
    def save_candidate_posts(self, run_id: str, posts: list[PostCandidate]) -> list[PostRecord]: ...
    def get_posts(self, run_id: str, confirmed_only: bool = False) -> list[PostRecord]: ...
    def confirm_posts(self, run_id: str, posts: list[PostCandidate]) -> list[PostRecord]: ...
    def save_commenters(self, run_id: str, commenters: list[CommenterRecord]) -> list[CommenterRecord]: ...
    def get_commenters(self, run_id: str) -> list[CommenterRecord]: ...
    def save_analyses(self, run_id: str, analyses: list[AnalyzedCommenter]) -> None: ...
    def get_analyses(self, run_id: str) -> list[AnalyzedCommenter]: ...
    def purge_run(self, run_id: str) -> bool: ...
    def purge_all(self) -> int: ...
