"""Groq Chat Completions provider adapter with structured JSON support."""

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
    enforce_non_linkedin_endpoint,
    parse_and_validate_json,
)

TModel = TypeVar("TModel", bound=BaseModel)


class GroqProvider:
    """Calls Groq OpenAI-compatible chat completions endpoint."""

    name = "groq"
    ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(
        self,
        api_key: str,
        model: str = "llama-3.3-70b-versatile",
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self._client = client

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        timeout_seconds: float,
    ) -> tuple[TModel, str]:
        if not self.is_configured():
            raise ProviderConfigError("GROQ_API_KEY is not set")

        enforce_non_linkedin_endpoint(self.ENDPOINT)
        json_schema = schema.model_json_schema()
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": False,
                    "schema": json_schema,
                },
            },
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            if self._client is not None:
                resp = self._client.post(
                    self.ENDPOINT, json=payload, headers=headers, timeout=timeout_seconds
                )
            else:
                with httpx.Client(timeout=timeout_seconds) as client:
                    resp = client.post(self.ENDPOINT, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Groq request timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderServerError(f"Groq network error: {type(exc).__name__}") from exc

        if resp.status_code == 429:
            raise ProviderRateLimitError("Groq HTTP 429 rate limit")
        if resp.status_code >= 500:
            raise ProviderServerError(f"Groq HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise ProviderServerError(f"Groq HTTP {resp.status_code}")

        try:
            body = resp.json()
            content = body["choices"][0]["message"]["content"]
            model_version = str(body.get("model") or self.model)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderSchemaError("Groq response envelope malformed") from exc

        parsed = parse_and_validate_json(content, schema)
        return parsed, model_version
