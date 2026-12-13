# Progress Log

## Phase 1: Foundation

I set up the repository layout, Pydantic settings, domain models and adapter protocols, versioned SQLite migrations, the SQLAlchemy repository, the multi-provider LLM router (`groq -> gemini -> ollama`), and a minimal FastAPI `/health` endpoint.

What works:
- Versioned SQLite migrations (`schema_migrations`, version 1) apply idempotently on startup and in tests.
- The storage repository enforces that a run confirms exactly 5 posts, blocks mixing `REAL` and `TEST` rows in the same run, and deletes all run data on purge.
- The LLM router retries once per provider and falls back across the chain on HTTP 429, HTTP 5xx, timeouts, and malformed JSON or Pydantic schema failures. Responses are cached in SQLite by SHA-256 prompt hash, and logs emit only prompt hash prefix, provider, model, attempt count, latency, and error class without personal data.
- `enforce_non_linkedin_endpoint` blocks any outbound HTTP URL containing `linkedin.com`.
- Verification: `.venv\Scripts\python.exe -m pytest -v` passed 10/10 tests in 3.82s, and probing `uvicorn app.main:app` at `http://127.0.0.1:8000/health` returned `{"status":"ok","env":"development"}`.

What does not work / is not built yet:
- Live calls to Groq, Gemini, and Ollama are unverified because no API keys are configured in `.env` and the local Ollama daemon failed to start inside the sandbox (`AppData\Local\Ollama\app.log: Access is denied`).
- Post discovery, CSV commenter import, local embeddings, scoring, CLI commands, export, and the Next.js UI are not implemented yet.

## Phase 2: Post Discovery

I implemented domain URL validation (`canonicalize_post_url`, `canonicalize_profile_url`), PII scrubbing (`sanitize_outreach_text`), `SearchApiPostSource` (supporting Serper.dev and Tavily via `site:linkedin.com/posts "<phrase>"`), `ManualUrlPostSource`, `load_posts_from_csv`, and the FastAPI run and post endpoints (`/api/runs`, `/posts/search`, `/posts/manual`, `/posts/confirm`).

What works:
- Serper and Tavily search adapters parse candidate post URLs, snippets, and SERP dates (`date_source=search_api` when present, `unknown` when absent), leave missing authors as `null`, and surface HTTP 429, 401/403, and timeout errors as typed `SearchApiError` responses.
- `ManualUrlPostSource` validates pasted URLs and records `access_method=manual_url` and `date_source=manual` when a date is supplied.
- The `/api/runs/{run_id}/posts/confirm` endpoint rejects counts other than 5, rejects mixing `REAL` and `TEST` URLs, and updates `date_source` to `manual` if a user fills in or edits a missing date.
- Fixed an initial bug where the phone-number redaction regex accidentally matched `YYYY-MM-DD` ISO dates; dates are now preserved while 10+ digit phone numbers and emails are redacted.
- Verification: `.venv\Scripts\python.exe -m pytest -v` passed 15/15 tests in 2.48s, and probing `GET http://127.0.0.1:8000/api/runs` against `uvicorn app.main:app` returned HTTP 200 (`[]`).

What does not work / is not built yet:
- Live Serper/Tavily searches are unverified until an API key is supplied in `.env`.
- Commenter CSV import, AI scoring, CLI, export, and Next.js UI remain unbuilt.

## Phase 3: Commenter Import

I implemented `CsvCommenterSource`, `TestDatasetCommenterSource`, downloadable CSV template generation, cross-post deduplication by canonical profile URL, per-post coverage reporting, and FastAPI routes (`/api/templates/comments.csv`, `/api/runs/{run_id}/commenters`, `/api/runs/{run_id}/commenters/upload`).

What works:
- CSV import validates `post_url` against the run's 5 confirmed posts, validates `profile_url` (`linkedin.com/in/<slug>` for `REAL` runs, `example.invalid/in/<slug>` for `TEST` runs), preserves missing `headline`/`organisation`/`location` as `null`, scrubs email/phone patterns, and truncates comment snippets to 300 characters.
- Cross-post deduplication merges multiple comments from the same canonical profile URL into a single commenter record with full post-link traceability, while reporting rejected rows with line numbers and reasons.
- Completeness checking computes expected versus imported counts per post and flags gaps in `CoverageReport`.
- Verification: `.venv\Scripts\python.exe -m pytest -v` passed 18/18 tests in 2.27s, and probing `GET http://127.0.0.1:8000/api/templates/comments.csv` returned the 7-column CSV header.

What does not work / is not built yet:
- Local embeddings, LLM classification/scoring pipeline, CLI, export, and Next.js UI remain unbuilt.
