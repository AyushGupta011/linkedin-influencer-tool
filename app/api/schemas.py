"""Pydantic API request and response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.domain.models import (
    AccessMethod,
    DataLabel,
    DateSource,
    PostCandidate,
    PostRecord,
    RunRecord,
)


class CreateRunRequest(BaseModel):
    phrase: str = Field(min_length=2, max_length=200)
    data_label: DataLabel = DataLabel.REAL


class PostSearchRequest(BaseModel):
    limit: int = Field(default=10, ge=1, le=20)


class ManualPostItem(BaseModel):
    url: str
    author: str | None = None
    post_date: str | None = None
    snippet: str | None = None
    expected_comment_count: int | None = Field(default=None, ge=0)


class AddManualPostsRequest(BaseModel):
    posts: list[ManualPostItem] = Field(min_length=1, max_length=20)


class ConfirmPostItem(BaseModel):
    url: str
    author: str | None = None
    post_date: str | None = None
    date_source: DateSource | None = None
    access_method: AccessMethod | None = None
    snippet: str | None = None
    expected_comment_count: int | None = Field(default=None, ge=0)
    retrieved_at: datetime | None = None


class ConfirmPostsRequest(BaseModel):
    posts: list[ConfirmPostItem]


class RunDetailResponse(BaseModel):
    run: RunRecord
    posts: list[PostRecord]
    commenter_count: int = 0
    analysis_count: int = 0
    meta: dict[str, Any] = Field(default_factory=dict)
