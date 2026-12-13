"""Domain scoring, prompt construction, engagement signals, and keyword baseline."""

from __future__ import annotations

import math
import re
from typing import Any

from app.domain.models import (
    CommenterRecord,
    LLMClassificationOutput,
    SchoolIndicator,
    ScoreBreakdown,
)

CLASSIFICATION_SYSTEM_PROMPT = """You are an analyst for EDXSO, a B2B K-12 education company building outreach relationships with school-ecosystem influencers.

Target people include:
- school and education consultants or advisors
- former principals, school directors, school owners, and trustees
- education entrepreneurs and school-network professionals
- professionals who work with multiple schools
- people with relationships with school decision-makers

STRICT RULES:
1. Use ONLY the supplied text (headline, organisation, location, and comment snippets).
2. NEVER guess or infer role, organisation, or location from the person's name.
3. For each matched indicator, choose from the allowed enum values and provide a short verbatim evidence_quote from the supplied text.
4. Allowed indicators: consultant, advisor, former principal, school director, school owner, trustee, edu-entrepreneur, school-network professional, works with multiple schools, relationship with school decision-makers, other, none.
5. If no relevant indicator is supported, return [{"indicator": "none", "evidence_quote": "No school-ecosystem signals in supplied text"}].
6. If the supplied text is too thin or generic to judge (e.g., missing role/organisation and a short generic comment like "CFBR" or "Great post"), set data_sufficiency to "insufficient" or "thin", keep llm_relevance_score low (<= 25), keep confidence low (<= 0.35), and explicitly state in the explanation that the supplied text is too thin to judge.
7. Write a concise 2-3 sentence explanation citing the supplied evidence."""


_GENERIC_COMMENT_RE = re.compile(
    r"^(?:cfbr|interested|nice post|great post|good post|thanks|thank you|agree|well said|congrats|awesome|amazing|following|\+1|👍+|👏+)[.!?\s]*$",
    re.IGNORECASE,
)


def build_profile_text(commenter: CommenterRecord) -> str:
    """Build non-invented text representation from supplied profile and comment fields."""
    parts: list[str] = []
    if commenter.current_role:
        parts.append(f"Role/Headline: {commenter.current_role}")
    if commenter.organisation:
        parts.append(f"Organisation: {commenter.organisation}")
    if commenter.location:
        parts.append(f"Location: {commenter.location}")
    for idx, link in enumerate(commenter.posts, start=1):
        if link.comment_snippet:
            parts.append(f"Comment {idx}: {link.comment_snippet}")
    return "\n".join(parts) if parts else "No role, organisation, or comment text supplied."


def build_classification_user_prompt(phrase: str, commenter: CommenterRecord) -> str:
    """Construct user prompt for LLM structured classification."""
    role_str = commenter.current_role or "not supplied"
    org_str = commenter.organisation or "not supplied"
    loc_str = commenter.location or "not supplied"
    comments_block = "\n".join(
        f"- On post ({link.post_url}): \"{link.comment_snippet}\""
        for link in commenter.posts
    ) or "- (no comments)"

    return (
        f"Search phrase: {phrase}\n"
        f"Name (identifier only, do not infer attributes from name): {commenter.name}\n"
        f"Supplied headline/role: {role_str}\n"
        f"Supplied organisation: {org_str}\n"
        f"Supplied location: {loc_str}\n"
        f"Posts commented on ({len(commenter.posts)}):\n{comments_block}\n\n"
        "Return JSON matching the required schema."
    )


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def compute_embedding_similarity_score(
    profile_vector: list[float],
    persona_vectors: list[tuple[float, list[float]]],
) -> float:
    """Map weighted max cosine similarity across target personas to a 0-100 scale."""
    if not profile_vector or not persona_vectors:
        return 0.0
    sims = [
        max(0.0, cosine_similarity(profile_vector, p_vec)) * weight
        for weight, p_vec in persona_vectors
    ]
    best = max(sims) if sims else 0.0
    # Short profile/comment embeddings typically peak around 0.65-0.75 cosine similarity.
    scaled = min(100.0, max(0.0, (best / 0.70) * 100.0))
    return round(scaled, 2)


def is_substantive_comment(comment_text: str) -> bool:
    """Heuristic check for substantive vs trivial comments."""
    cleaned = " ".join(comment_text.strip().split())
    if len(cleaned) < 35:
        return False
    if _GENERIC_COMMENT_RE.match(cleaned):
        return False
    word_count = len(cleaned.split())
    return word_count >= 6


def compute_engagement_context_score(
    commenter: CommenterRecord,
    llm_output: LLMClassificationOutput,
) -> tuple[float, int]:
    """Compute 0-100 engagement context score and substantive comment count."""
    posts_count = len(commenter.posts)
    post_breadth_pts = min(posts_count, 5) * 8.0  # up to 40 points

    substantive_count = sum(
        1 for link in commenter.posts if is_substantive_comment(link.comment_snippet)
    )
    substantive_pts = (min(substantive_count, 3) / 3.0) * 25.0
    if llm_output.comment_is_substantive:
        substantive_pts += 10.0  # up to 35 points

    expertise_pts = 25.0 if llm_output.comment_shows_school_expertise else 0.0
    total = min(100.0, round(post_breadth_pts + substantive_pts + expertise_pts, 2))
    return total, substantive_count


def compute_keyword_baseline_score(
    commenter: CommenterRecord,
    keywords: list[str],
) -> float:
    """Plain keyword baseline: counts distinct target terms in supplied profile + comment text."""
    haystack = build_profile_text(commenter).lower()
    if not keywords:
        return 0.0
    hits = 0
    for term in keywords:
        t = term.strip().lower()
        if not t:
            continue
        if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", haystack):
            hits += 1
    # 4 or more distinct keyword hits reaches 100.0
    return min(100.0, round(hits * 25.0, 2))


def compute_score_breakdown(
    *,
    commenter: CommenterRecord,
    llm_output: LLMClassificationOutput,
    embedding_score: float,
    personas_config: dict[str, Any],
) -> ScoreBreakdown:
    """Combine embedding similarity, LLM classification, and engagement signals."""
    weights_cfg = personas_config.get("scoring", {}).get("weights", {})
    w_emb = float(weights_cfg.get("embedding_similarity", 0.35))
    w_llm = float(weights_cfg.get("llm_classification", 0.45))
    w_eng = float(weights_cfg.get("engagement_context", 0.20))

    weight_sum = w_emb + w_llm + w_eng
    if weight_sum <= 0:
        w_emb, w_llm, w_eng = 0.35, 0.45, 0.20
    else:
        w_emb, w_llm, w_eng = w_emb / weight_sum, w_llm / weight_sum, w_eng / weight_sum

    eng_score, substantive_count = compute_engagement_context_score(commenter, llm_output)
    llm_score = round(float(llm_output.llm_relevance_score), 2)

    final_score = round(
        min(100.0, max(0.0, w_emb * embedding_score + w_llm * llm_score + w_eng * eng_score)),
        2,
    )

    keywords = list(personas_config.get("keyword_baseline", {}).get("terms", []))
    baseline_score = compute_keyword_baseline_score(commenter, keywords)

    return ScoreBreakdown(
        embedding_similarity=round(embedding_score, 2),
        llm_classification_score=llm_score,
        engagement_context_score=eng_score,
        weights={
            "embedding_similarity": round(w_emb, 4),
            "llm_classification": round(w_llm, 4),
            "engagement_context": round(w_eng, 4),
        },
        posts_commented_count=len(commenter.posts),
        substantive_comment_count=substantive_count,
        shows_school_expertise=llm_output.comment_shows_school_expertise,
        final_score=final_score,
        keyword_baseline_score=baseline_score,
    )


def has_relevant_indicator(llm_output: LLMClassificationOutput) -> bool:
    return any(
        ind.indicator not in {SchoolIndicator.NONE, SchoolIndicator.OTHER}
        for ind in llm_output.indicators
    )
