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

    def build_comment_biased_query(self, phrase: str) -> str:
        clean_phrase = " ".join(phrase.strip().split())
        return f'site:linkedin.com/posts "{clean_phrase}" "comments"'

    def _extract_comment_count(self, *texts: str | None) -> int | None:
        """Extract visible comment count when SERP snippet/title includes e.g. '12 comments'."""
        for txt in texts:
            if not txt:
                continue
            match = re.search(r"\b(\d{1,5})\s+comments?\b", txt, re.IGNORECASE)
            if match:
                return int(match.group(1))
        return None

    def _has_comment_signal(self, title: str | None, snippet: str | None, count: int | None) -> bool:
        if count is not None and count > 0:
            return True
        combined = f"{title or ''} {snippet or ''}".lower()
        return "comments" in combined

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

    def _run_provider_query(self, query: str, limit: int) -> list[dict]:
        if self.provider == "serper":
            return self._search_serper(query, limit=limit)
        if self.provider == "tavily":
            return self._search_tavily(query, limit=limit)
        raise SearchApiError(f"Unsupported search provider: {self.provider}")

    def fetch_posts(
        self, phrase: str, limit: int = 20, prefer_commented: bool = True
    ) -> list[PostCandidate]:
        queries = (
            [self.build_comment_biased_query(phrase), self.build_query(phrase)]
            if prefer_commented
            else [self.build_query(phrase)]
        )

        ranked_items: list[tuple[int, int, PostCandidate]] = []
        seen_urls: set[str] = set()
        now = utc_now()
        order_idx = 0

        for q_idx, query in enumerate(queries):
            # Only run broad fallback query if comment-biased query returned fewer than 5 unique posts
            if q_idx > 0 and len(ranked_items) >= min(limit, 5):
                break
            raw_items = self._run_provider_query(query, limit=limit)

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

                raw_title = str(item.get("title") or "").strip() or None
                raw_date = sanitize_outreach_text(item.get("date"))
                date_source = DateSource.SEARCH_API if raw_date else DateSource.UNKNOWN
                snippet = sanitize_outreach_text(item.get("snippet"), max_length=400)
                author = self._extract_author_from_title(raw_title)
                comment_count = self._extract_comment_count(raw_title, snippet)
                has_signal = self._has_comment_signal(raw_title, snippet, comment_count)

                # Priority: explicit count > 0 first, then "comments" mention, then broad match
                priority = 2 if (comment_count or 0) > 0 else (1 if has_signal else 0)
                candidate = PostCandidate(
                    url=canonical_url,
                    author=author,
                    snippet=snippet,
                    post_date=raw_date,
                    date_source=date_source,
                    access_method=AccessMethod.SEARCH_API,
                    retrieved_at=now,
                    expected_comment_count=comment_count,
                    confirmed=False,
                    data_label=DataLabel.REAL,
                )
                ranked_items.append((priority, order_idx, candidate))
                order_idx += 1

        ranked_items.sort(key=lambda t: (-t[0], -(t[2].expected_comment_count or 0), t[1]))
        candidates = [t[2] for t in ranked_items[:limit]]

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
        # Tavily rejects raw Google 'site:' operators with HTTP 400; use include_domains instead.
        clean_query = re.sub(r"\bsite:\S+\s*", "", query, flags=re.IGNORECASE).strip()
        if not clean_query:
            clean_query = "linkedin posts"
        data = self._post_json(
            self.TAVILY_URL,
            headers={"Content-Type": "application/json"},
            payload={
                "api_key": self.tavily_api_key,
                "query": clean_query,
                "search_depth": "basic",
                "max_results": min(max(limit, 5), 20),
                "include_domains": ["linkedin.com"],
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
