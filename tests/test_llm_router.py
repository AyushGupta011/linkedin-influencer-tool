"""Phase 1 tests: LLM router fallback on 429, 5xx, timeout, invalid JSON, caching, and privacy."""

from __future__ import annotations

import json
import logging

import httpx
import pytest
from pydantic import BaseModel

from app.adapters.llm.base import (
    AllProvidersFailedError,
    enforce_non_linkedin_endpoint,
)
from app.adapters.llm.gemini_provider import GeminiProvider
from app.adapters.llm.groq_provider import GroqProvider
from app.adapters.llm.ollama_provider import OllamaProvider
from app.adapters.llm.router import LLMRouter
from app.adapters.storage.db import make_engine, make_session_factory
from app.adapters.storage.migrations import run_migrations
from app.adapters.storage.repository import SqliteLLMCache
from app.config import Settings
from app.services.pipeline import build_llm_router


class SampleOutput(BaseModel):
    label: str
    score: int


def _make_cache(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'cache.db').as_posix()}")
    run_migrations(engine)
    return SqliteLLMCache(make_session_factory(engine))


def test_fallback_from_groq_429_to_gemini(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="app.llm")
    groq_calls = 0
    gemini_calls = 0

    def groq_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal groq_calls
        groq_calls += 1
        return httpx.Response(429, json={"error": {"message": "rate limit"}})

    def gemini_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        gemini_calls += 1
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": json.dumps({"label": "consultant", "score": 82})}]
                        }
                    }
                ],
            },
        )

    groq = GroqProvider(
        api_key="test-groq-key",
        model="llama-3.3-70b-versatile",
        client=httpx.Client(transport=httpx.MockTransport(groq_handler)),
    )
    gemini = GeminiProvider(
        api_key="test-gemini-key",
        model="gemini-2.5-flash",
        client=httpx.Client(transport=httpx.MockTransport(gemini_handler)),
    )
    router = LLMRouter(providers=[groq, gemini], cache=_make_cache(tmp_path), max_retries=1)

    result, meta = router.complete_structured(
        system_prompt="Classify profile",
        user_prompt="Sensitive Name Jane Doe https://linkedin.com/in/janedoe",
        schema=SampleOutput,
    )

    assert result.label == "consultant"
    assert result.score == 82
    assert groq_calls == 2  # 1 initial + 1 retry before fallback
    assert gemini_calls == 1
    assert meta.provider == "gemini"
    assert meta.model == "gemini-2.5-flash"
    assert meta.model_version == "gemini-2.5-flash-001"
    assert meta.cache_hit is False
    assert any("ProviderRateLimitError" in r for r in meta.fallback_reasons)

    # Privacy guarantee: no personal data in logs
    log_text = caplog.text
    assert "Sensitive Name" not in log_text
    assert "Jane Doe" not in log_text
    assert "janedoe" not in log_text
    assert "provider=groq" in log_text
    assert "provider=gemini" in log_text


def test_fallback_on_invalid_json_then_cache_hit(tmp_path):
    groq_calls = 0
    gemini_calls = 0

    def groq_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal groq_calls
        groq_calls += 1
        # First invalid JSON, second missing required field (schema failure)
        if groq_calls == 1:
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "not valid json {"}}]}
            )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps({"label": "only_label"})}}]}
        )

    def gemini_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        gemini_calls += 1
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash",
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps({"label": "advisor", "score": 77})}]}}
                ],
            },
        )

    cache = _make_cache(tmp_path)
    groq = GroqProvider(
        api_key="test-groq-key",
        client=httpx.Client(transport=httpx.MockTransport(groq_handler)),
    )
    gemini = GeminiProvider(
        api_key="test-gemini-key",
        client=httpx.Client(transport=httpx.MockTransport(gemini_handler)),
    )
    router = LLMRouter(providers=[groq, gemini], cache=cache, max_retries=1)

    res1, meta1 = router.complete_structured(
        system_prompt="Classify",
        user_prompt="Test Person 01",
        schema=SampleOutput,
    )
    assert res1.label == "advisor"
    assert groq_calls == 2
    assert gemini_calls == 1
    assert meta1.cache_hit is False

    # Second identical call hits SQLite cache without calling any HTTP transport
    res2, meta2 = router.complete_structured(
        system_prompt="Classify",
        user_prompt="Test Person 01",
        schema=SampleOutput,
    )
    assert res2 == res1
    assert meta2.cache_hit is True
    assert meta2.provider == "gemini"
    assert groq_calls == 2
    assert gemini_calls == 1


def test_retry_recovers_before_fallback(tmp_path):
    calls = 0

    def groq_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(200, json={"choices": [{"message": {"content": "{broken"}}]})
        return httpx.Response(
            200,
            json={
                "model": "llama-3.3-70b-versatile",
                "choices": [{"message": {"content": '```json\n{"label": "trustee", "score": 90}\n```'}}],
            },
        )

    groq = GroqProvider(
        api_key="k",
        client=httpx.Client(transport=httpx.MockTransport(groq_handler)),
    )
    router = LLMRouter(providers=[groq], cache=_make_cache(tmp_path), max_retries=1)
    res, meta = router.complete_structured(
        system_prompt="s", user_prompt="u", schema=SampleOutput
    )
    assert calls == 2
    assert res.label == "trustee"
    assert meta.provider == "groq"


def test_timeout_and_5xx_fallback_to_ollama(tmp_path):
    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    def server_err_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    def ollama_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "llama3.2:3b",
                "message": {"content": json.dumps({"label": "other", "score": 45})},
            },
        )

    groq = GroqProvider(
        api_key="k1", client=httpx.Client(transport=httpx.MockTransport(timeout_handler))
    )
    gemini = GeminiProvider(
        api_key="k2", client=httpx.Client(transport=httpx.MockTransport(server_err_handler))
    )
    ollama = OllamaProvider(
        base_url="http://localhost:11434",
        model="llama3.2:3b",
        client=httpx.Client(transport=httpx.MockTransport(ollama_handler)),
    )
    router = LLMRouter(providers=[groq, gemini, ollama], cache=_make_cache(tmp_path), max_retries=1)
    res, meta = router.complete_structured(
        system_prompt="s", user_prompt="u", schema=SampleOutput
    )
    assert res.label == "other"
    assert meta.provider == "ollama"
    assert len(meta.fallback_reasons) == 2


def test_all_providers_failed_raises(tmp_path):
    groq = GroqProvider(api_key="")
    gemini = GeminiProvider(api_key="")
    router = LLMRouter(providers=[groq, gemini], cache=_make_cache(tmp_path))
    with pytest.raises(AllProvidersFailedError):
        router.complete_structured(system_prompt="s", user_prompt="u", schema=SampleOutput)


def test_refuses_linkedin_outbound_http():
    with pytest.raises(ValueError, match="linkedin.com"):
        enforce_non_linkedin_endpoint("https://www.linkedin.com/posts/abc")


def test_groq_uses_json_object_and_gemini_recovers_from_400_schema(tmp_path):
    def groq_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.read().decode("utf-8"))
        assert body["response_format"] == {"type": "json_object"}
        return httpx.Response(400, json={"error": {"type": "invalid_request_error"}})

    gemini_payloads: list[dict] = []

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.read().decode("utf-8"))
        gemini_payloads.append(body)
        if "responseJsonSchema" in body["generationConfig"]:
            return httpx.Response(400, json={"error": {"message": "schema unsupported"}})
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash",
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps({"label": "ok", "score": 70})}]}}
                ],
            },
        )

    groq = GroqProvider(
        api_key="k1", client=httpx.Client(transport=httpx.MockTransport(groq_handler))
    )
    gemini = GeminiProvider(
        api_key="k2", client=httpx.Client(transport=httpx.MockTransport(gemini_handler))
    )
    router = LLMRouter(providers=[groq, gemini], cache=_make_cache(tmp_path), max_retries=1)
    res, meta = router.complete_structured(system_prompt="s", user_prompt="u", schema=SampleOutput)
    assert res.label == "ok"
    assert meta.provider == "gemini"
    assert len(gemini_payloads) == 2
    assert any("Groq HTTP 400" in r for r in meta.fallback_reasons)


def test_build_llm_router_includes_secondary_models(tmp_path):
    router = build_llm_router(
        Settings(_env_file=None, groq_api_key="g", gemini_api_key="m"),
        cache=_make_cache(tmp_path),
    )
    chain = [(p.name, p.model) for p in router.providers]
    assert chain == [
        ("groq", "llama-3.3-70b-versatile"),
        ("gemini", "gemini-2.5-flash"),
        ("groq", "llama-3.1-8b-instant"),
        ("gemini", "gemini-2.5-flash-lite"),
        ("gemini", "gemini-3-flash-preview"),
        ("gemini", "gemini-2.5-pro"),
        ("gemini", "gemini-3-pro-preview"),
        ("ollama", "llama3.2:3b"),
    ]


def test_404_model_not_found_falls_back_immediately_without_retry(tmp_path):
    gemini_calls = 0

    def gemini_404(_request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        gemini_calls += 1
        return httpx.Response(404, json={"error": {"message": "model not found"}})

    def groq_ok(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "llama-3.1-8b-instant",
                "choices": [{"message": {"content": json.dumps({"label": "advisor", "score": 80})}}],
            },
        )

    gemini = GeminiProvider(
        api_key="k1",
        model="gemini-missing",
        client=httpx.Client(transport=httpx.MockTransport(gemini_404)),
    )
    groq = GroqProvider(
        api_key="k2",
        model="llama-3.1-8b-instant",
        client=httpx.Client(transport=httpx.MockTransport(groq_ok)),
    )
    router = LLMRouter(providers=[gemini, groq], cache=_make_cache(tmp_path), max_retries=1)
    res, meta = router.complete_structured(system_prompt="s", user_prompt="u", schema=SampleOutput)
    assert gemini_calls == 1
    assert res.label == "advisor"
    assert meta.provider == "groq"
    assert any("HTTP 404" in r for r in meta.fallback_reasons)
