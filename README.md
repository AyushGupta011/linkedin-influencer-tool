# School Influencer Discovery Tool

Built by TODO(author): add your name as a take-home assignment for an AI Intern role at EDXSO.

This tool takes a topic phrase (demo phrase: `K12 B2B Sales`), discovers 5 recent LinkedIn posts through a search API or manual URL entry, imports commenter exports from CSV, scores each unique commenter with local embeddings and a free-tier LLM fallback chain, and exports ranked outreach candidates with full post-to-commenter traceability.

No automated requests are ever sent to `linkedin.com`. Real LinkedIn data enters only through search API snippets or CSVs and URLs supplied by the operator.

Demo recording: TODO(author): add Loom or video walkthrough link.
Live test-only demo URL (if deployed): TODO(author): add URL (must use only `data/test/`, never real people's data).

## Tested environment

I built and tested this project on Windows with Python 3.13.7, Node.js v22.14.0, and npm 10.9.2.

## Setup

### 1. Environment variables

Copy `.env.example` to `.env` and fill in your API keys:

```powershell
Copy-Item .env.example .env
```

Never commit `.env`. Check `.env.example` for all supported variables: `SERPER_API_KEY` or `TAVILY_API_KEY` for post search, `GROQ_API_KEY` and `GEMINI_API_KEY` for LLM classification, and `OLLAMA_BASE_URL` / `OLLAMA_MODEL` if you run Ollama locally as a third fallback.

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
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

SQLite migrations in `app/adapters/storage/migrations.py` run automatically when the server starts or when the CLI initializes storage.

### 3. Frontend (Next.js + Tailwind)

Install dependencies and build or run the dev server:

```powershell
cd web
npm install
npm run dev
```

Open `http://127.0.0.1:3000`. If your backend runs on another address, set `NEXT_PUBLIC_API_URL` in `.env` or `web/.env.local`.

Note on Windows package installation: `pnpm install` failed in this environment with Windows `os error 5` while creating symlinks inside `node_modules/.pnpm`, so I used `npm install`.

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

`app/domain/` holds framework-independent Pydantic models, adapter protocols, URL validation, scoring logic, and evaluation metrics. `app/adapters/` contains the LLM router (`groq`, `gemini`, `ollama`), embeddings (`GeminiEmbeddingProvider` using `gemini-embedding-001` by default for lightweight cloud/Render deployment, or optional local `sentence-transformers/all-MiniLM-L6-v2` via `EMBEDDING_PROVIDER=sentence_transformer`), search/manual/CSV sources, and SQLite storage. `app/services/` coordinates analysis and export, `app/api/` exposes FastAPI routes, `app/cli.py` provides the CLI, and `web/` contains the Next.js App Router UI.
