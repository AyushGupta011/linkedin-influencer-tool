"""Shared LLM exceptions, prompt hashing, and JSON parsing helpers."""

from __future__ import annotations

import hashlib
import json
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

TModel = TypeVar("TModel", bound=BaseModel)


class LLMError(Exception):
    """Base error for LLM provider failures."""


class ProviderConfigError(LLMError):
    """Provider is missing credentials or configuration."""


class ProviderUnavailableError(LLMError):
    """Provider returned HTTP 401/403/404 (model missing or auth rejected); fall back immediately."""


class ProviderRateLimitError(LLMError):
    """Provider returned HTTP 429."""


class ProviderServerError(LLMError):
    """Provider returned HTTP 5xx or network error."""


class ProviderTimeoutError(LLMError):
    """Provider request timed out."""


class ProviderSchemaError(LLMError):
    """Provider returned malformed JSON or failed Pydantic schema validation."""


class AllProvidersFailedError(LLMError):
    """Every configured provider in the chain failed."""

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = reasons
        super().__init__("All LLM providers failed: " + "; ".join(reasons))


def compute_prompt_hash(system_prompt: str, user_prompt: str, schema_name: str) -> str:
    """Compute deterministic SHA-256 hash for prompt-level caching."""
    payload = f"{schema_name}\n<<<SYS>>>\n{system_prompt}\n<<<USR>>>\n{user_prompt}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def strip_markdown_fences(raw_text: str) -> str:
    """Remove optional ```json ... ``` wrappers returned by some models."""
    text = raw_text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text


def parse_and_validate_json(raw_text: str, schema: type[TModel]) -> TModel:
    """Parse raw model text as JSON and validate against a Pydantic schema."""
    cleaned = strip_markdown_fences(raw_text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ProviderSchemaError(f"Invalid JSON from provider: {exc.msg}") from exc
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        raise ProviderSchemaError(f"Schema validation failed: {exc.error_count()} errors") from exc


def enforce_non_linkedin_endpoint(url: str) -> None:
    """Safety guard: prevent any outbound HTTP client from targeting linkedin.com."""
    lowered = url.lower()
    if "linkedin.com" in lowered:
        raise ValueError("Refusing outbound HTTP call to linkedin.com (Hard Rule 1).")
