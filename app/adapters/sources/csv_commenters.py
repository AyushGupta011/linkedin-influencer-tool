"""CSV commenter import adapter, deduplication, and coverage calculation."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import TextIO

from app.domain.models import (
    AccessMethod,
    CommenterImportRow,
    CommenterRecord,
    CoverageReport,
    DataLabel,
    PostCommentEvidence,
    PostCoverage,
    PostRecord,
    RejectedImportRow,
    utc_now,
)
from app.domain.validation import (
    canonicalize_post_url,
    canonicalize_profile_url,
    sanitize_outreach_text,
)

REQUIRED_COMMENT_COLUMNS = (
    "post_url",
    "name",
    "profile_url",
    "headline",
    "organisation",
    "location",
    "comment_text",
)


def generate_comments_csv_template() -> str:
    """Return downloadable CSV template string with required header and no fake rows."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(REQUIRED_COMMENT_COLUMNS)
    return buf.getvalue()


def generate_run_comments_csv_template(confirmed_posts: list[PostRecord]) -> str:
    """Return a CSV template pre-populated with one starter row per confirmed post URL."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(REQUIRED_COMMENT_COLUMNS)
    for post in confirmed_posts:
        writer.writerow([post.url, "", "", "", "", "", ""])
    return buf.getvalue()


def normalize_pasted_table_to_csv(raw_text: str) -> str:
    """Convert pasted Excel/Sheets TSV or CSV (with or without header) into canonical 7-column CSV."""
    lines = [line for line in raw_text.lstrip("\ufeff").splitlines() if line.strip()]
    if not lines:
        raise ValueError("Pasted text is empty.")

    delimiter = "\t" if "\t" in lines[0] else ","
    parsed_rows = list(csv.reader(lines, delimiter=delimiter))
    if not parsed_rows:
        raise ValueError("No rows found in pasted text.")

    first_col = parsed_rows[0][0].strip().lower() if parsed_rows[0] else ""
    has_header = first_col == "post_url"

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    if not has_header:
        writer.writerow(REQUIRED_COMMENT_COLUMNS)
    for row in parsed_rows:
        padded = list(row[:7]) + [""] * max(0, 7 - len(row))
        writer.writerow(padded)
    return buf.getvalue()


_LI_HEADER_LINK_RE = re.compile(
    r"^\[(?P<meta>.+?)\]\((?P<url>https?://(?:[a-z0-9-]+\.)?linkedin\.com/in/[^)\s]+)\)\s*$",
    re.IGNORECASE,
)
_LI_TIMESTAMP_RE = re.compile(
    r"^(?:\(edited\)\s*)?\d+\s*(?:s|m|h|d|w|mo|yr|y)\b",
    re.IGNORECASE,
)
_LI_STOP_LINE_RE = re.compile(
    r"^(?:like|reply(?:\d+\s+repl.*)?|see previous replies|see more|…more|\.\.\.more|\d+)$",
    re.IGNORECASE,
)
_LI_INLINE_MENTION_RE = re.compile(
    r"\[(?P<label>[^\]]+)\]\(https?://[^)]+\)"
)


def _split_linkedin_header_meta(meta: str) -> tuple[str, str | None]:
    """Split copied LinkedIn profile header text into (name, headline)."""
    text = " ".join(meta.strip().split())
    if "•" in text:
        parts = [p.strip() for p in text.split("•")]
        name = re.sub(r"\s+(?:Verified|Premium)\s*$", "", parts[0], flags=re.IGNORECASE).strip()
        tail = parts[-1]
        tail = re.sub(r"^(?:1st|2nd|3rd\+|3rd|Following)\s*", "", tail, flags=re.IGNORECASE).strip()
        tail = re.sub(r"^(?:Verified|Premium|Author)\s*", "", tail, flags=re.IGNORECASE).strip()
        return name, (tail or None)

    author_match = re.match(r"^(?P<name>.+?)\s*(?:Verified)?Author(?P<headline>.+)$", text)
    if author_match:
        return author_match.group("name").strip(), author_match.group("headline").strip() or None

    return text, None


def parse_copied_linkedin_comments(raw_text: str, post_url: str) -> str:
    """Parse copied LinkedIn comment blocks into canonical 7-column CSV text for one post_url."""
    lines = [ln.strip() for ln in raw_text.lstrip("\ufeff").splitlines()]
    entries: list[list[str]] = []

    i = 0
    while i < len(lines):
        line = lines[i]
        m = _LI_HEADER_LINK_RE.match(line)
        if not m:
            i += 1
            continue

        # Confirm next non-empty line is a LinkedIn relative timestamp (distinguishes headers from @mentions)
        j = i + 1
        while j < len(lines) and not lines[j]:
            j += 1
        if j >= len(lines) or not _LI_TIMESTAMP_RE.match(lines[j]):
            i += 1
            continue

        name, headline = _split_linkedin_header_meta(m.group("meta"))
        profile_url = m.group("url").rstrip("/")

        # Collect comment body lines after timestamp until next header or UI stop line
        body_parts: list[str] = []
        k = j + 1
        while k < len(lines):
            cur = lines[k]
            if not cur:
                k += 1
                continue
            if _LI_HEADER_LINK_RE.match(cur):
                # Peek ahead to see if it's a real next commenter header
                nxt = k + 1
                while nxt < len(lines) and not lines[nxt]:
                    nxt += 1
                if nxt < len(lines) and _LI_TIMESTAMP_RE.match(lines[nxt]):
                    break
            if _LI_STOP_LINE_RE.match(cur):
                break
            cleaned = _LI_INLINE_MENTION_RE.sub(lambda mm: mm.group("label"), cur)
            body_parts.append(cleaned)
            k += 1

        comment_text = " ".join(body_parts).strip()[:300]
        entries.append([post_url, name, profile_url, headline or "", "", "", comment_text])
        i = k

    if not entries:
        raise ValueError(
            "Could not detect copied LinkedIn comment headers. Expected lines like '[Name • 3rd+Headline](https://www.linkedin.com/in/...)' followed by a timestamp like '1y' or '11mo'."
        )

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(REQUIRED_COMMENT_COLUMNS)
    writer.writerows(entries)
    return buf.getvalue()


class CsvCommenterSource:
    """Reads and validates commenter rows from a CSV file or text stream."""

    def __init__(
        self,
        *,
        csv_path: Path | None = None,
        csv_text: str | None = None,
        confirmed_post_urls: set[str],
        data_label: DataLabel = DataLabel.REAL,
        access_method: AccessMethod = AccessMethod.MANUAL_CSV,
    ) -> None:
        if csv_path is None and csv_text is None:
            raise ValueError("Either csv_path or csv_text must be provided.")
        self.csv_path = csv_path
        self.csv_text = csv_text
        self.confirmed_post_urls = confirmed_post_urls
        self.data_label = data_label
        self.access_method = access_method

    def load_rows(self) -> tuple[list[CommenterImportRow], list[tuple[int, str, str | None]]]:
        if self.csv_path is not None:
            with self.csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
                return self._parse_stream(fh)
        assert self.csv_text is not None
        return self._parse_stream(io.StringIO(self.csv_text.lstrip("\ufeff")))

    def _parse_stream(
        self, stream: TextIO
    ) -> tuple[list[CommenterImportRow], list[tuple[int, str, str | None]]]:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise ValueError("CSV file is empty or missing header row.")

        normalized_fields = {f.strip(): f for f in reader.fieldnames if f is not None}
        missing = [c for c in ("post_url", "name", "profile_url", "comment_text") if c not in normalized_fields]
        if missing:
            raise ValueError(f"CSV missing required column(s): {', '.join(missing)}")

        valid_rows: list[CommenterImportRow] = []
        rejected: list[tuple[int, str, str | None]] = []
        now = utc_now()

        for row_num, raw_row in enumerate(reader, start=2):
            row = {
                k.strip(): (v.strip() if isinstance(v, str) else "")
                for k, v in raw_row.items()
                if k is not None
            }
            if not any(row.values()):
                continue

            raw_profile = row.get("profile_url", "")
            raw_post = row.get("post_url", "")
            raw_name = sanitize_outreach_text(row.get("name"), max_length=255)
            raw_id = raw_profile or raw_name or f"row-{row_num}"

            if not raw_name:
                rejected.append((row_num, "Missing commenter name", raw_id))
                continue

            try:
                canonical_post = canonicalize_post_url(raw_post, self.data_label)
            except ValueError as exc:
                rejected.append((row_num, f"Invalid post_url: {exc}", raw_id))
                continue

            if canonical_post not in self.confirmed_post_urls:
                rejected.append(
                    (row_num, "post_url does not match any of the 5 confirmed posts", raw_id)
                )
                continue

            try:
                canonical_profile = canonicalize_profile_url(raw_profile, self.data_label)
            except ValueError as exc:
                rejected.append((row_num, f"Invalid profile_url: {exc}", raw_id))
                continue

            headline = sanitize_outreach_text(row.get("headline"), max_length=512)
            organisation = sanitize_outreach_text(row.get("organisation"), max_length=255)
            location = sanitize_outreach_text(row.get("location"), max_length=255)
            comment_text = sanitize_outreach_text(row.get("comment_text"), max_length=300) or ""

            valid_rows.append(
                CommenterImportRow(
                    post_url=canonical_post,
                    name=raw_name,
                    profile_url=canonical_profile,
                    canonical_profile_url=canonical_profile,
                    headline=headline,
                    organisation=organisation,
                    location=location,
                    comment_text=comment_text,
                    access_method=self.access_method,
                    retrieved_at=now,
                    data_label=self.data_label,
                )
            )

        return valid_rows, rejected


def deduplicate_commenters_and_build_coverage(
    *,
    run_id: str,
    confirmed_posts: list[PostRecord],
    valid_rows: list[CommenterImportRow],
    raw_rejected: list[tuple[int, str, str | None]],
) -> tuple[list[CommenterRecord], CoverageReport]:
    """Deduplicate commenters across confirmed posts and compute per-post coverage."""
    post_by_url = {p.url: p for p in confirmed_posts}
    by_profile: dict[str, CommenterRecord] = {}
    post_seen_profiles: dict[str, set[str]] = {p.url: set() for p in confirmed_posts}

    for row in valid_rows:
        post_rec = post_by_url[row.post_url]
        key = row.canonical_profile_url

        if key not in by_profile:
            by_profile[key] = CommenterRecord(
                run_id=run_id,
                name=row.name,
                profile_url=row.profile_url,
                canonical_profile_url=key,
                current_role=row.headline,
                organisation=row.organisation,
                location=row.location,
                access_method=row.access_method,
                retrieved_at=row.retrieved_at,
                data_label=row.data_label,
                posts=[],
            )
        else:
            existing = by_profile[key]
            # Fill missing optional fields if another post row had them supplied
            if existing.current_role is None and row.headline is not None:
                existing.current_role = row.headline
            if existing.organisation is None and row.organisation is not None:
                existing.organisation = row.organisation
            if existing.location is None and row.location is not None:
                existing.location = row.location

        commenter = by_profile[key]
        existing_link = next((lnk for lnk in commenter.posts if lnk.post_url == row.post_url), None)
        if existing_link is None:
            commenter.posts.append(
                PostCommentEvidence(
                    post_id=post_rec.id,
                    post_url=post_rec.url,
                    post_author=post_rec.author,
                    post_date=post_rec.post_date,
                    comment_snippet=row.comment_text[:300],
                )
            )
            post_seen_profiles[row.post_url].add(key)
        else:
            # Same person commented multiple times on the same post: combine concisely within 300 chars
            if row.comment_text and row.comment_text not in existing_link.comment_snippet:
                combined = f"{existing_link.comment_snippet} | {row.comment_text}".strip(" |")
                existing_link.comment_snippet = combined[:300]

    per_post: list[PostCoverage] = []
    for post in confirmed_posts:
        imported_count = len(post_seen_profiles.get(post.url, set()))
        expected = post.expected_comment_count
        if expected is not None and expected > 0:
            ratio = round(imported_count / expected, 3)
            has_gap = imported_count < expected
            if has_gap:
                note = f"Imported {imported_count} of {expected} expected commenters (gap: {expected - imported_count})."
            else:
                note = f"Imported {imported_count} of {expected} expected commenters."
        elif expected == 0:
            ratio = 1.0 if imported_count == 0 else None
            has_gap = False
            note = f"Expected 0 comments; imported {imported_count}."
        else:
            ratio = None
            has_gap = imported_count == 0
            note = (
                "No commenters imported for this post."
                if imported_count == 0
                else f"Imported {imported_count} commenters (expected count not entered)."
            )

        per_post.append(
            PostCoverage(
                post_url=post.url,
                post_author=post.author,
                expected_comment_count=expected,
                imported_comment_count=imported_count,
                coverage_ratio=ratio,
                has_gap=has_gap,
                note=note,
            )
        )

    rejected_models = [
        RejectedImportRow(row_number=num, reason=reason, raw_identifier=raw_id)
        for num, reason, raw_id in raw_rejected
    ]

    commenters = list(by_profile.values())
    report = CoverageReport(
        total_rows_read=len(valid_rows) + len(rejected_models),
        accepted_rows=len(valid_rows),
        unique_commenters=len(commenters),
        rejected_rows=rejected_models,
        per_post=per_post,
    )
    return commenters, report
