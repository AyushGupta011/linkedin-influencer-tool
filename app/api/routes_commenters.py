"""Commenter CSV template, upload, inline paste/entry, validation, and coverage endpoints."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.adapters.sources.csv_commenters import (
    REQUIRED_COMMENT_COLUMNS,
    CsvCommenterSource,
    deduplicate_commenters_and_build_coverage,
    generate_comments_csv_template,
    generate_run_comments_csv_template,
    normalize_pasted_table_to_csv,
    parse_copied_linkedin_comments,
)
from app.adapters.sources.search_api_posts import SearchApiError
from app.adapters.sources.search_api_profile_enricher import SearchApiProfileEnricher
from app.adapters.storage.repository import SqliteRunRepository
from app.domain.models import (
    AccessMethod,
    CommenterImportRow,
    CommenterRecord,
    CoverageReport,
    DataLabel,
    PostRecord,
    RunRecord,
    RunStatus,
)

router = APIRouter(tags=["commenters"])


class CommenterImportResponse(BaseModel):
    commenters: list[CommenterRecord]
    coverage: CoverageReport


class InlineCommenterRow(BaseModel):
    post_url: str
    name: str
    profile_url: str
    headline: str | None = None
    organisation: str | None = None
    location: str | None = None
    comment_text: str = ""


class PasteOrInlineCommentersRequest(BaseModel):
    raw_text: str | None = None
    rows: list[InlineCommenterRow] | None = Field(default=None)
    post_url: str | None = None
    append: bool = False


class EnrichCommentersResponse(BaseModel):
    commenters: list[CommenterRecord]
    provider_used: str
    queried_count: int
    enriched_count: int
    skipped_count: int


def _import_csv_text_for_run(
    *,
    repo: SqliteRunRepository,
    run: RunRecord,
    confirmed_posts: list[PostRecord],
    csv_text: str,
    append: bool = False,
) -> CommenterImportResponse:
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

    combined_rows = list(valid_rows)
    if append:
        existing_commenters = repo.get_commenters(run.id)
        for existing in existing_commenters:
            for link in existing.posts:
                combined_rows.append(
                    CommenterImportRow(
                        post_url=link.post_url,
                        name=existing.name,
                        profile_url=existing.profile_url,
                        canonical_profile_url=existing.canonical_profile_url,
                        headline=existing.current_role,
                        organisation=existing.organisation,
                        location=existing.location,
                        comment_text=link.comment_snippet,
                        access_method=existing.access_method,
                        retrieved_at=existing.retrieved_at,
                        data_label=existing.data_label,
                    )
                )

    commenters, coverage = deduplicate_commenters_and_build_coverage(
        run_id=run.id,
        confirmed_posts=confirmed_posts,
        valid_rows=combined_rows,
        raw_rejected=raw_rejected,
    )
    saved = repo.save_commenters(run.id, commenters)
    repo.update_run_status(
        run.id,
        RunStatus.COMMENTERS_IMPORTED,
        meta_update={"coverage_report": coverage.model_dump(mode="json")},
    )
    return CommenterImportResponse(commenters=saved, coverage=coverage)


@router.get("/api/templates/comments.csv")
def download_comments_template() -> Response:
    csv_data = generate_comments_csv_template()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="comments_template.csv"'},
    )


@router.get("/api/runs/{run_id}/commenters/template.csv")
def download_run_comments_template(run_id: str, request: Request) -> Response:
    repo = SqliteRunRepository(request.app.state.session_factory)
    if repo.get_run(run_id) is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    confirmed_posts = repo.get_posts(run_id, confirmed_only=True)
    if len(confirmed_posts) != 5:
        raise HTTPException(
            status_code=400,
            detail="Confirm exactly 5 posts before downloading the pre-filled template.",
        )
    csv_data = generate_run_comments_csv_template(confirmed_posts)
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="run_{run_id}_comments_template.csv"'
        },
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

    return _import_csv_text_for_run(
        repo=repo, run=run, confirmed_posts=confirmed_posts, csv_text=csv_text
    )


@router.post("/api/runs/{run_id}/commenters/paste", response_model=CommenterImportResponse)
def paste_or_inline_commenters(
    run_id: str,
    payload: PasteOrInlineCommentersRequest,
    request: Request,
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

    if payload.rows:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(REQUIRED_COMMENT_COLUMNS)
        for r in payload.rows:
            writer.writerow(
                [
                    r.post_url,
                    r.name,
                    r.profile_url,
                    r.headline or "",
                    r.organisation or "",
                    r.location or "",
                    r.comment_text,
                ]
            )
        csv_text = buf.getvalue()
    elif payload.raw_text is not None:
        try:
            if payload.post_url:
                csv_text = parse_copied_linkedin_comments(payload.raw_text, payload.post_url)
            else:
                csv_text = normalize_pasted_table_to_csv(payload.raw_text)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        raise HTTPException(status_code=400, detail="Provide either raw_text or rows.")

    return _import_csv_text_for_run(
        repo=repo,
        run=run,
        confirmed_posts=confirmed_posts,
        csv_text=csv_text,
        append=payload.append,
    )


@router.post("/api/runs/{run_id}/commenters/enrich", response_model=EnrichCommentersResponse)
def enrich_commenters_via_search(run_id: str, request: Request) -> EnrichCommentersResponse:
    repo = SqliteRunRepository(request.app.state.session_factory)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    if run.data_label == DataLabel.TEST:
        raise HTTPException(
            status_code=400,
            detail="Search API profile enrichment is disabled for TEST runs.",
        )

    commenters = repo.get_commenters(run_id)
    if not commenters:
        raise HTTPException(
            status_code=400,
            detail="Import commenters before running profile enrichment.",
        )

    settings = request.app.state.settings
    enrich_provider = settings.resolved_profile_enrich_provider
    enricher: SearchApiProfileEnricher = getattr(
        request.app.state, "profile_enricher_override", None
    ) or SearchApiProfileEnricher(
        provider=enrich_provider,
        serper_api_key=settings.serper_api_key,
        tavily_api_key=settings.tavily_api_key,
    )

    try:
        updates, queried, enriched, skipped = enricher.enrich_commenters(commenters)
    except SearchApiError as exc:
        status = exc.status_code if exc.status_code in {401, 403, 429} else 502
        raise HTTPException(status_code=status, detail=str(exc)) from exc

    updated_commenters = repo.update_commenter_fields(run_id, updates)
    return EnrichCommentersResponse(
        commenters=updated_commenters,
        provider_used=enricher.provider,
        queried_count=queried,
        enriched_count=enriched,
        skipped_count=skipped,
    )
