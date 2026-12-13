"""Run management and purge endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request

from app.adapters.storage.repository import SqliteRunRepository
from app.api.schemas import CreateRunRequest, RunDetailResponse
from app.domain.models import DataLabel, RunRecord

router = APIRouter(prefix="/api/runs", tags=["runs"])


def get_repo(request: Request) -> SqliteRunRepository:
    return SqliteRunRepository(request.app.state.session_factory)


@router.post("", response_model=RunRecord, status_code=201)
def create_run(payload: CreateRunRequest, request: Request) -> RunRecord:
    settings = request.app.state.settings
    if getattr(settings, "demo_test_only", False) and payload.data_label == DataLabel.REAL:
        raise HTTPException(
            status_code=403,
            detail="Public demo mode is restricted to labelled TEST DATA runs.",
        )
    repo = get_repo(request)
    run_id = uuid.uuid4().hex[:12]
    return repo.create_run(run_id=run_id, phrase=payload.phrase.strip(), data_label=payload.data_label)


@router.get("", response_model=list[RunRecord])
def list_runs(request: Request) -> list[RunRecord]:
    return get_repo(request).list_runs()


@router.get("/{run_id}", response_model=RunDetailResponse)
def get_run_detail(run_id: str, request: Request) -> RunDetailResponse:
    repo = get_repo(request)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    posts = repo.get_posts(run_id)
    commenters = repo.get_commenters(run_id)
    analyses = repo.get_analyses(run_id)
    return RunDetailResponse(
        run=run,
        posts=posts,
        commenter_count=len(commenters),
        analysis_count=len(analyses),
        meta=run.meta,
    )


@router.delete("/{run_id}")
def purge_run(run_id: str, request: Request) -> dict[str, str | bool]:
    deleted = get_repo(request).purge_run(run_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    return {"deleted": True, "run_id": run_id}
