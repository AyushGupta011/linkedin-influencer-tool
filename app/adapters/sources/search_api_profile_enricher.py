"""Optional Search API profile snippet enricher (Serper / Tavily, never fetches linkedin.com)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import httpx

from app.adapters.llm.base import enforce_non_linkedin_endpoint
from app.adapters.sources.search_api_posts import SearchApiError
from app.domain.models import CommenterRecord, DataLabel
from app.domain.validation import canonicalize_profile_url, sanitize_outreach_text

logger = logging.getLogger("app.search")

_SLUG_RE = re.compile(r"/in/([A-Za-z0-9\-_%]+)", re.IGNORECASE)


@dataclass(frozen=True)
class EnrichedProfileFields:
    current_role: str | None = None
    organisation: str | None = None
    location: str | None = None


class SearchApiProfileEnricher:
    """Enriches missing role/organisation/location using public SERP snippets only."""

    SERPER_URL = "https://google.serper.dev/search"
    TAVILY_URL = "https://api.tavily.com/search"

    def __init__(
        self,
        *,
        provider: str = "serper",
        serper_api_key: str = "",
        tavily_api_key: str = "",
        timeout_seconds: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.provider = provider.strip().lower()
        self.serper_api_key = serper_api_key.strip()
        self.tavily_api_key = tavily_api_key.strip()
        self.timeout_seconds = timeout_seconds
        self._client = client

    def needs_enrichment(self, commenter: CommenterRecord) -> bool:
        return (
            commenter.current_role is None
            or commenter.organisation is None
            or commenter.location is None
        )

    def _extract_slug(self, profile_url: str) -> str:
        match = _SLUG_RE.search(profile_url)
        if not match:
            raise ValueError("Cannot extract LinkedIn profile slug.")
        return match.group(1).lower()

    def _parse_serp_fields(
        self, title: str | None, snippet: str | None
    ) -> EnrichedProfileFields:
        role: str | None = None
        org: str | None = None
        location: str | None = None

        if title:
            clean_title = re.sub(r"\s*[|\-–]\s*LinkedIn\s*$", "", title.strip(), flags=re.IGNORECASE)
            parts = [p.strip() for p in re.split(r"\s+[-–]\s+", clean_title) if p.strip()]
            if len(parts) >= 3:
                role = sanitize_outreach_text(parts[1], max_length=512)
                org = sanitize_outreach_text(parts[2], max_length=255)
            elif len(parts) == 2:
                candidate_role = sanitize_outreach_text(parts[1], max_length=512)
                role = candidate_role
                if candidate_role:
                    at_match = re.search(r"\bat\s+([^|·]{2,80})$", candidate_role, re.IGNORECASE)
                    if at_match:
                        org = sanitize_outreach_text(at_match.group(1), max_length=255)

        if snippet:
            segments = [s.strip() for s in snippet.split("·") if s.strip()]
            if segments:
                first = segments[0]
                if (
                    len(first) <= 80
                    and not re.match(
                        r"^(?:experience|education|connections|followers|\d+\s+)",
                        first,
                        re.IGNORECASE,
                    )
                    and ("," in first or len(first.split()) <= 4)
                ):
                    location = sanitize_outreach_text(first, max_length=255)

            for seg in segments:
                loc_m = re.match(r"^Location:\s*(.+)$", seg, re.IGNORECASE)
                if loc_m and location is None:
                    location = sanitize_outreach_text(loc_m.group(1), max_length=255)
                exp_m = re.match(r"^Experience:\s*(.+)$", seg, re.IGNORECASE)
                if exp_m and org is None:
                    org = sanitize_outreach_text(exp_m.group(1), max_length=255)

        return EnrichedProfileFields(current_role=role, organisation=org, location=location)

    def _post_json(self, url: str, headers: dict[str, str], payload: dict) -> dict:
        enforce_non_linkedin_endpoint(url)
        try:
            if self._client is not None:
                resp = self._client.post(
                    url, headers=headers, json=payload, timeout=self.timeout_seconds
                )
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise SearchApiError(f"{self.provider} search timed out") from exc
        except httpx.HTTPError as exc:
            raise SearchApiError(f"{self.provider} network error: {type(exc).__name__}") from exc

        if resp.status_code == 429:
            raise SearchApiError(f"{self.provider} rate limit exceeded (HTTP 429)", status_code=429)
        if resp.status_code in {401, 403}:
            raise SearchApiError(
                f"{self.provider} authentication failed (HTTP {resp.status_code}). Check API key.",
                status_code=resp.status_code,
            )
        if resp.status_code >= 400:
            detail = ""
            try:
                err_body = resp.json()
                detail = str(
                    err_body.get("detail", {}).get("error")
                    if isinstance(err_body.get("detail"), dict)
                    else err_body.get("detail") or err_body.get("message") or ""
                )
            except ValueError:
                pass
            suffix = f": {detail[:180]}" if detail else ""
            raise SearchApiError(
                f"{self.provider} returned HTTP {resp.status_code}{suffix}",
                status_code=resp.status_code,
            )
        try:
            return resp.json()
        except ValueError as exc:
            raise SearchApiError(f"{self.provider} returned invalid JSON") from exc

    def _query_serp(self, *, slug: str, name: str) -> list[dict]:
        if self.provider == "serper":
            if not self.serper_api_key:
                raise SearchApiError("SERPER_API_KEY is not configured.", status_code=401)
            data = self._post_json(
                self.SERPER_URL,
                headers={"X-API-KEY": self.serper_api_key, "Content-Type": "application/json"},
                payload={"q": f"site:linkedin.com/in/{slug}", "num": 5},
            )
            return [
                {
                    "url": r.get("link"),
                    "title": r.get("title"),
                    "snippet": r.get("snippet"),
                }
                for r in (data.get("organic") or [])
                if isinstance(r, dict)
            ]
        if self.provider == "tavily":
            if not self.tavily_api_key:
                raise SearchApiError("TAVILY_API_KEY is not configured.", status_code=401)
            clean_name = " ".join(name.strip().split())
            tavily_query = f"{clean_name} {slug} linkedin".strip()
            data = self._post_json(
                self.TAVILY_URL,
                headers={"Content-Type": "application/json"},
                payload={
                    "api_key": self.tavily_api_key,
                    "query": tavily_query,
                    "search_depth": "basic",
                    "max_results": 5,
                    "include_domains": ["linkedin.com"],
                },
            )
            return [
                {
                    "url": r.get("url"),
                    "title": r.get("title"),
                    "snippet": r.get("content"),
                }
                for r in (data.get("results") or [])
                if isinstance(r, dict)
            ]
        raise SearchApiError(f"Unsupported search provider: {self.provider}")

    def lookup_commenter(self, commenter: CommenterRecord) -> EnrichedProfileFields | None:
        if commenter.data_label == DataLabel.TEST:
            raise ValueError("Search API profile enrichment is forbidden for TEST data.")
        slug = self._extract_slug(commenter.canonical_profile_url)
        items = self._query_serp(slug=slug, name=commenter.name)

        for item in items:
            raw_url = str(item.get("url") or "").strip()
            if not raw_url:
                continue
            try:
                canon = canonicalize_profile_url(raw_url, DataLabel.REAL)
            except ValueError:
                continue
            if canon != commenter.canonical_profile_url:
                continue
            return self._parse_serp_fields(item.get("title"), item.get("snippet"))

        return None

    def enrich_commenters(
        self, commenters: list[CommenterRecord]
    ) -> tuple[list[tuple[int, str | None, str | None, str | None]], int, int, int]:
        """Return (updates[(commenter_id, role, org, loc)], queried_count, enriched_count, skipped_count)."""
        updates: list[tuple[int, str | None, str | None, str | None]] = []
        queried = 0
        enriched = 0
        skipped = 0

        for commenter in commenters:
            if commenter.id is None or not self.needs_enrichment(commenter):
                skipped += 1
                continue

            queried += 1
            found = self.lookup_commenter(commenter)
            if found is None:
                continue

            new_role = commenter.current_role if commenter.current_role is not None else found.current_role
            new_org = commenter.organisation if commenter.organisation is not None else found.organisation
            new_loc = commenter.location if commenter.location is not None else found.location

            if (
                new_role != commenter.current_role
                or new_org != commenter.organisation
                or new_loc != commenter.location
            ):
                updates.append((commenter.id, new_role, new_org, new_loc))
                enriched += 1

        logger.info(
            "profile_enrich provider=%s queried=%d enriched=%d skipped=%d",
            self.provider,
            queried,
            enriched,
            skipped,
        )
        return updates, queried, enriched, skipped
