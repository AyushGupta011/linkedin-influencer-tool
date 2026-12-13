"""Google Gemini REST API provider adapter with structured JSON support."""

from __future__ import annotations

import json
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

    def _post(
        self,
        endpoint: str,
        payload: dict,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> httpx.Response:
        try:
            if self._client is not None:
                return self._client.post(
                    endpoint, json=payload, headers=headers, timeout=timeout_seconds
                )
            with httpx.Client(timeout=timeout_seconds) as client:
                return client.post(endpoint, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Gemini request timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderServerError(f"Gemini network error: {type(exc).__name__}") from exc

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

        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
                "responseJsonSchema": schema.model_json_schema(),
            },
        }

        resp = self._post(endpoint, payload, headers, timeout_seconds)

        # Fallback to plain JSON mime mode if a Gemini model rejects responseJsonSchema with HTTP 400
        if resp.status_code == 400:
            schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=True)
            fallback_payload = {
                "systemInstruction": {
                    "parts": [
                        {
                            "text": (
                                f"{system_prompt}\n\n"
                                "Return a single valid JSON object matching this JSON Schema:\n"
                                f"{schema_json}"
                            )
                        }
                    ]
                },
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json",
                },
            }
            resp = self._post(endpoint, fallback_payload, headers, timeout_seconds)

        if resp.status_code == 429:
            raise ProviderRateLimitError("Gemini HTTP 429 rate limit")
        if resp.status_code in {401, 403, 404}:
            raise ProviderUnavailableError(f"Gemini HTTP {resp.status_code}")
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
