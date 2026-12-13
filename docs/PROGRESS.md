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

## Phase 4: AI Analysis and Ranking

I implemented the local embedding provider (`sentence-transformers/all-MiniLM-L6-v2`, Apache-2.0 license), domain scoring logic (`app/domain/scoring.py`), the `analyze_run` orchestration pipeline (`app/services/pipeline.py`), and the analysis endpoints (`POST /api/runs/{run_id}/analyze`, `GET /api/runs/{run_id}/results`).

What works:
- `SentenceTransformerEmbeddingProvider` loads `sentence-transformers/all-MiniLM-L6-v2` locally on CPU and produces 384-dimensional L2-normalized vectors.
- The scoring pipeline computes embedding cosine similarity against `config/personas.yaml`, executes structured LLM indicator classification via `LLMRouter` with prompt-hash caching, evaluates engagement context (post count out of 5, substantive vs generic comment length, school-sector expertise), combines them using configurable weights (`0.35 / 0.45 / 0.20`), and computes a plain keyword baseline score alongside the full score.
- Missing profile fields stay `null`, and thin profiles are instructed to score low with low confidence and `data_sufficiency=insufficient`.
- Verification: `.venv\Scripts\python.exe -m pytest -v` passed 21/21 tests in 3.16s, and running `SentenceTransformerEmbeddingProvider().embed_texts(...)` directly returned 2 vectors of dimension 384 from local cache.

What does not work / is not built yet:
- Live LLM classification calls require `GROQ_API_KEY` or `GEMINI_API_KEY` in `.env` (or a running local Ollama instance).
- Export (CSV/JSON), purge CLI, evaluation (`precision@10` / `nDCG`), labelled test dataset, and Next.js UI remain unbuilt.

## Phase 5: UI and CLI

I implemented the export builders (`app/services/export.py`), FastAPI export and test-loader routes (`app/api/routes_export.py`), precision@10 and nDCG calculation (`app/domain/evaluation.py`), the CLI (`app/cli.py`), and the Next.js App Router + Tailwind UI in `web/`.

What works:
- `python -m app.cli run` executes the full pipeline from `--posts` and `--comments` CSVs and writes `results.json`, `people.csv` (one row per person with joined posts), and `pairs.csv` (one row per person-post pair). `python -m app.cli purge` deletes a run or all runs.
- All 7 Next.js pages build cleanly (`npm run build` passed with 0 errors): Phrase Input (`/`), Posts (`/runs/[runId]/posts`), Commenters (`/runs/[runId]/commenters`), Run Analysis (`/runs/[runId]/analyze`), Results (`/runs/[runId]/results`), Export (`/runs/[runId]/export`), and Data & Privacy (`/privacy`).
- The UI displays a persistent `TEST DATA` banner when `data_label=TEST`, shows `"not available"` for null role/organisation/location fields, expands score breakdowns per person, and exposes run and all-data purge controls.
- Verification: `.venv\Scripts\python.exe -m pytest -v` passed 23/23 tests in 4.42s. Running `uvicorn app.main:app` on port 8000 and `next start` on port 3000 returned HTTP 200 for `/health`, `/`, and `/privacy`.

What does not work / is not built yet:
- The labelled test dataset (`data/test/`), `data/eval/gold_template.csv`, and evaluation tests are not added yet (Phase 6).
- Documentation files (`README.md`, `TECHNICAL_NOTE.md`, `PRIVACY.md`, `EVALUATION.md`, `DEMO_SCRIPT.md`, `NEEDS_FROM_AUTHOR.md`, and `docs/evidence/`) remain to be written (Phase 7).

## Phase 6: Test Dataset, Export, Purge, Evaluation

I created the labelled synthetic test dataset in `data/test/` (`posts.csv` with 5 posts on `example.invalid` and `comments.csv` with 30 unique synthetic profiles `Test Person 01` through `Test Person 30` across 35 rows, intentionally including coverage gaps and thin profiles), created `data/eval/gold_template.csv`, and added `tests/test_export_eval_purge.py`.

What works:
- `POST /api/runs/{run_id}/load-test-dataset` loads the 5 synthetic posts and 30 unique synthetic commenters into a `TEST` run, enforces `data_label=TEST` and `access_method=test_data`, and flags coverage gaps where imported counts are below expected counts.
- `python -m app.cli evaluate` computes `Precision@10` and `nDCG@10` for the full pipeline versus the keyword baseline when labels are present, and writes an explicit "not run yet" status to `docs/EVALUATION.md` when `gold_template.csv` has no user-supplied labels.
- Verification: `.venv\Scripts\python.exe -m pytest -v` passed 25/25 tests in 4.44s. Running `.venv\Scripts\python.exe -m app.cli evaluate` updated `docs/EVALUATION.md` without inventing numbers.

What does not work / is not built yet:
- `data/eval/gold_template.csv` has not been labelled by the author yet, so real evaluation metrics are not available.
- Remaining documentation (`README.md`, `docs/TECHNICAL_NOTE.md`, `docs/PRIVACY.md`, `docs/DEMO_SCRIPT.md`, `docs/NEEDS_FROM_AUTHOR.md`) and `docs/evidence/` outputs are scheduled for Phase 7.

## Phase 7: Docs, Evidence, and Demo Script

I wrote `README.md`, `docs/TECHNICAL_NOTE.md` (including the section "Data access: what I used, why, and the production path"), `docs/PRIVACY.md`, `docs/DEMO_SCRIPT.md`, `docs/NEEDS_FROM_AUTHOR.md`, and captured command evidence under `docs/evidence/`.

What works:
- Full backend test suite (`pytest -v`) passed 25/25 tests in 4.64s (`docs/evidence/pytest_output.txt`).
- Production Next.js build (`npm run build` in `web/`) compiled all 7 App Router pages cleanly (`docs/evidence/nextjs_build.txt`).
- Live smoke test against `uvicorn` (port 8000) and `next start` (port 3000) returned HTTP 200 on `/health`, loaded 5 test posts and 30 test commenters via `/api/runs/{run_id}/load-test-dataset`, served HTTP 200 on `/`, `/runs/{run_id}/posts`, `/runs/{run_id}/results`, and `/privacy`, and purged the test run cleanly (`docs/evidence/server_smoke.txt`).

What remains for the author:
- Supply `.env` API keys, 5 real post URLs, hand-exported commenter CSV, and relevance labels in `data/eval/gold_template.csv`.
- Fill `TODO(author)` placeholders in `README.md` and capture UI screenshots into `docs/evidence/`.

## Post-Phase 7 Update: Gemini Embeddings Default

To keep Render Free (512 MB RAM) deployments lightweight without installing PyTorch in the base container, I added `GeminiEmbeddingProvider` (`app/adapters/embeddings/gemini_embedding.py`) using `gemini-embedding-001` (`batchEmbedContents`, `taskType=SEMANTIC_SIMILARITY`, `outputDimensionality=768`) and made `EMBEDDING_PROVIDER=gemini` the default in `app/config.py` and `.env.example`.

What changed:
- Moved `sentence-transformers` and `numpy` to optional `[project.optional-dependencies] local-embeddings` in `pyproject.toml`, and added `requirements.txt` for lightweight Python deployments.
- `SentenceTransformerEmbeddingProvider` remains available when `EMBEDDING_PROVIDER=sentence_transformer`.
- Verification: `.venv\Scripts\python.exe -m pytest -v` passed 27/27 tests in 5.06s (including mocked `GeminiEmbeddingProvider` batching, normalization, missing-key, and 429 tests) and `npm run build` in `web/` succeeded.
- Live `gemini-embedding-001` requests are unverified until `GEMINI_API_KEY` is provided in `.env`.
