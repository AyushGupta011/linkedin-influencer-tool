"""Phase 4 tests: embeddings, LLM classification scoring, breakdown, keyword baseline, and caching."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.embeddings.gemini_embedding import GeminiEmbeddingProvider
from app.adapters.embeddings.sentence_transformer import SentenceTransformerEmbeddingProvider
from app.adapters.llm.base import ProviderConfigError, ProviderRateLimitError
from app.adapters.llm.groq_provider import GroqProvider
from app.adapters.llm.router import LLMRouter
from app.config import Settings
from app.adapters.sources.csv_commenters import (
    CsvCommenterSource,
    deduplicate_commenters_and_build_coverage,
)
from app.adapters.storage.db import make_engine, make_session_factory
from app.adapters.storage.migrations import run_migrations
from app.adapters.storage.repository import SqliteLLMCache, SqliteRunRepository
from app.domain.models import (
    AccessMethod,
    DataLabel,
    DataSufficiency,
    PostCandidate,
    RunStatus,
)
from app.domain.scoring import (
    build_profile_text,
    compute_embedding_similarity_score,
    compute_keyword_baseline_score,
)
from app.main import create_app
from app.services.pipeline import analyze_run, build_embedding_provider


class DeterministicFakeEmbeddings:
    """Fast local test embedding provider simulating persona vs non-persona alignment."""

    model_name = "fake-minilm-test"
    license_name = "Apache-2.0"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for t in texts:
            low = t.lower()
            k12 = 1.0 if any(w in low for w in ("school", "principal", "consultant", "k12", "trustee", "k-12")) else 0.05
            sales = 1.0 if any(w in low for w in ("advisor", "network", "b2b", "partnership", "director")) else 0.05
            noise = 1.0 if k12 < 0.1 and sales < 0.1 else 0.1
            norm = (k12**2 + sales**2 + noise**2) ** 0.5
            vectors.append([k12 / norm, sales / norm, noise / norm])
        return vectors


def test_embedding_similarity_and_keyword_baseline():
    emb = DeterministicFakeEmbeddings()
    vecs = emb.embed_texts(
        [
            "Independent education consultant advising K-12 school principals",
            "Former Principal & K12 School Advisor working with multiple schools",
            "Software developer commenting Nice post!",
        ]
    )
    high = compute_embedding_similarity_score(vecs[1], [(1.0, vecs[0])])
    low = compute_embedding_similarity_score(vecs[2], [(1.0, vecs[0])])
    assert high > 80.0
    assert low < 40.0


def test_pipeline_ranks_relevant_above_thin_and_caches(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'p4.db').as_posix()}")
    run_migrations(engine)
    sf = make_session_factory(engine)
    repo = SqliteRunRepository(sf)
    cache = SqliteLLMCache(sf)

    repo.create_run("run-p4", "K12 B2B Sales", DataLabel.TEST)
    posts = repo.confirm_posts(
        "run-p4",
        [
            PostCandidate(
                url=f"https://example.invalid/posts/p-{i}",
                author=f"Test Author {i}",
                access_method=AccessMethod.TEST_DATA,
                data_label=DataLabel.TEST,
            )
            for i in range(1, 6)
        ],
    )

    csv_text = (
        "post_url,name,profile_url,headline,organisation,location,comment_text\n"
        "https://example.invalid/posts/p-1,Test Person 01,https://example.invalid/in/test-person-01,Former Principal & K12 Consultant,EdBridge Advisors,Delhi,In our 14 partner CBSE schools the budget cycle closes in January so vendor demos must happen in Q3.\n"
        "https://example.invalid/posts/p-2,Test Person 01,https://example.invalid/in/test-person-01,Former Principal & K12 Consultant,EdBridge Advisors,Delhi,Agree with reaching school trustees and principals early before academic planning.\n"
        "https://example.invalid/posts/p-1,Test Person 02,https://example.invalid/in/test-person-02,,,,Great post!\n"
    )
    src = CsvCommenterSource(
        csv_text=csv_text,
        confirmed_post_urls={p.url for p in posts},
        data_label=DataLabel.TEST,
        access_method=AccessMethod.TEST_DATA,
    )
    valid, rejected = src.load_rows()
    commenters, _ = deduplicate_commenters_and_build_coverage(
        run_id="run-p4", confirmed_posts=posts, valid_rows=valid, raw_rejected=rejected
    )
    repo.save_commenters("run-p4", commenters)

    llm_calls = 0

    def groq_handler(request: httpx.Request) -> httpx.Response:
        nonlocal llm_calls
        llm_calls += 1
        body = json.loads(request.read().decode("utf-8"))
        user_msg = body["messages"][1]["content"]
        if "Test Person 01" in user_msg:
            out = {
                "indicators": [
                    {"indicator": "former principal", "evidence_quote": "Former Principal & K12 Consultant"},
                    {"indicator": "works with multiple schools", "evidence_quote": "In our 14 partner CBSE schools"},
                ],
                "llm_relevance_score": 92.0,
                "comment_shows_school_expertise": True,
                "comment_is_substantive": True,
                "explanation": "Supplied headline identifies a former principal and K12 consultant. Comments reference 14 partner CBSE schools and trustee budget cycles.",
                "confidence": 0.91,
                "data_sufficiency": "sufficient",
            }
        else:
            out = {
                "indicators": [
                    {"indicator": "none", "evidence_quote": "No school-ecosystem signals in supplied text"}
                ],
                "llm_relevance_score": 10.0,
                "comment_shows_school_expertise": False,
                "comment_is_substantive": False,
                "explanation": "Supplied text is too thin to judge because role and organisation are absent and the comment is generic.",
                "confidence": 0.2,
                "data_sufficiency": "insufficient",
            }
        return httpx.Response(
            200,
            json={
                "model": "llama-3.3-70b-versatile",
                "choices": [{"message": {"content": json.dumps(out)}}],
            },
        )

    router = LLMRouter(
        providers=[
            GroqProvider(
                api_key="test-key",
                client=httpx.Client(transport=httpx.MockTransport(groq_handler)),
            )
        ],
        cache=cache,
    )
    emb = DeterministicFakeEmbeddings()

    ranked = analyze_run(run_id="run-p4", repo=repo, llm_router=router, embedding_provider=emb)
    assert len(ranked) == 2
    assert llm_calls == 2

    top, bottom = ranked[0], ranked[1]
    assert top.rank == 1
    assert top.name == "Test Person 01"
    assert top.relevance_score > 80.0
    assert top.score_breakdown.posts_commented_count == 2
    assert top.score_breakdown.shows_school_expertise is True
    assert top.score_breakdown.keyword_baseline_score >= 50.0
    assert top.provider_name == "groq"
    assert top.model_name == "llama-3.3-70b-versatile"

    assert bottom.rank == 2
    assert bottom.name == "Test Person 02"
    assert bottom.data_sufficiency == DataSufficiency.INSUFFICIENT
    assert bottom.confidence <= 0.35
    assert bottom.relevance_score < 30.0
    assert bottom.score_breakdown.keyword_baseline_score == 0.0

    # Verify profile text never fabricates missing fields
    assert "Role/Headline" not in build_profile_text(commenters[1])

    # Second run must hit prompt-hash cache -> llm_calls stays 2
    ranked_cached = analyze_run(run_id="run-p4", repo=repo, llm_router=router, embedding_provider=emb)
    assert llm_calls == 2
    assert [r.relevance_score for r in ranked_cached] == [r.relevance_score for r in ranked]


def test_api_analyze_endpoint_and_failure_status(tmp_path):
    app = create_app()
    engine = make_engine(f"sqlite:///{(tmp_path / 'api_p4.db').as_posix()}")
    run_migrations(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.embedding_provider_override = DeterministicFakeEmbeddings()

    # Configure failing router (no API keys)
    app.state.llm_router_override = LLMRouter(providers=[GroqProvider(api_key="")])

    with TestClient(app) as client:
        run_id = client.post(
            "/api/runs", json={"phrase": "K12 B2B Sales", "data_label": "TEST"}
        ).json()["id"]
        posts = [
            {"url": f"https://example.invalid/posts/p-{i}", "author": f"A{i}"}
            for i in range(1, 6)
        ]
        client.post(f"/api/runs/{run_id}/posts/confirm", json={"posts": posts})
        csv_payload = (
            "post_url,name,profile_url,headline,organisation,location,comment_text\n"
            "https://example.invalid/posts/p-1,Test Person 01,https://example.invalid/in/test-person-01,School Consultant,,,K12 B2B sales insight\n"
        )
        client.post(
            f"/api/runs/{run_id}/commenters/upload",
            files={"file": ("c.csv", csv_payload.encode("utf-8"), "text/csv")},
        )

        fail_resp = client.post(f"/api/runs/{run_id}/analyze")
        assert fail_resp.status_code == 503
        run_state = client.get(f"/api/runs/{run_id}").json()["run"]
        assert run_state["status"] == RunStatus.FAILED.value
        assert "All LLM providers failed" in run_state["error_message"]


def test_gemini_embedding_provider_batches_normalizes_and_handles_errors():
    batch_sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "gem-key"
        body = json.loads(request.read().decode("utf-8"))
        reqs = body["requests"]
        batch_sizes.append(len(reqs))
        assert reqs[0]["taskType"] == "SEMANTIC_SIMILARITY"
        assert reqs[0]["outputDimensionality"] == 768
        return httpx.Response(
            200,
            json={"embeddings": [{"values": [3.0, 4.0]} for _ in reqs]},
        )

    provider = GeminiEmbeddingProvider(
        api_key="gem-key",
        model_name="gemini-embedding-001",
        output_dimensionality=768,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    texts = [f"text {i}" for i in range(55)]
    vecs = provider.embed_texts(texts)
    assert batch_sizes == [50, 5]
    assert len(vecs) == 55
    assert round(vecs[0][0], 4) == 0.6
    assert round(vecs[0][1], 4) == 0.8

    missing_key = GeminiEmbeddingProvider(api_key="")
    with pytest.raises(ProviderConfigError, match="GEMINI_API_KEY"):
        missing_key.embed_texts(["hello"])

    rate_limited = GeminiEmbeddingProvider(
        api_key="k",
        client=httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(429, text="quota"))
        ),
    )
    with pytest.raises(ProviderRateLimitError):
        rate_limited.embed_texts(["hello"])


def test_build_embedding_provider_selection():
    gem = build_embedding_provider(
        Settings(
            _env_file=None,
            embedding_provider="gemini",
            gemini_api_key="k",
            gemini_embedding_model="gemini-embedding-001",
        )
    )
    assert isinstance(gem, GeminiEmbeddingProvider)
    assert gem.model_name == "gemini-embedding-001"

    st = build_embedding_provider(Settings(_env_file=None, embedding_provider="sentence_transformer"))
    assert isinstance(st, SentenceTransformerEmbeddingProvider)
