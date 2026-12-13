"""Manual URL and CSV post source adapters."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable

from pydantic import BaseModel, Field

from app.domain.models import AccessMethod, DataLabel, DateSource, PostCandidate, utc_now
from app.domain.validation import canonicalize_post_url, sanitize_outreach_text


class ManualPostInput(BaseModel):
    """User-supplied post entry."""

    url: str
    author: str | None = None
    post_date: str | None = None
    snippet: str | None = None
    expected_comment_count: int | None = Field(default=None, ge=0)


class ManualUrlPostSource:
    """Validates and normalizes manually pasted LinkedIn or test post entries."""

    def __init__(
        self,
        entries: Iterable[ManualPostInput],
        data_label: DataLabel = DataLabel.REAL,
        access_method: AccessMethod = AccessMethod.MANUAL_URL,
    ) -> None:
        self.entries = list(entries)
        self.data_label = data_label
        self.access_method = access_method

    def fetch_posts(self, phrase: str = "", limit: int = 20) -> list[PostCandidate]:
        del phrase
        now = utc_now()
        seen: set[str] = set()
        results: list[PostCandidate] = []

        for entry in self.entries:
            canonical_url = canonicalize_post_url(entry.url, self.data_label)
            if canonical_url in seen:
                raise ValueError(f"Duplicate post URL supplied: {canonical_url}")
            seen.add(canonical_url)

            clean_date = sanitize_outreach_text(entry.post_date)
            date_source = DateSource.MANUAL if clean_date else DateSource.UNKNOWN

            results.append(
                PostCandidate(
                    url=canonical_url,
                    author=sanitize_outreach_text(entry.author, max_length=255),
                    snippet=sanitize_outreach_text(entry.snippet, max_length=400),
                    post_date=clean_date,
                    date_source=date_source,
                    access_method=self.access_method,
                    retrieved_at=now,
                    expected_comment_count=entry.expected_comment_count,
                    confirmed=False,
                    data_label=self.data_label,
                )
            )
            if len(results) >= limit:
                break

        return results


def load_posts_from_csv(
    csv_path: Path,
    data_label: DataLabel = DataLabel.REAL,
    access_method: AccessMethod | None = None,
) -> list[PostCandidate]:
    """Load posts from a CSV file (columns: url, author, post_date, snippet, expected_comment_count)."""
    method = access_method or (
        AccessMethod.TEST_DATA if data_label == DataLabel.TEST else AccessMethod.MANUAL_URL
    )
    entries: list[ManualPostInput] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames or "url" not in {f.strip() for f in reader.fieldnames}:
            raise ValueError("Posts CSV must include a 'url' column.")
        for row in reader:
            norm = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
            raw_count = norm.get("expected_comment_count") or ""
            expected_count = int(raw_count) if raw_count else None
            entries.append(
                ManualPostInput(
                    url=norm.get("url") or "",
                    author=norm.get("author") or None,
                    post_date=norm.get("post_date") or None,
                    snippet=norm.get("snippet") or None,
                    expected_comment_count=expected_count,
                )
            )
    return ManualUrlPostSource(entries, data_label=data_label, access_method=method).fetch_posts(
        limit=max(len(entries), 1)
    )
