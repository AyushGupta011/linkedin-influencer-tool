"""Domain validation, URL canonicalization, and data minimization helpers."""

from __future__ import annotations

import re
from urllib.parse import urlparse, urlunparse

from app.domain.models import DataLabel

_REAL_PROFILE_RE = re.compile(
    r"^https?://(?:[a-z0-9-]+\.)?linkedin\.com/in/([A-Za-z0-9\-_%]+)/?(?:\?.*)?$",
    re.IGNORECASE,
)
_TEST_PROFILE_RE = re.compile(
    r"^https?://example\.invalid/in/([A-Za-z0-9\-_%]+)/?(?:\?.*)?$",
    re.IGNORECASE,
)

_REAL_POST_RE = re.compile(
    r"^https?://(?:[a-z0-9-]+\.)?linkedin\.com/(?:posts|feed/update|pulse)/.+",
    re.IGNORECASE,
)
_TEST_POST_RE = re.compile(
    r"^https?://example\.invalid/posts/[A-Za-z0-9\-_%]+/?(?:\?.*)?$",
    re.IGNORECASE,
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_CANDIDATE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s\-().]{7,}\d)(?!\w)")
_ISO_DATE_RE = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}$")


def _redact_phone(match: re.Match[str]) -> str:
    token = match.group(0).strip()
    if _ISO_DATE_RE.match(token):
        return token
    digits = sum(ch.isdigit() for ch in token)
    if digits >= 10 or (token.startswith("+") and digits >= 8):
        return "[redacted-phone]"
    return token


def strip_query_and_fragment(url: str) -> str:
    """Return URL normalized without query string, fragment, or trailing slash."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    return urlunparse((scheme, netloc, path, "", "", ""))


def is_test_url(url: str) -> bool:
    """Return True if URL belongs to the reserved non-real example.invalid domain."""
    parsed = urlparse(url.strip())
    return parsed.netloc.lower() == "example.invalid"


def canonicalize_post_url(url: str, data_label: DataLabel) -> str:
    """Validate and canonicalize a post URL according to run data_label (REAL vs TEST)."""
    raw = url.strip()
    if not raw:
        raise ValueError("Post URL cannot be empty.")

    if data_label == DataLabel.TEST:
        if not _TEST_POST_RE.match(raw):
            raise ValueError(
                "TEST run post URL must use https://example.invalid/posts/<slug>."
            )
        return strip_query_and_fragment(raw)

    if is_test_url(raw):
        raise ValueError("REAL run cannot accept example.invalid test URLs.")
    if not _REAL_POST_RE.match(raw):
        raise ValueError(
            "Post URL must be a LinkedIn post URL (linkedin.com/posts/, /feed/update/, or /pulse/)."
        )
    normalized = strip_query_and_fragment(raw)
    parsed = urlparse(normalized)
    netloc = "www.linkedin.com" if parsed.netloc in {"linkedin.com", "www.linkedin.com"} else parsed.netloc
    return urlunparse(("https", netloc, parsed.path, "", "", ""))


def canonicalize_profile_url(url: str, data_label: DataLabel) -> str:
    """Validate and canonicalize a profile URL into canonical form for cross-post deduplication."""
    raw = url.strip()
    if not raw:
        raise ValueError("Profile URL cannot be empty.")

    if data_label == DataLabel.TEST:
        match = _TEST_PROFILE_RE.match(raw)
        if not match:
            raise ValueError(
                "TEST run profile URL must match https://example.invalid/in/<slug>."
            )
        slug = match.group(1).lower()
        return f"https://example.invalid/in/{slug}"

    if is_test_url(raw):
        raise ValueError("REAL run cannot accept example.invalid test profile URLs.")
    match = _REAL_PROFILE_RE.match(raw)
    if not match:
        raise ValueError("Profile URL must match linkedin.com/in/<slug>.")
    slug = match.group(1).lower()
    return f"https://www.linkedin.com/in/{slug}"


def sanitize_outreach_text(text: str | None, max_length: int | None = None) -> str | None:
    """Normalize whitespace, remove accidental email/phone strings, and optionally truncate."""
    if text is None:
        return None
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return None
    cleaned = _EMAIL_RE.sub("[redacted-email]", cleaned)
    cleaned = _PHONE_CANDIDATE_RE.sub(_redact_phone, cleaned)
    if max_length is not None:
        cleaned = cleaned[:max_length].rstrip()
    return cleaned or None
