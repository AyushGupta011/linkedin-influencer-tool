"""Multi-provider LLM router with retry, fallback, prompt-hash cache, and privacy-safe logs."""

from __future__ import annotations

import logging
import time
from typing import TypeVar

from pydantic import BaseModel

from app.adapters.llm.base import (
    AllProvidersFailedError,
    LLMError,
    ProviderConfigError,
    ProviderRateLimitError,
    ProviderSchemaError,
    ProviderUnavailableError,
    compute_prompt_hash,
    parse_and_validate_json,
)
from app.domain.interfaces import LLMCache, LLMProvider
from app.domain.models import LLMCallMetadata

TModel = TypeVar("TModel", bound=BaseModel)

logger = logging.getLogger("app.llm")


class LLMRouter:
    """Executes structured LLM requests across a configured provider chain."""

    def __init__(
        self,
        providers: list[LLMProvider],
        cache: LLMCache | None = None,
        max_retries: int = 1,
        timeout_seconds: float = 20.0,
        retry_backoff_seconds: float = 0.0,
    ) -> None:
        self.providers = providers
        self.cache = cache
        self.max_retries = max_retries
        self.timeout_seconds = timeout_seconds
        self.retry_backoff_seconds = retry_backoff_seconds

    def complete_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
    ) -> tuple[TModel, LLMCallMetadata]:
        prompt_hash = compute_prompt_hash(system_prompt, user_prompt, schema.__name__)
        hash_prefix = prompt_hash[:12]

        if self.cache is not None:
            cached = self.cache.get(prompt_hash)
            if cached is not None:
                raw_json, provider_name, model_name, model_version = cached
                try:
                    parsed = parse_and_validate_json(raw_json, schema)
                    logger.info(
                        "llm_call hash=%s provider=%s model=%s cache_hit=true outcome=ok",
                        hash_prefix,
                        provider_name,
                        model_name,
                    )
                    return parsed, LLMCallMetadata(
                        provider=provider_name,
                        model=model_name,
                        model_version=model_version,
                        cache_hit=True,
                        attempts=0,
                        latency_ms=0.0,
                    )
                except ProviderSchemaError:
                    # Stale or incompatible cache entry; ignore and recompute.
                    pass

        fallback_reasons: list[str] = []
        total_attempts = 0

        for provider in self.providers:
            if not provider.is_configured():
                reason = f"{provider.name}: unconfigured"
                fallback_reasons.append(reason)
                logger.info(
                    "llm_call hash=%s provider=%s model=%s cache_hit=false outcome=skip reason=unconfigured",
                    hash_prefix,
                    provider.name,
                    provider.model,
                )
                continue

            max_attempts = 1 + self.max_retries
            for attempt in range(1, max_attempts + 1):
                total_attempts += 1
                start = time.perf_counter()
                try:
                    parsed, model_version = provider.generate_structured(
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        schema=schema,
                        timeout_seconds=self.timeout_seconds,
                    )
                    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
                    if self.cache is not None:
                        self.cache.put(
                            prompt_hash=prompt_hash,
                            raw_json=parsed.model_dump_json(),
                            provider=provider.name,
                            model=provider.model,
                            model_version=model_version,
                        )
                    logger.info(
                        "llm_call hash=%s provider=%s model=%s cache_hit=false attempt=%d latency_ms=%.2f outcome=ok",
                        hash_prefix,
                        provider.name,
                        provider.model,
                        attempt,
                        latency_ms,
                    )
                    return parsed, LLMCallMetadata(
                        provider=provider.name,
                        model=provider.model,
                        model_version=model_version,
                        cache_hit=False,
                        attempts=total_attempts,
                        latency_ms=latency_ms,
                        fallback_reasons=fallback_reasons,
                    )
                except ProviderConfigError as exc:
                    reason = f"{provider.name}: {exc}"
                    fallback_reasons.append(reason)
                    break
                except ProviderUnavailableError as exc:
                    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
                    err_name = type(exc).__name__
                    logger.warning(
                        "llm_call hash=%s provider=%s model=%s cache_hit=false attempt=%d latency_ms=%.2f outcome=fallback error=%s",
                        hash_prefix,
                        provider.name,
                        provider.model,
                        attempt,
                        latency_ms,
                        err_name,
                    )
                    fallback_reasons.append(f"{provider.name} ({provider.model}): {err_name} - {exc}")
                    break
                except LLMError as exc:
                    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
                    err_name = type(exc).__name__
                    outcome = "retry" if attempt < max_attempts else "fallback"
                    logger.warning(
                        "llm_call hash=%s provider=%s model=%s cache_hit=false attempt=%d latency_ms=%.2f outcome=%s error=%s",
                        hash_prefix,
                        provider.name,
                        provider.model,
                        attempt,
                        latency_ms,
                        outcome,
                        err_name,
                    )
                    if attempt < max_attempts:
                        if isinstance(exc, ProviderRateLimitError) and self.retry_backoff_seconds > 0:
                            time.sleep(self.retry_backoff_seconds)
                    else:
                        fallback_reasons.append(f"{provider.name} ({provider.model}): {err_name} - {exc}")

        raise AllProvidersFailedError(fallback_reasons)
