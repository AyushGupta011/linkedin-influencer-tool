# Verification Evidence

This folder contains command outputs captured directly from local test and build runs:

- `pytest_output.txt`: full `pytest -v` run across all 7 test modules (25 tests).
- `nextjs_build.txt`: `npm run build` output from `web/` showing TypeScript compilation and all 7 App Router routes.
- `server_smoke.txt`: live HTTP probe against `uvicorn app.main:app` (port 8000) and `next start` (port 3000) creating a `TEST` run, loading `data/test/`, checking UI pages, and purging the run.

## UI screenshots

TODO(author): start the backend and frontend locally, load the `TEST DATA` dataset, and capture screenshots of the Phrase, Posts, Commenters, Analyze, Results (with expanded breakdown), Export, and Data & Privacy screens into this folder. (Screenshots were not captured in this headless terminal session.)
