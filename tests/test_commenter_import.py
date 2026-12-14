"""Phase 3 tests: commenter CSV template, messy CSV validation, cross-post dedupe, and coverage."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.sources.csv_commenters import (
    CsvCommenterSource,
    deduplicate_commenters_and_build_coverage,
    generate_comments_csv_template,
)
from app.adapters.sources.search_api_posts import SearchApiError
from app.adapters.sources.search_api_profile_enricher import SearchApiProfileEnricher
from app.adapters.storage.db import make_engine, make_session_factory
from app.adapters.storage.migrations import run_migrations
from app.config import Settings
from app.domain.models import AccessMethod, CommenterRecord, DataLabel, PostRecord
from app.main import create_app


def test_csv_template_has_expected_columns():
    tpl = generate_comments_csv_template()
    assert tpl.strip() == "post_url,name,profile_url,headline,organisation,location,comment_text"


def test_messy_csv_dedupe_truncation_redaction_and_rejections():
    confirmed_posts = [
        PostRecord(
            id=i,
            run_id="r1",
            url=f"https://www.linkedin.com/posts/k12-post-{i}",
            author=f"Author {i}",
            access_method=AccessMethod.MANUAL_URL,
            expected_comment_count=3 if i == 1 else 1,
            confirmed=True,
            data_label=DataLabel.REAL,
        )
        for i in range(1, 6)
    ]

    long_comment = "Great point on school partnerships! " + ("x" * 350)
    messy_csv = (
        "\ufeffpost_url,name,profile_url,headline,organisation,location,comment_text\n"
        # Row 2: valid, has email & phone to scrub, trailing slash + query params on URLs
        "https://linkedin.com/posts/k12-post-1/?utm=abc,  Asha   Mehta ,https://in.linkedin.com/in/Asha-Mehta/?trk=x,Education Consultant,,Bengaluru,Reach me at asha@example.com or +91 98765 43210 about K12\n"
        # Row 3: same person on post 2, missing headline on row 3 -> keeps headline from row 2, merges organisation!
        "https://www.linkedin.com/posts/k12-post-2,Asha Mehta,https://www.linkedin.com/in/asha-mehta,,EdBridge Advisory,,Agreeing with multi-school outreach challenges\n"
        # Row 4: valid person on post 1 with missing optional fields -> must stay None, comment >300 chars truncated
        f"https://www.linkedin.com/posts/k12-post-1,Vikram Rao,https://www.linkedin.com/in/vikram-rao,,,,{long_comment}\n"
        # Row 5: invalid profile URL (company page) -> rejected
        "https://www.linkedin.com/posts/k12-post-1,Bad Company,https://www.linkedin.com/company/some-school,,,,Hello\n"
        # Row 6: post URL not in confirmed 5 -> rejected
        "https://www.linkedin.com/posts/unconfirmed-99,Ghost User,https://www.linkedin.com/in/ghost-user,,,,Nice\n"
        # Row 7: missing name -> rejected
        "https://www.linkedin.com/posts/k12-post-1,,https://www.linkedin.com/in/no-name,,,,Hello\n"
        # Row 8: test domain mixed into REAL run -> rejected
        "https://www.linkedin.com/posts/k12-post-1,Test Person 01,https://example.invalid/in/test-person-01,,,,Test\n"
    )

    source = CsvCommenterSource(
        csv_text=messy_csv,
        confirmed_post_urls={p.url for p in confirmed_posts},
        data_label=DataLabel.REAL,
    )
    valid_rows, raw_rejected = source.load_rows()
    assert len(valid_rows) == 3
    assert len(raw_rejected) == 4

    commenters, coverage = deduplicate_commenters_and_build_coverage(
        run_id="r1",
        confirmed_posts=confirmed_posts,
        valid_rows=valid_rows,
        raw_rejected=raw_rejected,
    )

    assert len(commenters) == 2
    asha = next(c for c in commenters if c.name == "Asha Mehta")
    assert asha.canonical_profile_url == "https://www.linkedin.com/in/asha-mehta"
    assert asha.current_role == "Education Consultant"
    assert asha.organisation == "EdBridge Advisory"
    assert asha.location == "Bengaluru"
    assert len(asha.posts) == 2
    assert "[redacted-email]" in asha.posts[0].comment_snippet
    assert "[redacted-phone]" in asha.posts[0].comment_snippet

    vikram = next(c for c in commenters if c.name == "Vikram Rao")
    assert vikram.current_role is None
    assert vikram.organisation is None
    assert vikram.location is None
    assert len(vikram.posts[0].comment_snippet) == 300

    # Coverage report: post 1 expected 3, imported 2 -> has_gap True
    assert coverage.total_rows_read == 7
    assert coverage.accepted_rows == 3
    assert coverage.unique_commenters == 2
    assert len(coverage.rejected_rows) == 4
    post1_cov = coverage.per_post[0]
    assert post1_cov.expected_comment_count == 3
    assert post1_cov.imported_comment_count == 2
    assert post1_cov.has_gap is True
    assert "gap: 1" in post1_cov.note


def test_api_upload_comments_csv_and_template(tmp_path):
    app = create_app()
    engine = make_engine(f"sqlite:///{(tmp_path / 'api_p3.db').as_posix()}")
    run_migrations(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)

    with TestClient(app) as client:
        tpl_resp = client.get("/api/templates/comments.csv")
        assert tpl_resp.status_code == 200
        assert "post_url,name,profile_url" in tpl_resp.text

        run_id = client.post(
            "/api/runs", json={"phrase": "K12 B2B Sales", "data_label": "TEST"}
        ).json()["id"]

        posts = [
            {
                "url": f"https://example.invalid/posts/test-post-{i}",
                "author": f"Test Author {i}",
                "post_date": "2026-12-01",
                "expected_comment_count": 2,
            }
            for i in range(1, 6)
        ]
        confirm_resp = client.post(f"/api/runs/{run_id}/posts/confirm", json={"posts": posts})
        assert confirm_resp.status_code == 200

        csv_payload = (
            "post_url,name,profile_url,headline,organisation,location,comment_text\n"
            "https://example.invalid/posts/test-post-1,Test Person 01,https://example.invalid/in/test-person-01,School Advisor,,Delhi,Great post\n"
            "https://example.invalid/posts/test-post-2,Test Person 01,https://example.invalid/in/test-person-01,,,Delhi,Following up\n"
        )
        up_resp = client.post(
            f"/api/runs/{run_id}/commenters/upload",
            files={"file": ("comments.csv", csv_payload.encode("utf-8"), "text/csv")},
        )
        assert up_resp.status_code == 200
        body = up_resp.json()
        assert body["coverage"]["unique_commenters"] == 1
        assert body["commenters"][0]["posts"][0]["post_url"] == "https://example.invalid/posts/test-post-1"
        assert body["coverage"]["per_post"][0]["has_gap"] is True

        # Pre-filled template for this run has all 5 confirmed post URLs
        prefill_resp = client.get(f"/api/runs/{run_id}/commenters/template.csv")
        assert prefill_resp.status_code == 200
        prefill_lines = prefill_resp.text.strip().splitlines()
        assert len(prefill_lines) == 6
        assert "https://example.invalid/posts/test-post-5" in prefill_lines[5]

        # Paste TSV without header from Excel/Sheets
        tsv_text = (
            "https://example.invalid/posts/test-post-1\tTest Person 02\thttps://example.invalid/in/test-person-02\tPrincipal\tOak School\tPune\tGreat insights!\n"
            "https://example.invalid/posts/test-post-2\tTest Person 03\thttps://example.invalid/in/test-person-03\t\t\t\tNice!\n"
        )
        paste_resp = client.post(
            f"/api/runs/{run_id}/commenters/paste",
            json={"raw_text": tsv_text},
        )
        assert paste_resp.status_code == 200
        assert paste_resp.json()["coverage"]["unique_commenters"] == 2

        # Inline structured rows
        inline_resp = client.post(
            f"/api/runs/{run_id}/commenters/paste",
            json={
                "rows": [
                    {
                        "post_url": "https://example.invalid/posts/test-post-3",
                        "name": "Test Person 04",
                        "profile_url": "https://example.invalid/in/test-person-04",
                        "headline": "Trustee",
                        "comment_text": "Relevant comment",
                    }
                ]
            },
        )
        assert inline_resp.status_code == 200
        assert inline_resp.json()["coverage"]["unique_commenters"] == 1


def test_parse_copied_linkedin_comments_and_append_merge(tmp_path):
    app = create_app()
    engine = make_engine(f"sqlite:///{(tmp_path / 'api_li_copy.db').as_posix()}")
    run_migrations(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)

    copied_block_post_1 = (
        "[Synthetic User One • 3rd+Verified • 3rd+K-12 School Consultant | Curriculum Advisor](https://www.linkedin.com/in/synth-user-one)\n"
        "1y\n"
        "Principals focus on teacher onboarding and parent communication.\n"
        "…more\n"
        "Like\n"
        "3\n"
        "Reply\n"
        "[Synthetic User Two • 3rd+Premium • 3rd+EdTech GTM Advisor](https://www.linkedin.com/in/synth-user-two)\n"
        "(edited)11mo\n"
        "[Synthetic User One](https://www.linkedin.com/in/synth-user-one/) Agreed on school buying cycles.\n"
        "Like\n"
        "Reply\n"
    )
    copied_block_post_2 = (
        "[Synthetic User One • 3rd+Verified • 3rd+K-12 School Consultant | Curriculum Advisor](https://www.linkedin.com/in/synth-user-one)\n"
        "11mo\n"
        "Trustees review annual school budgets in Q4.\n"
        "Like\n"
    )

    with TestClient(app) as client:
        run_id = client.post(
            "/api/runs", json={"phrase": "K12 B2B Sales", "data_label": "REAL"}
        ).json()["id"]
        posts = [
            {"url": f"https://www.linkedin.com/posts/synth-post-{i}"}
            for i in range(1, 6)
        ]
        assert client.post(f"/api/runs/{run_id}/posts/confirm", json={"posts": posts}).status_code == 200

        r1 = client.post(
            f"/api/runs/{run_id}/commenters/paste",
            json={
                "post_url": "https://www.linkedin.com/posts/synth-post-1",
                "raw_text": copied_block_post_1,
                "append": True,
            },
        )
        assert r1.status_code == 200
        assert r1.json()["coverage"]["unique_commenters"] == 2

        # Paste post 2 with append=True -> Synthetic User One merges across posts 1 and 2
        r2 = client.post(
            f"/api/runs/{run_id}/commenters/paste",
            json={
                "post_url": "https://www.linkedin.com/posts/synth-post-2",
                "raw_text": copied_block_post_2,
                "append": True,
            },
        )
        assert r2.status_code == 200
        body = r2.json()
        assert body["coverage"]["unique_commenters"] == 2
        user_one = next(c for c in body["commenters"] if c["name"] == "Synthetic User One")
        assert user_one["current_role"] == "K-12 School Consultant | Curriculum Advisor"
        assert len(user_one["posts"]) == 2


def test_search_api_profile_enricher_and_endpoint(tmp_path):
    app = create_app()
    engine = make_engine(f"sqlite:///{(tmp_path / 'api_enrich.db').as_posix()}")
    run_migrations(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)

    def serper_handler(request: httpx.Request) -> httpx.Response:
        q = json.loads(request.read().decode("utf-8"))["q"]
        if "synth-one" in q:
            return httpx.Response(
                200,
                json={
                    "organic": [
                        {
                            "link": "https://www.linkedin.com/in/synth-one",
                            "title": "Synthetic One - K12 Principal Advisor - Vidya Trust | LinkedIn",
                            "snippet": "Bengaluru, Karnataka, India · Experience: Vidya Trust · Education: Delhi University",
                        }
                    ]
                },
            )
        if "synth-two" in q:
            return httpx.Response(
                200,
                json={
                    "organic": [
                        {
                            # Wrong profile slug should be ignored
                            "link": "https://www.linkedin.com/in/unrelated-person",
                            "title": "Unrelated - CEO - OtherOrg | LinkedIn",
                            "snippet": "Mumbai, India · Experience: OtherOrg",
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"organic": []})

    app.state.profile_enricher_override = SearchApiProfileEnricher(
        provider="serper",
        serper_api_key="test-key",
        client=httpx.Client(transport=httpx.MockTransport(serper_handler)),
    )

    with TestClient(app) as client:
        # TEST run must reject enrichment
        test_run_id = client.post(
            "/api/runs", json={"phrase": "K12 B2B Sales", "data_label": "TEST"}
        ).json()["id"]
        assert client.post(f"/api/runs/{test_run_id}/commenters/enrich").status_code == 400

        # REAL run enriches missing fields without overwriting supplied headline
        run_id = client.post(
            "/api/runs", json={"phrase": "K12 B2B Sales", "data_label": "REAL"}
        ).json()["id"]
        posts = [{"url": f"https://www.linkedin.com/posts/synth-post-{i}"} for i in range(1, 6)]
        client.post(f"/api/runs/{run_id}/posts/confirm", json={"posts": posts})

        csv_payload = (
            "post_url,name,profile_url,headline,organisation,location,comment_text\n"
            "https://www.linkedin.com/posts/synth-post-1,Synthetic One,https://www.linkedin.com/in/synth-one,Supplied Consultant Headline,,,Great post!\n"
            "https://www.linkedin.com/posts/synth-post-1,Synthetic Two,https://www.linkedin.com/in/synth-two,,,,Interesting!\n"
            "https://www.linkedin.com/posts/synth-post-1,Synthetic Complete,https://www.linkedin.com/in/synth-complete,Director,EdOrg,Pune,Agreed!\n"
        )
        client.post(
            f"/api/runs/{run_id}/commenters/upload",
            files={"file": ("c.csv", csv_payload.encode("utf-8"), "text/csv")},
        )

        resp = client.post(f"/api/runs/{run_id}/commenters/enrich")
        assert resp.status_code == 200
        body = resp.json()
        assert body["provider_used"] == "serper"
        assert body["queried_count"] == 2
        assert body["enriched_count"] == 1
        assert body["skipped_count"] == 1

        one = next(c for c in body["commenters"] if c["name"] == "Synthetic One")
        assert one["current_role"] == "Supplied Consultant Headline"  # preserved
        assert one["organisation"] == "Vidya Trust"
        assert one["location"] == "Bengaluru, Karnataka, India"

        two = next(c for c in body["commenters"] if c["name"] == "Synthetic Two")
        assert two["organisation"] is None
        assert two["location"] is None

    # Tavily enrichment must NOT send 'site:' in query; uses include_domains=['linkedin.com']
    def tavily_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.read().decode("utf-8"))
        assert "site:" not in body["query"]
        assert body["include_domains"] == ["linkedin.com"]
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://www.linkedin.com/in/synth-one",
                        "title": "Synthetic One - K12 Advisor - EduTrust | LinkedIn",
                        "content": "Delhi, India · Experience: EduTrust",
                    }
                ]
            },
        )

    tavily_enricher = SearchApiProfileEnricher(
        provider="tavily",
        tavily_api_key="tvly-test",
        client=httpx.Client(transport=httpx.MockTransport(tavily_handler)),
    )
    tav_found = tavily_enricher.lookup_commenter(
        CommenterRecord(
            id=1,
            run_id="r",
            name="Synthetic One",
            profile_url="https://www.linkedin.com/in/synth-one",
            canonical_profile_url="https://www.linkedin.com/in/synth-one",
            access_method=AccessMethod.MANUAL_CSV,
            data_label=DataLabel.REAL,
        )
    )
    assert tav_found is not None
    assert tav_found.organisation == "EduTrust"
    assert tav_found.location == "Delhi, India"

    # Dynamic provider resolution: Tavily for post search + Serper auto-selected for profile enrichment
    assert (
        Settings(
            _env_file=None,
            search_provider="tavily",
            tavily_api_key="tv",
            serper_api_key="sp",
        ).resolved_profile_enrich_provider
        == "serper"
    )
    assert (
        Settings(
            _env_file=None,
            search_provider="tavily",
            tavily_api_key="tv",
            serper_api_key="",
        ).resolved_profile_enrich_provider
        == "tavily"
    )

    # Rate-limit error test
    rl_enricher = SearchApiProfileEnricher(
        provider="serper",
        serper_api_key="k",
        client=httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(429, text="rate limit"))
        ),
    )
    with pytest.raises(SearchApiError) as exc:
        rl_enricher.lookup_commenter(
            CommenterRecord(
                id=1,
                run_id="r",
                name="S",
                profile_url="https://www.linkedin.com/in/synth-one",
                canonical_profile_url="https://www.linkedin.com/in/synth-one",
                access_method=AccessMethod.MANUAL_CSV,
                data_label=DataLabel.REAL,
            )
        )
    assert exc.value.status_code == 429
