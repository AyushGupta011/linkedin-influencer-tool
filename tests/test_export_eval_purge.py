"""Phase 6 tests: test dataset loading, precision@10/nDCG metrics, and evaluate CLI."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app import cli
from app.adapters.llm.groq_provider import GroqProvider
from app.adapters.llm.router import LLMRouter
from app.adapters.storage.db import make_engine, make_session_factory
from app.adapters.storage.migrations import run_migrations
from app.config import PROJECT_ROOT
from app.domain.evaluation import ndcg_at_k, precision_at_k
from app.main import create_app


class StubEmb:
    model_name = "stub-emb"
    license_name = "Apache-2.0"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vecs = []
        for t in texts:
            low = t.lower()
            s = 1.0 if any(k in low for k in ("school", "principal", "trustee", "consultant", "k-12")) else 0.1
            vecs.append([s, 1.0 - s * 0.4])
        return vecs


def test_precision_at_10_and_ndcg_math():
    rels = [1, 1, 0, 1, 0, 0, 0, 0, 0, 0]
    assert precision_at_k(rels, k=10) == 0.3
    ideal = [1, 1, 1, 0, 0, 0, 0, 0, 0, 0]
    assert ndcg_at_k(ideal, k=10) == 1.0
    assert 0.0 < ndcg_at_k(rels, k=10) < 1.0
    assert ndcg_at_k([0, 0, 0], k=10) == 0.0


def test_load_test_dataset_and_evaluate_cli(tmp_path):
    app = create_app()
    db_url = f"sqlite:///{(tmp_path / 'p6.db').as_posix()}"
    engine = make_engine(db_url)
    run_migrations(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.embedding_provider_override = StubEmb()

    def groq_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.read().decode("utf-8"))
        usr = body["messages"][1]["content"]
        has_school = any(
            kw in usr.lower()
            for kw in ("principal", "trustee", "school", "advisor", "consultant")
        )
        payload = {
            "indicators": [
                {
                    "indicator": "consultant" if has_school else "none",
                    "evidence_quote": "supplied text" if has_school else "No school-ecosystem signals",
                }
            ],
            "llm_relevance_score": 85.0 if has_school else 12.0,
            "comment_shows_school_expertise": has_school,
            "comment_is_substantive": len(usr) > 250,
            "explanation": "Evaluated from supplied text.",
            "confidence": 0.88 if has_school else 0.25,
            "data_sufficiency": "sufficient" if has_school else "insufficient",
        }
        return httpx.Response(
            200,
            json={
                "model": "llama-3.3-70b-versatile",
                "choices": [{"message": {"content": json.dumps(payload)}}],
            },
        )

    app.state.llm_router_override = LLMRouter(
        providers=[
            GroqProvider(
                api_key="test",
                client=httpx.Client(transport=httpx.MockTransport(groq_handler)),
            )
        ]
    )

    with TestClient(app) as client:
        run_id = client.post(
            "/api/runs", json={"phrase": "K12 B2B Sales", "data_label": "TEST"}
        ).json()["id"]
        load_resp = client.post(f"/api/runs/{run_id}/load-test-dataset")
        assert load_resp.status_code == 200
        loaded = load_resp.json()
        assert loaded["posts_confirmed"] == 5
        assert loaded["unique_commenters"] == 30
        assert any(p["has_gap"] for p in loaded["coverage"]["per_post"])

        analyze_resp = client.post(f"/api/runs/{run_id}/analyze")
        assert analyze_resp.status_code == 200
        results = analyze_resp.json()
        assert len(results) == 30
        assert all(r["data_label"] == "TEST" for r in results)

    # 1) Unlabelled gold_template.csv must NOT invent numbers
    eval_out_unlabelled = tmp_path / "EVAL_UNLABELLED.md"
    rc_un = cli.main(
        [
            "--db-url",
            db_url,
            "evaluate",
            "--gold",
            str(PROJECT_ROOT / "data" / "eval" / "gold_template.csv"),
            "--run-id",
            run_id,
            "--out",
            str(eval_out_unlabelled),
        ]
    )
    assert rc_un == 0
    assert "Evaluation has not been run yet" in eval_out_unlabelled.read_text(encoding="utf-8")

    # 2) Labelled gold CSV computes Precision@10 and nDCG
    gold_labelled = tmp_path / "gold_labelled.csv"
    lines = ["profile_url,name,relevant,notes"]
    for i in range(1, 31):
        rel = "1" if i <= 15 else "0"
        lines.append(f"https://example.invalid/in/test-person-{i:02d},Test Person {i:02d},{rel},")
    gold_labelled.write_text("\n".join(lines), encoding="utf-8")

    eval_out_labelled = tmp_path / "EVAL_LABELLED.md"
    rc_lab = cli.main(
        [
            "--db-url",
            db_url,
            "evaluate",
            "--gold",
            str(gold_labelled),
            "--run-id",
            run_id,
            "--out",
            str(eval_out_labelled),
        ]
    )
    assert rc_lab == 0
    text = eval_out_labelled.read_text(encoding="utf-8")
    assert "Precision@10" in text
    assert "nDCG@10" in text
    assert "Keyword baseline" in text
