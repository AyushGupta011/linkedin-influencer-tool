# School Influencer Discovery Tool

An AI-assisted outreach discovery platform for identifying and ranking K-12 school-ecosystem influencers—such as education consultants, advisors, former principals, school directors, trustees, and multi-school operators—from LinkedIn post discussions.

Given a topic phrase (for example, `K12 B2B Sales`), the tool discovers 5 recent LinkedIn posts via a search API or manual URL entry, imports commenters through CSV upload, spreadsheet paste, or copied comment blocks, scores each unique commenter with embeddings and a multi-provider LLM fallback chain, and exports ranked outreach candidates with full post-to-commenter traceability.

No automated requests are ever sent to `linkedin.com`. Real LinkedIn data enters only through search API snippets or URLs, CSVs, and copied comments supplied by the user.

Maintainer: TODO(author): add your name
Demo recording: TODO(author): add Loom or video walkthrough link.
Live test-only demo URL (if deployed): TODO(author): add URL (must use only `data/test/`, never real people's data).

## Tested environment

Built and tested on Windows with Python 3.13.7, Node.js v22.14.0, and npm 10.9.2.

## How it works

1. **Post discovery (`SearchApiPostSource` / `ManualUrlPostSource`)**: Searches `site:linkedin.com/posts "<phrase>"` via Serper.dev or Tavily (or accepts manually pasted post URLs), tracks `access_method` and `date_source`, and requires confirming 5 posts before continuing.
2. **Commenter import & coverage**: Supports downloading a pre-filled 5-post CSV template, uploading a CSV, pasting rows from Excel/Google Sheets, adding rows inline, or pasting copied LinkedIn comment blocks per post. Profiles are canonicalized and deduplicated across posts, PII patterns (emails/phones) are redacted, and expected vs. imported counts are tracked per post.
3. **AI analysis & ranking**: Combines semantic persona similarity (`gemini-embedding-001` by default, or optional local `sentence-transformers/all-MiniLM-L6-v2`) with structured LLM classification across `groq -> gemini -> ollama`, engagement context signals, and a keyword baseline for comparison.
4. **Export & privacy controls**: Exports per-person CSV (`people.csv`), per-pair CSV (`pairs.csv`), and full JSON (`results.json`), with one-click UI and CLI data purge controls.

## Setup

### 1. Environment variables

Copy `.env.example` to `.env` and fill in your API keys:

```powershell
Copy-Item .env.example .env
```

Never commit `.env`. Check `.env.example` for all supported variables: `SERPER_API_KEY` or `TAVILY_API_KEY` for post search, `GROQ_API_KEY` and `GEMINI_API_KEY` for LLM classification and Gemini embeddings, and `OLLAMA_BASE_URL` / `OLLAMA_MODEL` if you run Ollama locally as a fallback.

### 2. Backend (Python + FastAPI + SQLite)

Create the virtual environment and install dependencies:

```powershell
uv venv --python C:\Python313\python.exe .venv
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
```

Run the test suite:

```powershell
.venv\Scripts\python.exe -m pytest -v
```

Start the FastAPI backend:

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

SQLite migrations in `app/adapters/storage/migrations.py` run automatically when the server starts or when the CLI initializes storage.

### 3. Frontend (Next.js + Tailwind)

Install dependencies and start the dev server:

```powershell
cd web
npm install
npm run dev
```

Open `http://127.0.0.1:3000`. If your backend runs on another address, set `NEXT_PUBLIC_API_URL` in `.env` or `web/.env.local`.

Note on Windows package installation: `pnpm install` failed in this environment with Windows `os error 5` while creating symlinks inside `node_modules/.pnpm`, so `npm install` was used instead.

## Running the CLI

Run the pipeline end to end on CSV inputs (use `--test-data` for synthetic profiles on `example.invalid`):

```powershell
.venv\Scripts\python.exe -m app.cli run --phrase "K12 B2B Sales" --posts data\test\posts.csv --comments data\test\comments.csv --test-data
```

Outputs are written to `data/exports/<run_id>/` (`results.json`, `people.csv`, and `pairs.csv`).

Evaluate the full pipeline against the keyword baseline using `data/eval/gold_template.csv`:

```powershell
.venv\Scripts\python.exe -m app.cli evaluate
```

Delete stored data for a single run or for all runs:

```powershell
.venv\Scripts\python.exe -m app.cli purge --run-id <run_id>
.venv\Scripts\python.exe -m app.cli purge --all
```

## Project layout

`app/domain/` holds framework-independent Pydantic models, adapter protocols, URL validation, scoring logic, and evaluation metrics. `app/adapters/` contains the LLM router (`groq`, `gemini`, `ollama`), embeddings (`GeminiEmbeddingProvider` using `gemini-embedding-001` by default for lightweight deployment, or optional local `sentence-transformers/all-MiniLM-L6-v2` via `EMBEDDING_PROVIDER=sentence_transformer`), search/manual/CSV sources, and SQLite storage. `app/services/` coordinates analysis and export, `app/api/` exposes FastAPI routes, `app/cli.py` provides the CLI, and `web/` contains the Next.js App Router UI.

Additional documentation lives in `docs/TECHNICAL_NOTE.md`, `docs/PRIVACY.md`, `docs/EVALUATION.md`, and `docs/DEMO_SCRIPT.md`.
