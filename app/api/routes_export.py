"""Export endpoints (JSON, per-person CSV, per-pair CSV) and test-dataset loader."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from app.adapters.sources.csv_commenters import deduplicate_commenters_and_build_coverage
from app.adapters.sources.manual_posts import load_posts_from_csv
from app.adapters.sources.test_commenters import TestDatasetCommenterSource
from app.adapters.storage.repository import SqliteRunRepository
from app.config import PROJECT_ROOT
from app.domain.models import CoverageReport, DataLabel, RunRecord, RunStatus
from app.services.export import (
    build_json_export,
    build_pairs_csv_export,
    build_people_csv_export,
)

router = APIRouter(tags=["export"])


def _load_coverage(run: RunRecord) -> CoverageReport | None:
    raw = run.meta.get("coverage_report")
    return CoverageReport.model_validate(raw) if raw else None


@router.get("/api/runs/{run_id}/export/json")
def export_run_json(run_id: str, request: Request) -> Response:
    repo = SqliteRunRepository(request.app.state.session_factory)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    results = repo.get_analyses(run_id)
    content = build_json_export(run=run, results=results, coverage=_load_coverage(run))
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="run_{run_id}_results.json"'},
    )


@router.get("/api/runs/{run_id}/export/people.csv")
def export_run_people_csv(run_id: str, request: Request) -> Response:
    repo = SqliteRunRepository(request.app.state.session_factory)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    results = repo.get_analyses(run_id)
    content = build_people_csv_export(results=results, coverage=_load_coverage(run))
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="run_{run_id}_people.csv"'},
    )


@router.get("/api/runs/{run_id}/export/pairs.csv")
def export_run_pairs_csv(run_id: str, request: Request) -> Response:
    repo = SqliteRunRepository(request.app.state.session_factory)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    results = repo.get_analyses(run_id)
    content = build_pairs_csv_export(results=results, coverage=_load_coverage(run))
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="run_{run_id}_pairs.csv"'},
    )


@router.post("/api/runs/{run_id}/load-test-dataset")
def load_test_dataset_into_run(run_id: str, request: Request) -> dict[str, object]:
    """Load labelled synthetic posts and commenters from data/test/ into a TEST run."""
    repo = SqliteRunRepository(request.app.state.session_factory)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    if run.data_label != DataLabel.TEST:
        raise HTTPException(
            status_code=400,
            detail="Test dataset can only be loaded into a run created with data_label=TEST.",
        )

    test_dir: Path = getattr(request.app.state, "test_data_dir", None) or (
        PROJECT_ROOT / "data" / "test"
    )
    posts_csv = test_dir / "posts.csv"
    comments_csv = test_dir / "comments.csv"
    if not posts_csv.exists() or not comments_csv.exists():
        raise HTTPException(
            status_code=404,
            detail="Test dataset files (data/test/posts.csv and comments.csv) not found.",
        )

    posts = load_posts_from_csv(posts_csv, data_label=DataLabel.TEST)
    confirmed_posts = repo.confirm_posts(run_id, posts)

    src = TestDatasetCommenterSource(
        csv_path=comments_csv,
        confirmed_post_urls={p.url for p in confirmed_posts},
    )
    valid_rows, raw_rejected = src.load_rows()
    commenters, coverage = deduplicate_commenters_and_build_coverage(
        run_id=run_id,
        confirmed_posts=confirmed_posts,
        valid_rows=valid_rows,
        raw_rejected=raw_rejected,
    )
    repo.save_commenters(run_id, commenters)
    repo.update_run_status(
        run_id,
        RunStatus.COMMENTERS_IMPORTED,
        meta_update={"coverage_report": coverage.model_dump(mode="json")},
    )
    return {
        "run_id": run_id,
        "posts_confirmed": len(confirmed_posts),
        "unique_commenters": len(commenters),
        "coverage": coverage.model_dump(mode="json"),
    }


@router.delete("/api/runs")
def purge_all_runs(request: Request) -> dict[str, int]:
    """Delete all stored runs, posts, commenters, and analyses."""
    repo = SqliteRunRepository(request.app.state.session_factory)
    count = repo.purge_all()
    return {"purged_runs": count}
