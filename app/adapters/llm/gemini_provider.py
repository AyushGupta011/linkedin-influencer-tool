"""Google Gemini REST API provider adapter with structured JSON support."""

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


class GeminiProvider:
    """Calls Gemini generateContent REST API using x-goog-api-key header."""

    name = "gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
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
            raise ProviderConfigError("GEMINI_API_KEY is not set")

        endpoint = f"{self.BASE_URL}/{self.model}:generateContent"
        enforce_non_linkedin_endpoint(endpoint)

        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
                "responseJsonSchema": schema.model_json_schema(),
            },
        }
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }

        try:
            if self._client is not None:
                resp = self._client.post(
                    endpoint, json=payload, headers=headers, timeout=timeout_seconds
                )
            else:
                with httpx.Client(timeout=timeout_seconds) as client:
                    resp = client.post(endpoint, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Gemini request timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderServerError(f"Gemini network error: {type(exc).__name__}") from exc

        if resp.status_code == 429:
            raise ProviderRateLimitError("Gemini HTTP 429 rate limit")
        if resp.status_code >= 500:
            raise ProviderServerError(f"Gemini HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise ProviderServerError(f"Gemini HTTP {resp.status_code}")

        try:
            body = resp.json()
            content = body["candidates"][0]["content"]["parts"][0]["text"]
            model_version = str(body.get("modelVersion") or self.model)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderSchemaError("Gemini response envelope malformed") from exc

        parsed = parse_and_validate_json(content, schema)
        return parsed, model_version
