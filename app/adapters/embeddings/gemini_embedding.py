"""Google Gemini REST API embedding provider (gemini-embedding-001)."""

from __future__ import annotations

import logging
import math
import time

import httpx

from app.adapters.llm.base import (
    ProviderConfigError,
    ProviderRateLimitError,
    ProviderSchemaError,
    ProviderServerError,
    ProviderTimeoutError,
    enforce_non_linkedin_endpoint,
)

logger = logging.getLogger("app.embeddings")


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


class GeminiEmbeddingProvider:
    """Calls Gemini batchEmbedContents REST API so deployment needs no local PyTorch."""

    license_name = "Google Gemini API"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
    MAX_BATCH_SIZE = 50

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gemini-embedding-001",
        output_dimensionality: int = 768,
        timeout_seconds: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key.strip()
        self.model_name = model_name
        self.output_dimensionality = output_dimensionality
        self.timeout_seconds = timeout_seconds
        self._client = client

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self.api_key:
            raise ProviderConfigError(
                "GEMINI_API_KEY is not set (required when EMBEDDING_PROVIDER=gemini)."
            )

        endpoint = f"{self.BASE_URL}/{self.model_name}:batchEmbedContents"
        enforce_non_linkedin_endpoint(endpoint)

        all_vectors: list[list[float]] = []
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }

        for start in range(0, len(texts), self.MAX_BATCH_SIZE):
            chunk = texts[start : start + self.MAX_BATCH_SIZE]
            payload = {
                "requests": [
                    {
                        "model": f"models/{self.model_name}",
                        "content": {"parts": [{"text": t}]},
                        "taskType": "SEMANTIC_SIMILARITY",
                        "outputDimensionality": self.output_dimensionality,
                    }
                    for t in chunk
                ]
            }

            t0 = time.perf_counter()
            try:
                if self._client is not None:
                    resp = self._client.post(
                        endpoint, json=payload, headers=headers, timeout=self.timeout_seconds
                    )
                else:
                    with httpx.Client(timeout=self.timeout_seconds) as client:
                        resp = client.post(endpoint, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                raise ProviderTimeoutError("Gemini embedding request timed out") from exc
            except httpx.HTTPError as exc:
                raise ProviderServerError(
                    f"Gemini embedding network error: {type(exc).__name__}"
                ) from exc

            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if resp.status_code == 429:
                raise ProviderRateLimitError("Gemini embedding HTTP 429 rate limit")
            if resp.status_code >= 400:
                raise ProviderServerError(f"Gemini embedding HTTP {resp.status_code}")

            try:
                data = resp.json()
                raw_embeddings = data["embeddings"]
                if len(raw_embeddings) != len(chunk):
                    raise ValueError("Embedding count mismatch")
                for item in raw_embeddings:
                    vals = [float(x) for x in item["values"]]
                    all_vectors.append(_l2_normalize(vals))
            except (ValueError, KeyError, TypeError) as exc:
                raise ProviderSchemaError("Gemini embedding response malformed") from exc

            logger.info(
                "embedding_batch provider=gemini model=%s count=%d latency_ms=%.2f",
                self.model_name,
                len(chunk),
                latency_ms,
            )

        return all_vectors
