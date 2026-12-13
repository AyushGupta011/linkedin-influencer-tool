"""Analysis execution and ranked results endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.adapters.llm.base import AllProvidersFailedError, LLMError
from app.adapters.storage.repository import SqliteLLMCache, SqliteRunRepository
from app.domain.models import AnalyzedCommenter
from app.services.pipeline import analyze_run, build_embedding_provider, build_llm_router

router = APIRouter(prefix="/api/runs/{run_id}", tags=["analysis"])


@router.post("/analyze", response_model=list[AnalyzedCommenter])
def trigger_analysis(run_id: str, request: Request) -> list[AnalyzedCommenter]:
    repo = SqliteRunRepository(request.app.state.session_factory)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    settings = request.app.state.settings
    cache = SqliteLLMCache(request.app.state.session_factory)
    llm_router = getattr(request.app.state, "llm_router_override", None) or build_llm_router(
        settings, cache
    )
    embedding_provider = getattr(
        request.app.state, "embedding_provider_override", None
    ) or build_embedding_provider(settings)

    try:
        return analyze_run(
            run_id=run_id,
            repo=repo,
            llm_router=llm_router,
            embedding_provider=embedding_provider,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AllProvidersFailedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/results", response_model=list[AnalyzedCommenter])
def get_results(run_id: str, request: Request) -> list[AnalyzedCommenter]:
    repo = SqliteRunRepository(request.app.state.session_factory)
    if repo.get_run(run_id) is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    return repo.get_analyses(run_id)
