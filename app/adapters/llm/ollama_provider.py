"""Optional local Ollama provider adapter."""

from __future__ import annotations

from typing import TypeVar

import httpx
from pydantic import BaseModel

from app.adapters.llm.base import (
    ProviderConfigError,
    ProviderRateLimitError,
    ProviderSchemaError,
    ProviderServerError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    enforce_non_linkedin_endpoint,
    parse_and_validate_json,
)

TModel = TypeVar("TModel", bound=BaseModel)


class OllamaProvider:
    """Calls local Ollama /api/chat endpoint with JSON schema format."""

    name = "ollama"

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "llama3.2:3b",
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._client = client

    def is_configured(self) -> bool:
        return bool(self.base_url and self.model)

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        timeout_seconds: float,
    ) -> tuple[TModel, str]:
        if not self.is_configured():
            raise ProviderConfigError("Ollama base URL or model is not configured")

        endpoint = f"{self.base_url}/api/chat"
        enforce_non_linkedin_endpoint(endpoint)

        payload = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": 0.1},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "format": schema.model_json_schema(),
        }

        try:
            if self._client is not None:
                resp = self._client.post(endpoint, json=payload, timeout=timeout_seconds)
            else:
                with httpx.Client(timeout=timeout_seconds, trust_env=False) as client:
                    resp = client.post(endpoint, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Ollama request timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderServerError(f"Ollama connection error: {type(exc).__name__}") from exc

        if resp.status_code == 429:
            raise ProviderRateLimitError("Ollama HTTP 429")
        if resp.status_code == 404:
            raise ProviderUnavailableError(f"Ollama HTTP 404 (model {self.model} not pulled)")
        if resp.status_code >= 400:
            raise ProviderServerError(f"Ollama HTTP {resp.status_code}")

        try:
            body = resp.json()
            content = body["message"]["content"]
            model_version = str(body.get("model") or self.model)
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderSchemaError("Ollama response envelope malformed") from exc

        parsed = parse_and_validate_json(content, schema)
        return parsed, model_version
