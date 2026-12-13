"""CSV (per-person and per-pair) and JSON export builders with full traceability."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from app.domain.models import AnalyzedCommenter, CoverageReport, RunRecord


def _format_indicators_text(item: AnalyzedCommenter) -> str:
    return "; ".join(
        f"{ind.indicator.value}: \"{ind.evidence_quote}\"" for ind in item.indicators
    )


def _format_posts_joined(item: AnalyzedCommenter) -> str:
    parts = []
    for p in item.posts:
        author = p.post_author or "not available"
        pdate = p.post_date or "not available"
        parts.append(f"{p.post_url} | {author} | {pdate} | {p.comment_snippet}")
    return " || ".join(parts)


def build_json_export(
    *,
    run: RunRecord,
    results: list[AnalyzedCommenter],
    coverage: CoverageReport | None = None,
) -> str:
    """Build JSON export string with run metadata, coverage report, and ranked results."""
    payload: dict[str, Any] = {
        "run": run.model_dump(mode="json"),
        "coverage": coverage.model_dump(mode="json") if coverage is not None else None,
        "results": [r.model_dump(mode="json") for r in results],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def build_people_csv_export(
    *,
    results: list[AnalyzedCommenter],
    coverage: CoverageReport | None = None,
) -> str:
    """Build CSV with one row per person and joined post traceability."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")

    gap_summary = ""
    if coverage is not None and coverage.per_post:
        gap_summary = "; ".join(
            f"{p.post_url}: {p.imported_comment_count}/{p.expected_comment_count if p.expected_comment_count is not None else '?'}"
            + (" [GAP]" if p.has_gap else "")
            for p in coverage.per_post
        )

    writer.writerow(
        [
            "rank",
            "name",
            "profile_url",
            "current_role",
            "organisation",
            "location",
            "indicators",
            "relevance_score",
            "embedding_similarity",
            "llm_classification_score",
            "engagement_context_score",
            "keyword_baseline_score",
            "posts_commented_count",
            "substantive_comment_count",
            "shows_school_expertise",
            "explanation",
            "confidence",
            "data_sufficiency",
            "posts_traceability",
            "access_method",
            "retrieved_at",
            "data_label",
            "provider_name",
            "model_name",
            "model_version",
            "coverage_summary",
        ]
    )

    for item in results:
        b = item.score_breakdown
        writer.writerow(
            [
                item.rank,
                item.name,
                item.profile_url,
                item.current_role or "not available",
                item.organisation or "not available",
                item.location or "not available",
                _format_indicators_text(item),
                item.relevance_score,
                b.embedding_similarity,
                b.llm_classification_score,
                b.engagement_context_score,
                b.keyword_baseline_score,
                b.posts_commented_count,
                b.substantive_comment_count,
                b.shows_school_expertise,
                item.explanation,
                item.confidence,
                item.data_sufficiency.value,
                _format_posts_joined(item),
                item.access_method.value,
                item.retrieved_at.isoformat(),
                item.data_label.value,
                item.provider_name,
                item.model_name,
                item.model_version,
                gap_summary,
            ]
        )

    return buf.getvalue()


def build_pairs_csv_export(
    *,
    results: list[AnalyzedCommenter],
    coverage: CoverageReport | None = None,
) -> str:
    """Build CSV with one row per (person, post) pair for granular traceability."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")

    cov_by_url = (
        {p.post_url: p for p in coverage.per_post} if coverage is not None else {}
    )

    writer.writerow(
        [
            "rank",
            "name",
            "profile_url",
            "current_role",
            "organisation",
            "location",
            "post_url",
            "post_author",
            "post_date",
            "comment_snippet",
            "post_expected_comment_count",
            "post_imported_comment_count",
            "post_has_gap",
            "indicators",
            "relevance_score",
            "embedding_similarity",
            "llm_classification_score",
            "engagement_context_score",
            "keyword_baseline_score",
            "explanation",
            "confidence",
            "data_sufficiency",
            "access_method",
            "retrieved_at",
            "data_label",
            "provider_name",
            "model_name",
            "model_version",
        ]
    )

    for item in results:
        b = item.score_breakdown
        ind_text = _format_indicators_text(item)
        for post in item.posts:
            pcov = cov_by_url.get(post.post_url)
            writer.writerow(
                [
                    item.rank,
                    item.name,
                    item.profile_url,
                    item.current_role or "not available",
                    item.organisation or "not available",
                    item.location or "not available",
                    post.post_url,
                    post.post_author or "not available",
                    post.post_date or "not available",
                    post.comment_snippet,
                    pcov.expected_comment_count if pcov is not None else "",
                    pcov.imported_comment_count if pcov is not None else "",
                    pcov.has_gap if pcov is not None else "",
                    ind_text,
                    item.relevance_score,
                    b.embedding_similarity,
                    b.llm_classification_score,
                    b.engagement_context_score,
                    b.keyword_baseline_score,
                    item.explanation,
                    item.confidence,
                    item.data_sufficiency.value,
                    item.access_method.value,
                    item.retrieved_at.isoformat(),
                    item.data_label.value,
                    item.provider_name,
                    item.model_name,
                    item.model_version,
                ]
            )

    return buf.getvalue()
