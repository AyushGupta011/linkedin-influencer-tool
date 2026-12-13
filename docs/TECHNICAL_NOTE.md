# Technical Note

## Architecture

The codebase separates domain logic from infrastructure adapters. Everything in `app/domain/` (models, interfaces, URL normalization, scoring math, and IR evaluation metrics) has no dependency on FastAPI, SQLAlchemy, or HTTP clients. Concrete integrations sit behind `Protocol` interfaces in `app/adapters/`:

- `PostSource`: `SearchApiPostSource` (Serper.dev or Tavily) and `ManualUrlPostSource`
- `CommenterSource`: `CsvCommenterSource` and `TestDatasetCommenterSource`
- `LLMProvider` and `LLMRouterProtocol`: `GroqProvider`, `GeminiProvider`, and `OllamaProvider` behind `LLMRouter`
- `EmbeddingProvider`: `GeminiEmbeddingProvider` (`gemini-embedding-001` via `batchEmbedContents`, default so Render Free 512 MB deployments avoid loading PyTorch) and optional `SentenceTransformerEmbeddingProvider` (`sentence-transformers/all-MiniLM-L6-v2`, Apache-2.0, enabled via `EMBEDDING_PROVIDER=sentence_transformer`)
- `RunRepository` and `LLMCache`: `SqliteRunRepository` and `SqliteLLMCache` with versioned schema migrations (`schema_migrations`)

All outbound HTTP helpers call `enforce_non_linkedin_endpoint` to guarantee no request is ever made to `linkedin.com`. Runs enforce strict `REAL` vs `TEST` isolation so synthetic `example.invalid` rows and real LinkedIn URLs can never share a run.

## Data access: what I used, why, and the production path

For post discovery, I implemented `SearchApiPostSource` against Serper.dev (primary) and Tavily (secondary) using queries of the form `site:linkedin.com/posts "<phrase>"`. I chose Serper (2,500 free signup queries, no credit card) and Tavily (1,000 free credits per month, no credit card) after checking current free-tier options: Google Custom Search JSON API is closed to new customers and scheduled for shutdown, and Brave Search API requires a credit card at signup. Search results leave `author` or `post_date` as `null` when missing (`date_source=unknown`) so the user can inspect and fill them in manually (`date_source=manual`) before confirming exactly 5 posts.

For commenter collection, LinkedIn does not expose a free public comment API and scraping violates platform rules and breaks easily. The primary path is `CsvCommenterSource`, where the operator exports commenters manually using the downloadable 7-column CSV template (`post_url,name,profile_url,headline,organisation,location,comment_text`) and enters the visible comment count per post. The pipeline reports imported versus expected counts per post and flags gaps instead of hiding them.

In production, this manual export step should be replaced with an official LinkedIn Partner / Marketing API integration or a licensed data provider operating with explicit customer consent and compliant terms, preserving the same `PostSource` and `CommenterSource` interfaces.

## AI method and ranking logic

Each commenter's supplied text (headline/role, organisation, location, and comment snippets up to 300 characters) is scored across three signals and combined with weights defined in `config/personas.yaml`:

1. **Embedding similarity (weight 0.35):** By default, `GeminiEmbeddingProvider` calls `gemini-embedding-001` (`batchEmbedContents` with `taskType=SEMANTIC_SIMILARITY`, `outputDimensionality=768`) to embed each commenter's supplied profile text and four target EDXSO persona descriptions (`config/personas.yaml`) without requiring PyTorch in deployment. Local `sentence-transformers/all-MiniLM-L6-v2` (Apache-2.0) remains available via `EMBEDDING_PROVIDER=sentence_transformer`. Weighted cosine similarity is scaled from `[0, 0.70]` to `[0, 100]`.
2. **LLM structured classification (weight 0.45):** `LLMRouter` runs an ordered fallback chain (`groq -> gemini -> ollama`). On HTTP 429, 5xx, timeout, or invalid JSON / Pydantic schema failure, it retries once and then falls back to the next provider. Validated responses are cached in SQLite (`llm_cache`) by SHA-256 prompt hash. I selected `llama-3.3-70b-versatile` on Groq (free tier: 30 RPM, 1,000 RPD, strict/best-effort `json_schema` support) and `gemini-2.5-flash` on Google AI Studio (free tier via project-level RPM/TPM/RPD limits, `responseJsonSchema` support), with local Ollama (`llama3.2:3b`) as an optional final fallback. The LLM emits multi-label indicators from the fixed taxonomy, verbatim `evidence_quote` strings, `llm_relevance_score` (0-100), a 2-3 sentence explanation, `confidence` (0-1), and `data_sufficiency` (`sufficient`, `thin`, `insufficient`).
3. **Engagement context (weight 0.20):** Combines cross-post breadth across the 5 confirmed posts (up to 40 points), substantive vs trivial comment count (`len >= 35` and `>= 6` words excluding generic phrases like `CFBR` or `Great post!`, plus LLM judgment, up to 35 points), and school-sector expertise shown in the comment (25 points).

Alongside the full score, `compute_keyword_baseline_score` computes a plain keyword baseline (25 points per matched term from `config/personas.yaml`, capped at 100) for side-by-side comparison and evaluation (`Precision@10` and `nDCG`).

## Limitations

- Real-data runs depend on user-supplied API keys in `.env` and manually exported commenter CSVs; missing fields in CSVs stay `null` (`"not available"` in UI/exports).
- Commenter recall is bounded by what the operator exports from LinkedIn; the coverage table makes gaps visible rather than estimating missing people.
- Free-tier LLM providers enforce daily and per-minute rate limits (`429`), and Google AI Studio's free tier permits prompt data use for product improvement; sensitive real outreach lists should use a paid API tier or local Ollama.
- Local Ollama failed to auto-start in the sandboxed test environment due to AppData log access restrictions, so live Ollama inference was not run on this machine (covered by mocked HTTP tests).
