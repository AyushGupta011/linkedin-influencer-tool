"""Commenter CSV template, upload, validation, and coverage endpoints."""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.adapters.sources.csv_commenters import (
    CsvCommenterSource,
    deduplicate_commenters_and_build_coverage,
    generate_comments_csv_template,
)
from app.adapters.storage.repository import SqliteRunRepository
from app.domain.models import (
    AccessMethod,
    CommenterRecord,
    CoverageReport,
    DataLabel,
    RunStatus,
)

router = APIRouter(tags=["commenters"])


class CommenterImportResponse(BaseModel):
    commenters: list[CommenterRecord]
    coverage: CoverageReport


@router.get("/api/templates/comments.csv")
def download_comments_template() -> Response:
    csv_data = generate_comments_csv_template()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="comments_template.csv"'},
    )


@router.get("/api/runs/{run_id}/commenters", response_model=CommenterImportResponse)
def list_commenters(run_id: str, request: Request) -> CommenterImportResponse:
    repo = SqliteRunRepository(request.app.state.session_factory)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    commenters = repo.get_commenters(run_id)
    raw_cov = run.meta.get("coverage_report")
    if raw_cov:
        coverage = CoverageReport.model_validate(raw_cov)
    else:
        coverage = CoverageReport(
            total_rows_read=0,
            accepted_rows=0,
            unique_commenters=len(commenters),
            rejected_rows=[],
            per_post=[],
        )
    return CommenterImportResponse(commenters=commenters, coverage=coverage)


@router.post("/api/runs/{run_id}/commenters/upload", response_model=CommenterImportResponse)
async def upload_commenters_csv(
    run_id: str,
    request: Request,
    file: UploadFile = File(...),
) -> CommenterImportResponse:
    repo = SqliteRunRepository(request.app.state.session_factory)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    confirmed_posts = repo.get_posts(run_id, confirmed_only=True)
    if len(confirmed_posts) != 5:
        raise HTTPException(
            status_code=400,
            detail="You must confirm exactly 5 posts before importing commenters.",
        )

    raw_bytes = await file.read()
    try:
        csv_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV file must be UTF-8 encoded.") from exc

    access_method = (
        AccessMethod.TEST_DATA if run.data_label == DataLabel.TEST else AccessMethod.MANUAL_CSV
    )
    source = CsvCommenterSource(
        csv_text=csv_text,
        confirmed_post_urls={p.url for p in confirmed_posts},
        data_label=run.data_label,
        access_method=access_method,
    )
    try:
        valid_rows, raw_rejected = source.load_rows()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    commenters, coverage = deduplicate_commenters_and_build_coverage(
        run_id=run_id,
        confirmed_posts=confirmed_posts,
        valid_rows=valid_rows,
        raw_rejected=raw_rejected,
    )
    saved = repo.save_commenters(run_id, commenters)
    repo.update_run_status(
        run_id,
        RunStatus.COMMENTERS_IMPORTED,
        meta_update={"coverage_report": coverage.model_dump(mode="json")},
    )
    return CommenterImportResponse(commenters=saved, coverage=coverage)
