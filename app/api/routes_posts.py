"""Post discovery, manual entry, and confirm-5 endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.adapters.sources.manual_posts import ManualPostInput, ManualUrlPostSource
from app.adapters.sources.search_api_posts import SearchApiError, SearchApiPostSource
from app.adapters.storage.repository import SqliteRunRepository
from app.api.schemas import AddManualPostsRequest, ConfirmPostsRequest, PostSearchRequest
from app.domain.models import (
    AccessMethod,
    DataLabel,
    DateSource,
    PostCandidate,
    PostRecord,
    utc_now,
)
from app.domain.validation import canonicalize_post_url, sanitize_outreach_text

router = APIRouter(prefix="/api/runs/{run_id}/posts", tags=["posts"])


def _get_repo(request: Request) -> SqliteRunRepository:
    return SqliteRunRepository(request.app.state.session_factory)


@router.get("", response_model=list[PostRecord])
def list_posts(run_id: str, request: Request, confirmed_only: bool = False) -> list[PostRecord]:
    repo = _get_repo(request)
    if repo.get_run(run_id) is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    return repo.get_posts(run_id, confirmed_only=confirmed_only)


@router.post("/search", response_model=list[PostRecord])
def search_posts(
    run_id: str,
    payload: PostSearchRequest,
    request: Request,
) -> list[PostRecord]:
    repo = _get_repo(request)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    if run.data_label == DataLabel.TEST:
        raise HTTPException(
            status_code=400,
            detail="Search API cannot run in TEST mode. Load the test dataset instead.",
        )

    settings = request.app.state.settings
    source: SearchApiPostSource = getattr(
        request.app.state,
        "search_source_override",
        None,
    ) or SearchApiPostSource(
        provider=settings.search_provider,
        serper_api_key=settings.serper_api_key,
        tavily_api_key=settings.tavily_api_key,
    )

    try:
        candidates = source.fetch_posts(run.phrase, limit=payload.limit)
    except SearchApiError as exc:
        status = exc.status_code if exc.status_code in {401, 403, 429} else 502
        raise HTTPException(status_code=status, detail=str(exc)) from exc

    existing = {p.url: p for p in repo.get_posts(run_id)}
    merged: list[PostCandidate] = []
    for p in existing.values():
        merged.append(PostCandidate(**p.model_dump(exclude={"id", "run_id"})))
    for c in candidates:
        if c.url not in existing:
            merged.append(c)

    return repo.save_candidate_posts(run_id, merged)


@router.post("/manual", response_model=list[PostRecord])
def add_manual_posts(
    run_id: str,
    payload: AddManualPostsRequest,
    request: Request,
) -> list[PostRecord]:
    repo = _get_repo(request)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    entries = [
        ManualPostInput(
            url=item.url,
            author=item.author,
            post_date=item.post_date,
            snippet=item.snippet,
            expected_comment_count=item.expected_comment_count,
        )
        for item in payload.posts
    ]
    access_method = (
        AccessMethod.TEST_DATA if run.data_label == DataLabel.TEST else AccessMethod.MANUAL_URL
    )
    source = ManualUrlPostSource(
        entries, data_label=run.data_label, access_method=access_method
    )
    try:
        new_candidates = source.fetch_posts(limit=len(entries))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    existing = {p.url: p for p in repo.get_posts(run_id)}
    for c in new_candidates:
        existing[c.url] = PostRecord(id=0, run_id=run_id, **c.model_dump())

    merged = [PostCandidate(**p.model_dump(exclude={"id", "run_id"})) for p in existing.values()]
    return repo.save_candidate_posts(run_id, merged)


@router.post("/confirm", response_model=list[PostRecord])
def confirm_posts(
    run_id: str,
    payload: ConfirmPostsRequest,
    request: Request,
) -> list[PostRecord]:
    repo = _get_repo(request)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    if len(payload.posts) != 5:
        raise HTTPException(
            status_code=400,
            detail=f"You must confirm exactly 5 posts (received {len(payload.posts)}).",
        )

    existing_by_url = {p.url: p for p in repo.get_posts(run_id)}
    confirmed_candidates: list[PostCandidate] = []
    seen: set[str] = set()

    for item in payload.posts:
        try:
            canonical_url = canonicalize_post_url(item.url, run.data_label)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if canonical_url in seen:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate post URL in confirm list: {canonical_url}",
            )
        seen.add(canonical_url)

        prev = existing_by_url.get(canonical_url)
        clean_date = sanitize_outreach_text(item.post_date)
        if clean_date is None:
            date_source = DateSource.UNKNOWN
        elif prev is not None and prev.post_date == clean_date and prev.date_source == DateSource.SEARCH_API:
            date_source = DateSource.SEARCH_API
        elif item.date_source == DateSource.SEARCH_API and prev is None:
            date_source = DateSource.SEARCH_API
        else:
            date_source = DateSource.MANUAL

        default_method = (
            AccessMethod.TEST_DATA if run.data_label == DataLabel.TEST else AccessMethod.MANUAL_URL
        )
        access_method = (
            prev.access_method
            if prev is not None
            else (item.access_method or default_method)
        )
        retrieved_at = (
            prev.retrieved_at
            if prev is not None
            else (item.retrieved_at or utc_now())
        )

        confirmed_candidates.append(
            PostCandidate(
                url=canonical_url,
                author=sanitize_outreach_text(item.author, max_length=255),
                snippet=sanitize_outreach_text(item.snippet, max_length=400),
                post_date=clean_date,
                date_source=date_source,
                access_method=access_method,
                retrieved_at=retrieved_at,
                expected_comment_count=item.expected_comment_count,
                confirmed=True,
                data_label=run.data_label,
            )
        )

    try:
        return repo.confirm_posts(run_id, confirmed_candidates)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
