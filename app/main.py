"""FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.adapters.storage.db import make_engine, make_session_factory
from app.adapters.storage.migrations import run_migrations
from app.api.routes_analysis import router as analysis_router
from app.api.routes_commenters import router as commenters_router
from app.api.routes_export import router as export_router
from app.api.routes_posts import router as posts_router
from app.api.routes_runs import router as runs_router
from app.config import get_settings


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        run_migrations(engine)
        yield

    application = FastAPI(
        title="School Influencer Discovery Tool",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.engine = engine
    application.state.session_factory = session_factory

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_origin_regex=settings.cors_origin_regex or None,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/health")
    def health() -> dict[str, str | bool]:
        return {
            "status": "ok",
            "env": settings.app_env,
            "demo_test_only": settings.demo_test_only,
        }

    application.include_router(runs_router)
    application.include_router(posts_router)
    application.include_router(commenters_router)
    application.include_router(analysis_router)
    application.include_router(export_router)

    return application


app = create_app()
