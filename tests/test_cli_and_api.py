"""Phase 5 tests: CLI commands, export endpoints, and purge flows."""

from __future__ import annotations

import csv
import io
import json

import httpx
from fastapi.testclient import TestClient

from app import cli
from app.adapters.llm.groq_provider import GroqProvider
from app.adapters.llm.router import LLMRouter
from app.adapters.storage.db import make_engine, make_session_factory
from app.adapters.storage.migrations import run_migrations
from app.config import Settings
from app.main import create_app


class StubEmbeddings:
    model_name = "stub-emb"
    license_name = "Apache-2.0"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            low = t.lower()
            s = 1.0 if any(k in low for k in ("school", "principal", "consultant", "k12", "trustee")) else 0.1
            out.append([s, 1.0 - s * 0.5])
        return out


def _stub_llm_router() -> LLMRouter:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.read().decode("utf-8"))
        usr = body["messages"][1]["content"]
        if "Test Person 01" in usr:
            payload = {
                "indicators": [
                    {"indicator": "consultant", "evidence_quote": "K12 School Consultant"}
                ],
                "llm_relevance_score": 88.0,
                "comment_shows_school_expertise": True,
                "comment_is_substantive": True,
                "explanation": "Supplied headline states K12 School Consultant. Comment discusses school procurement.",
                "confidence": 0.9,
                "data_sufficiency": "sufficient",
            }
        else:
            payload = {
                "indicators": [
                    {"indicator": "none", "evidence_quote": "No school-ecosystem signals in supplied text"}
                ],
                "llm_relevance_score": 15.0,
                "comment_shows_school_expertise": False,
                "comment_is_substantive": False,
                "explanation": "Supplied text is too thin to judge.",
                "confidence": 0.25,
                "data_sufficiency": "insufficient",
            }
        return httpx.Response(
            200,
            json={
                "model": "llama-3.3-70b-versatile",
                "choices": [{"message": {"content": json.dumps(payload)}}],
            },
        )

    return LLMRouter(
        providers=[
            GroqProvider(
                api_key="mock-key",
                client=httpx.Client(transport=httpx.MockTransport(handler)),
            )
        ]
    )


def test_cli_run_export_and_purge(tmp_path, monkeypatch):
    posts_csv = tmp_path / "posts.csv"
    posts_csv.write_text(
        "url,author,post_date,snippet,expected_comment_count\n"
        + "\n".join(
            f"https://example.invalid/posts/p-{i},Test Author {i},2026-12-0{i},K12 post {i},2"
            for i in range(1, 6)
        ),
        encoding="utf-8",
    )
    comments_csv = tmp_path / "comments.csv"
    comments_csv.write_text(
        "post_url,name,profile_url,headline,organisation,location,comment_text\n"
        "https://example.invalid/posts/p-1,Test Person 01,https://example.invalid/in/test-person-01,K12 School Consultant,EduBridge,Delhi,We work with 12 CBSE schools on procurement and curriculum decisions.\n"
        "https://example.invalid/posts/p-2,Test Person 01,https://example.invalid/in/test-person-01,K12 School Consultant,EduBridge,Delhi,Trustees review new vendor proposals in January.\n"
        "https://example.invalid/posts/p-1,Test Person 02,https://example.invalid/in/test-person-02,,,,Great post!\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(cli, "build_llm_router", lambda _s, _c: _stub_llm_router())
    monkeypatch.setattr(cli, "build_embedding_provider", lambda _s: StubEmbeddings())

    db_url = f"sqlite:///{(tmp_path / 'cli.db').as_posix()}"
    out_dir = tmp_path / "exports"

    rc = cli.main(
        [
            "--db-url",
            db_url,
            "run",
            "--phrase",
            "K12 B2B Sales",
            "--posts",
            str(posts_csv),
            "--comments",
            str(comments_csv),
            "--run-id",
            "cli-test-1",
            "--test-data",
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc == 0

    data = json.loads((out_dir / "results.json").read_text(encoding="utf-8"))
    assert len(data["results"]) == 2
    assert data["results"][0]["data_label"] == "TEST"
    assert data["results"][0]["access_method"] == "test_data"
    assert len(data["results"][0]["posts"]) == 2

    people_rows = list(csv.DictReader(io.StringIO((out_dir / "people.csv").read_text(encoding="utf-8"))))
    pairs_rows = list(csv.DictReader(io.StringIO((out_dir / "pairs.csv").read_text(encoding="utf-8"))))
    assert len(people_rows) == 2
    assert len(pairs_rows) == 3  # Test Person 01 on 2 posts + Test Person 02 on 1 post
    assert people_rows[0]["data_label"] == "TEST"
    assert people_rows[1]["organisation"] == "not available"

    # Purge run via CLI
    rc_purge = cli.main(["--db-url", db_url, "purge", "--run-id", "cli-test-1"])
    assert rc_purge == 0


def test_api_export_endpoints_and_purge_all(tmp_path):
    app = create_app()
    engine = make_engine(f"sqlite:///{(tmp_path / 'api_p5.db').as_posix()}")
    run_migrations(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.llm_router_override = _stub_llm_router()
    app.state.embedding_provider_override = StubEmbeddings()

    with TestClient(app) as client:
        run_id = client.post(
            "/api/runs", json={"phrase": "K12 B2B Sales", "data_label": "TEST"}
        ).json()["id"]
        posts = [
            {
                "url": f"https://example.invalid/posts/p-{i}",
                "author": f"Test Author {i}",
                "post_date": "2026-12-01",
                "expected_comment_count": 2,
            }
            for i in range(1, 6)
        ]
        client.post(f"/api/runs/{run_id}/posts/confirm", json={"posts": posts})
        csv_payload = (
            "post_url,name,profile_url,headline,organisation,location,comment_text\n"
            "https://example.invalid/posts/p-1,Test Person 01,https://example.invalid/in/test-person-01,K12 School Consultant,EduBridge,Delhi,Working with multiple schools.\n"
        )
        client.post(
            f"/api/runs/{run_id}/commenters/upload",
            files={"file": ("c.csv", csv_payload.encode("utf-8"), "text/csv")},
        )
        assert client.post(f"/api/runs/{run_id}/analyze").status_code == 200

        j_resp = client.get(f"/api/runs/{run_id}/export/json")
        assert j_resp.status_code == 200
        assert j_resp.json()["results"][0]["name"] == "Test Person 01"

        p_resp = client.get(f"/api/runs/{run_id}/export/people.csv")
        assert p_resp.status_code == 200
        assert "Test Person 01" in p_resp.text

        pair_resp = client.get(f"/api/runs/{run_id}/export/pairs.csv")
        assert pair_resp.status_code == 200
        assert "https://example.invalid/posts/p-1" in pair_resp.text

        purge_resp = client.delete("/api/runs")
        assert purge_resp.status_code == 200
        assert purge_resp.json()["purged_runs"] == 1


def test_vercel_cors_and_demo_test_only_guard(tmp_path):
    app = create_app()
    engine = make_engine(f"sqlite:///{(tmp_path / 'api_cors.db').as_posix()}")
    run_migrations(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.settings = Settings(demo_test_only=True)

    with TestClient(app) as client:
        cors_resp = client.options(
            "/api/runs",
            headers={
                "Origin": "https://school-influencer-demo.vercel.app",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert cors_resp.status_code == 200
        assert (
            cors_resp.headers.get("access-control-allow-origin")
            == "https://school-influencer-demo.vercel.app"
        )

        blocked = client.post("/api/runs", json={"phrase": "K12 B2B Sales", "data_label": "REAL"})
        assert blocked.status_code == 403

        allowed = client.post("/api/runs", json={"phrase": "K12 B2B Sales", "data_label": "TEST"})
        assert allowed.status_code == 201
