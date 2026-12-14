"""Phase 2 tests: SearchApiPostSource, ManualUrlPostSource, and confirm-5 API flow."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.sources.manual_posts import ManualPostInput, ManualUrlPostSource
from app.adapters.sources.search_api_posts import SearchApiError, SearchApiPostSource
from app.adapters.storage.db import make_engine, make_session_factory
from app.adapters.storage.migrations import run_migrations
from app.domain.models import AccessMethod, DataLabel, DateSource
from app.main import create_app


def test_serper_search_parses_posts_and_leaves_missing_fields_null():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-API-KEY"] == "serper-test-key"
        body = request.read().decode("utf-8")
        assert 'site:linkedin.com/posts \\"K12 B2B Sales\\"' in body
        return httpx.Response(
            200,
            json={
                "organic": [
                    {
                        "link": "https://www.linkedin.com/posts/asha-sharma_k12-b2b-sales-activity-123?utm_source=share",
                        "title": "Asha Sharma on LinkedIn: Selling into CBSE and ICSE schools",
                        "snippet": "What works in K12 B2B sales cycles across Indian school networks.",
                        "date": "2026-11-28",
                    },
                    {
                        "link": "https://linkedin.com/posts/other-post-456",
                        "title": "K12 B2B Sales discussion",
                        "snippet": "Insights from principals and trustees.",
                        # No date field -> must stay None with date_source=unknown
                    },
                    {
                        "link": "https://www.linkedin.com/company/edxso",  # not a post -> filtered
                        "title": "EDXSO",
                        "snippet": "Company page",
                    },
                ]
            },
        )

    source = SearchApiPostSource(
        provider="serper",
        serper_api_key="serper-test-key",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    results = source.fetch_posts("K12 B2B Sales", limit=10)
    assert len(results) == 2

    p1 = results[0]
    assert p1.url == "https://www.linkedin.com/posts/asha-sharma_k12-b2b-sales-activity-123"
    assert p1.author == "Asha Sharma"
    assert p1.post_date == "2026-11-28"
    assert p1.date_source == DateSource.SEARCH_API
    assert p1.access_method == AccessMethod.SEARCH_API

    p2 = results[1]
    assert p2.url == "https://www.linkedin.com/posts/other-post-456"
    assert p2.author is None
    assert p2.post_date is None
    assert p2.date_source == DateSource.UNKNOWN


def test_tavily_search_adapter():
    def handler(request: httpx.Request) -> httpx.Response:
        import json as _json

        payload = _json.loads(request.read().decode("utf-8"))
        assert "site:" not in payload["query"]
        assert payload["include_domains"] == ["linkedin.com"]
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://www.linkedin.com/posts/rohan-k12-sales-789",
                        "title": "Rohan Verma on LinkedIn: Multi-school partnerships",
                        "content": "How consultants work with school directors.",
                        "published_date": "2026-12-01",
                    }
                ]
            },
        )

    source = SearchApiPostSource(
        provider="tavily",
        tavily_api_key="tavily-test",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    results = source.fetch_posts("K12 B2B Sales")
    assert len(results) == 1
    assert results[0].author == "Rohan Verma"
    assert results[0].date_source == DateSource.SEARCH_API


def test_search_api_rate_limit_and_timeout_raise_typed_error():
    def handler_429(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"message": "quota exceeded"})

    source_429 = SearchApiPostSource(
        provider="serper",
        serper_api_key="k",
        client=httpx.Client(transport=httpx.MockTransport(handler_429)),
    )
    with pytest.raises(SearchApiError) as exc_info:
        source_429.fetch_posts("K12 B2B Sales")
    assert exc_info.value.status_code == 429

    def handler_timeout(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    source_to = SearchApiPostSource(
        provider="serper",
        serper_api_key="k",
        client=httpx.Client(transport=httpx.MockTransport(handler_timeout)),
    )
    with pytest.raises(SearchApiError, match="timed out"):
        source_to.fetch_posts("K12 B2B Sales")


def test_manual_post_source_validation_and_date_source():
    source = ManualUrlPostSource(
        [
            ManualPostInput(
                url="https://linkedin.com/posts/manual-1?trk=foo",
                author="Manual Author",
                post_date="2026-12-05",
                snippet="Post about K12 sales",
                expected_comment_count=12,
            ),
            ManualPostInput(
                url="https://www.linkedin.com/feed/update/urn:li:activity:999",
            ),
        ],
        data_label=DataLabel.REAL,
    )
    posts = source.fetch_posts()
    assert len(posts) == 2
    assert posts[0].date_source == DateSource.MANUAL
    assert posts[0].access_method == AccessMethod.MANUAL_URL
    assert posts[0].expected_comment_count == 12
    assert posts[1].post_date is None
    assert posts[1].date_source == DateSource.UNKNOWN

    bad = ManualUrlPostSource(
        [ManualPostInput(url="https://example.invalid/posts/test-1")],
        data_label=DataLabel.REAL,
    )
    with pytest.raises(ValueError, match="example.invalid"):
        bad.fetch_posts()


def test_api_search_manual_and_confirm_five_flow(tmp_path):
    app = create_app()
    engine = make_engine(f"sqlite:///{(tmp_path / 'api_p2.db').as_posix()}")
    run_migrations(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)

    def serper_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "organic": [
                    {
                        "link": f"https://www.linkedin.com/posts/k12-post-{i}",
                        "title": f"Author {i} on LinkedIn: K12 B2B Sales",
                        "snippet": f"Snippet {i}",
                        "date": "2026-12-01" if i == 1 else None,
                    }
                    for i in range(1, 5)
                ]
            },
        )

    app.state.search_source_override = SearchApiPostSource(
        provider="serper",
        serper_api_key="mock",
        client=httpx.Client(transport=httpx.MockTransport(serper_handler)),
    )

    with TestClient(app) as client:
        run_resp = client.post("/api/runs", json={"phrase": "K12 B2B Sales", "data_label": "REAL"})
        assert run_resp.status_code == 201
        run_id = run_resp.json()["id"]

        search_resp = client.post(f"/api/runs/{run_id}/posts/search", json={"limit": 10})
        assert search_resp.status_code == 200
        candidates = search_resp.json()
        assert len(candidates) == 4
        assert candidates[0]["date_source"] == "search_api"
        assert candidates[1]["date_source"] == "unknown"

        # Add 5th post manually
        manual_resp = client.post(
            f"/api/runs/{run_id}/posts/manual",
            json={
                "posts": [
                    {
                        "url": "https://www.linkedin.com/posts/k12-post-5",
                        "author": "Manual Author 5",
                        "post_date": "2026-12-03",
                        "expected_comment_count": 8,
                    }
                ]
            },
        )
        assert manual_resp.status_code == 200
        all_candidates = manual_resp.json()
        assert len(all_candidates) == 5

        # Confirming 4 posts must fail
        fail_confirm = client.post(
            f"/api/runs/{run_id}/posts/confirm",
            json={"posts": all_candidates[:4]},
        )
        assert fail_confirm.status_code == 400

        # Fill in date on candidate #2 manually and confirm all 5
        all_candidates[1]["post_date"] = "2026-12-02"
        all_candidates[1]["expected_comment_count"] = 10
        ok_confirm = client.post(
            f"/api/runs/{run_id}/posts/confirm",
            json={"posts": all_candidates},
        )
        assert ok_confirm.status_code == 200
        confirmed = ok_confirm.json()
        assert len(confirmed) == 5
        assert confirmed[0]["date_source"] == "search_api"
        assert confirmed[1]["date_source"] == "manual"
        assert confirmed[4]["access_method"] == "manual_url"


def test_two_pass_comment_biased_search_and_ranking():
    queries_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json as _json

        q = _json.loads(request.read().decode("utf-8"))["q"]
        queries_seen.append(q)
        if '"comments"' in q:
            return httpx.Response(
                200,
                json={
                    "organic": [
                        {
                            "link": "https://www.linkedin.com/posts/low-comments-1",
                            "title": "Alice on LinkedIn: K12 B2B Sales",
                            "snippet": "2 comments - K12 outreach thoughts",
                        },
                        {
                            "link": "https://www.linkedin.com/posts/high-comments-2",
                            "title": "Bob on LinkedIn: K12 B2B Sales",
                            "snippet": "18 comments from principals and trustees",
                        },
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "organic": [
                    {
                        "link": "https://www.linkedin.com/posts/no-comments-3",
                        "title": "Carol on LinkedIn: K12 B2B Sales",
                        "snippet": "General overview of school software",
                    }
                ]
            },
        )

    source = SearchApiPostSource(
        provider="serper",
        serper_api_key="k",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    results = source.fetch_posts("K12 B2B Sales", limit=20)
    assert len(queries_seen) == 2
    assert '"comments"' in queries_seen[0]
    assert '"comments"' not in queries_seen[1]
    assert [r.url for r in results] == [
        "https://www.linkedin.com/posts/high-comments-2",
        "https://www.linkedin.com/posts/low-comments-1",
        "https://www.linkedin.com/posts/no-comments-3",
    ]
    assert results[0].expected_comment_count == 18
    assert results[1].expected_comment_count == 2
    assert results[2].expected_comment_count is None
