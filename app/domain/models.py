"""Core domain models and enums for the School Influencer Discovery Tool."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class AccessMethod(StrEnum):
    SEARCH_API = "search_api"
    MANUAL_URL = "manual_url"
    MANUAL_CSV = "manual_csv"
    TEST_DATA = "test_data"


class DateSource(StrEnum):
    SEARCH_API = "search_api"
    MANUAL = "manual"
    UNKNOWN = "unknown"


class DataLabel(StrEnum):
    REAL = "REAL"
    TEST = "TEST"


class RunStatus(StrEnum):
    CREATED = "created"
    POSTS_CONFIRMED = "posts_confirmed"
    COMMENTERS_IMPORTED = "commenters_imported"
    ANALYZING = "analyzing"
    COMPLETED = "completed"
    FAILED = "failed"


class DataSufficiency(StrEnum):
    SUFFICIENT = "sufficient"
    THIN = "thin"
    INSUFFICIENT = "insufficient"


class SchoolIndicator(StrEnum):
    CONSULTANT = "consultant"
    ADVISOR = "advisor"
    FORMER_PRINCIPAL = "former principal"
    SCHOOL_DIRECTOR = "school director"
    SCHOOL_OWNER = "school owner"
    TRUSTEE = "trustee"
    EDU_ENTREPRENEUR = "edu-entrepreneur"
    SCHOOL_NETWORK_PROFESSIONAL = "school-network professional"
    WORKS_WITH_MULTIPLE_SCHOOLS = "works with multiple schools"
    RELATIONSHIP_WITH_DECISION_MAKERS = "relationship with school decision-makers"
    OTHER = "other"
    NONE = "none"


class PostCandidate(BaseModel):
    """A candidate LinkedIn post from search API or manual entry."""

    url: str
    author: str | None = None
    snippet: str | None = None
    post_date: str | None = None
    date_source: DateSource = DateSource.UNKNOWN
    access_method: AccessMethod
    retrieved_at: datetime = Field(default_factory=utc_now)
    expected_comment_count: int | None = Field(default=None, ge=0)
    confirmed: bool = False
    data_label: DataLabel = DataLabel.REAL


class PostRecord(PostCandidate):
    """Persisted post belonging to a discovery run."""

    id: int
    run_id: str


class CommenterImportRow(BaseModel):
    """Validated commenter row imported from CSV or test dataset."""

    post_url: str
    name: str
    profile_url: str
    canonical_profile_url: str
    headline: str | None = None
    organisation: str | None = None
    location: str | None = None
    comment_text: str = ""
    access_method: AccessMethod
    retrieved_at: datetime = Field(default_factory=utc_now)
    data_label: DataLabel = DataLabel.REAL

    @field_validator("comment_text")
    @classmethod
    def enforce_comment_max_len(cls, v: str) -> str:
        return v[:300]


class RejectedImportRow(BaseModel):
    """Row rejected during commenter import with explicit reason."""

    row_number: int
    reason: str
    raw_identifier: str | None = None


class PostCoverage(BaseModel):
    """Expected versus imported commenter count for a single post."""

    post_url: str
    post_author: str | None = None
    expected_comment_count: int | None = None
    imported_comment_count: int
    coverage_ratio: float | None = None
    has_gap: bool = False
    note: str = ""


class CoverageReport(BaseModel):
    """Import summary and per-post completeness metrics."""

    total_rows_read: int
    accepted_rows: int
    unique_commenters: int
    rejected_rows: list[RejectedImportRow] = Field(default_factory=list)
    per_post: list[PostCoverage] = Field(default_factory=list)


class PostCommentEvidence(BaseModel):
    """Traceability link between a commenter and one of the confirmed posts."""

    post_id: int | None = None
    post_url: str
    post_author: str | None = None
    post_date: str | None = None
    comment_snippet: str


class CommenterRecord(BaseModel):
    """Deduplicated person across all confirmed posts in a run."""

    id: int | None = None
    run_id: str
    name: str
    profile_url: str
    canonical_profile_url: str
    current_role: str | None = None
    organisation: str | None = None
    location: str | None = None
    access_method: AccessMethod
    retrieved_at: datetime = Field(default_factory=utc_now)
    data_label: DataLabel = DataLabel.REAL
    posts: list[PostCommentEvidence] = Field(default_factory=list)


class IndicatorEvidence(BaseModel):
    """A matched school-ecosystem indicator backed by a quote from supplied text."""

    indicator: SchoolIndicator
    evidence_quote: str


class LLMClassificationOutput(BaseModel):
    """Strict structured JSON schema expected from the LLM provider."""

    indicators: list[IndicatorEvidence] = Field(default_factory=list)
    llm_relevance_score: float = Field(ge=0.0, le=100.0)
    comment_shows_school_expertise: bool
    comment_is_substantive: bool
    explanation: str
    confidence: float = Field(ge=0.0, le=1.0)
    data_sufficiency: DataSufficiency


class ScoreBreakdown(BaseModel):
    """Transparent scoring components for a commenter."""

    embedding_similarity: float = Field(ge=0.0, le=100.0)
    llm_classification_score: float = Field(ge=0.0, le=100.0)
    engagement_context_score: float = Field(ge=0.0, le=100.0)
    weights: dict[str, float]
    posts_commented_count: int = Field(ge=0)
    substantive_comment_count: int = Field(ge=0)
    shows_school_expertise: bool
    final_score: float = Field(ge=0.0, le=100.0)
    keyword_baseline_score: float = Field(ge=0.0, le=100.0)


class AnalyzedCommenter(BaseModel):
    """Complete outreach-ready record for a ranked commenter."""

    rank: int = 0
    commenter_id: int
    run_id: str
    name: str
    profile_url: str
    current_role: str | None = None
    organisation: str | None = None
    location: str | None = None
    indicators: list[IndicatorEvidence] = Field(default_factory=list)
    relevance_score: float = Field(ge=0.0, le=100.0)
    score_breakdown: ScoreBreakdown
    explanation: str
    confidence: float = Field(ge=0.0, le=1.0)
    data_sufficiency: DataSufficiency
    posts: list[PostCommentEvidence] = Field(default_factory=list)
    access_method: AccessMethod
    retrieved_at: datetime
    data_label: DataLabel
    model_name: str
    provider_name: str
    model_version: str = ""


class LLMCallMetadata(BaseModel):
    """Operational telemetry for an LLM call (contains zero personal data)."""

    provider: str
    model: str
    model_version: str = ""
    cache_hit: bool = False
    attempts: int = 1
    latency_ms: float = 0.0
    fallback_reasons: list[str] = Field(default_factory=list)


class RunRecord(BaseModel):
    """Top-level discovery run state."""

    id: str
    phrase: str
    status: RunStatus = RunStatus.CREATED
    data_label: DataLabel = DataLabel.REAL
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    error_message: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
