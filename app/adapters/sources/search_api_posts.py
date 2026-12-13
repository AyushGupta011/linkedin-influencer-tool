"""Search API post discovery adapter (Serper.dev primary, Tavily optional)."""

from __future__ import annotations

import logging
import re

import httpx

from app.adapters.llm.base import enforce_non_linkedin_endpoint
from app.domain.models import AccessMethod, DataLabel, DateSource, PostCandidate, utc_now
from app.domain.validation import canonicalize_post_url, sanitize_outreach_text

logger = logging.getLogger("app.search")


class SearchApiError(Exception):
    """Raised when the configured search API fails or returns an error status."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        self.status_code = status_code
        super().__init__(message)


class SearchApiPostSource:
    """Finds candidate LinkedIn posts via a search API without touching linkedin.com."""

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

    def build_query(self, phrase: str) -> str:
        clean_phrase = " ".join(phrase.strip().split())
        return f'site:linkedin.com/posts "{clean_phrase}"'

    def _extract_author_from_title(self, title: str | None) -> str | None:
        """Conservatively extract author only when title follows '<Name> on LinkedIn: ...'."""
        if not title:
            return None
        match = re.match(r"^([^|\-:]{2,80}?)\s+on LinkedIn\s*[:|\-]", title.strip(), re.IGNORECASE)
        if match:
            candidate = match.group(1).strip()
            if candidate and "linkedin" not in candidate.lower():
                return candidate
        return None

    def fetch_posts(self, phrase: str, limit: int = 10) -> list[PostCandidate]:
        query = self.build_query(phrase)
        if self.provider == "serper":
            raw_items = self._search_serper(query, limit=limit)
        elif self.provider == "tavily":
            raw_items = self._search_tavily(query, limit=limit)
        else:
            raise SearchApiError(f"Unsupported search provider: {self.provider}")

        candidates: list[PostCandidate] = []
        seen_urls: set[str] = set()
        now = utc_now()

        for item in raw_items:
            raw_url = str(item.get("url") or "").strip()
            if not raw_url:
                continue
            try:
                canonical_url = canonicalize_post_url(raw_url, DataLabel.REAL)
            except ValueError:
                continue
            if canonical_url in seen_urls:
                continue
            seen_urls.add(canonical_url)

            raw_date = sanitize_outreach_text(item.get("date"))
            date_source = DateSource.SEARCH_API if raw_date else DateSource.UNKNOWN
            snippet = sanitize_outreach_text(item.get("snippet"), max_length=400)
            author = self._extract_author_from_title(item.get("title"))

            candidates.append(
                PostCandidate(
                    url=canonical_url,
                    author=author,
                    snippet=snippet,
                    post_date=raw_date,
                    date_source=date_source,
                    access_method=AccessMethod.SEARCH_API,
                    retrieved_at=now,
                    confirmed=False,
                    data_label=DataLabel.REAL,
                )
            )
            if len(candidates) >= limit:
                break

        logger.info(
            "post_search provider=%s candidates_returned=%d",
            self.provider,
            len(candidates),
        )
        return candidates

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
            raise SearchApiError(
                f"{self.provider} returned HTTP {resp.status_code}",
                status_code=resp.status_code,
            )

        try:
            return resp.json()
        except ValueError as exc:
            raise SearchApiError(f"{self.provider} returned invalid JSON") from exc

    def _search_serper(self, query: str, limit: int) -> list[dict]:
        if not self.serper_api_key:
            raise SearchApiError("SERPER_API_KEY is not configured.", status_code=401)
        data = self._post_json(
            self.SERPER_URL,
            headers={"X-API-KEY": self.serper_api_key, "Content-Type": "application/json"},
            payload={"q": query, "num": min(max(limit, 5), 20)},
        )
        organic = data.get("organic") or []
        return [
            {
                "url": r.get("link"),
                "title": r.get("title"),
                "snippet": r.get("snippet"),
                "date": r.get("date"),
            }
            for r in organic
            if isinstance(r, dict)
        ]

    def _search_tavily(self, query: str, limit: int) -> list[dict]:
        if not self.tavily_api_key:
            raise SearchApiError("TAVILY_API_KEY is not configured.", status_code=401)
        data = self._post_json(
            self.TAVILY_URL,
            headers={"Content-Type": "application/json"},
            payload={
                "api_key": self.tavily_api_key,
                "query": query,
                "search_depth": "basic",
                "max_results": min(max(limit, 5), 20),
            },
        )
        results = data.get("results") or []
        return [
            {
                "url": r.get("url"),
                "title": r.get("title"),
                "snippet": r.get("content"),
                "date": r.get("published_date"),
            }
            for r in results
            if isinstance(r, dict)
        ]
