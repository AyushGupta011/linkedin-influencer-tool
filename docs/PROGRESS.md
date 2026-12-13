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
