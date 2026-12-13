# Demo Script (5-10 Minutes)

## 1. Setup check (30 seconds)
Show `.env.example`, confirm `.env` stays local and gitignored, and start the FastAPI backend (`uvicorn app.main:app`) and Next.js frontend (`npm run dev` in `web/`). Point out that no code fetches `linkedin.com`.

## 2. Phrase input and Test Data banner (1 minute)
Open `http://127.0.0.1:3000`. Enter the demo phrase `K12 B2B Sales`. Explain the two modes: `New Run (Real Data)` and `Load Labelled Test Dataset`. Load the labelled test dataset (or open a real run if keys and CSV are ready) and point out the amber `TEST DATA` banner across the top of the UI.

## 3. Posts discovery and confirm-5 gate (1.5 minutes)
Navigate to `2. Posts`. Show how `Search via API` queries Serper/Tavily (`site:linkedin.com/posts "K12 B2B Sales"`), leaving missing `author` or `post_date` fields as `null` (`date_source=unknown`), and how manual entries record `access_method=manual_url` and `date_source=manual`. Show the editable visible comment counts and demonstrate that the pipeline requires confirming exactly 5 posts before continuing.

## 4. Commenter import, validation, and coverage check (1.5 minutes)
Navigate to `3. Commenters`. Point out the downloadable 7-column CSV template. Review the validation summary (`Rows Read`, `Accepted Rows`, `Unique Commenters`, `Rejected Rows` with explicit line-level reasons) and the per-post coverage table flagging posts where imported commenters are fewer than the visible comment count.

## 5. AI analysis and fallback chain (1.5 minutes)
Navigate to `4. Run Analysis`. Click `Start Analysis`. Explain that `gemini-embedding-001` (or optional local `all-MiniLM-L6-v2`) computes persona alignment, while `LLMRouter` classifies commenters into school-ecosystem indicators with evidence quotes across `groq -> gemini -> ollama`, retrying once and caching by SHA-256 prompt hash.

## 6. Ranked results and explainability (2 minutes)
Navigate to `5. Results`. Show sorting and filtering by indicator, `data_sufficiency`, and minimum score. Expand `Details` on a top-ranked person (e.g., `Test Person 01`) to show the exact score breakdown (embedding similarity 0.35, LLM classification 0.45, engagement context 0.20, keyword baseline), indicator evidence quotes, and linked posts. Then expand a low-ranked thin profile (`Test Person 25` or `Test Person 26`) to show `"not available"` for missing fields and low confidence / `insufficient` data sufficiency rather than guessing.

## 7. Export with traceability and privacy purge (1 minute)
Navigate to `6. Export` and download `people.csv` (one row per person with joined posts), `pairs.csv` (one row per person-post pair), and `results.json`, highlighting `data_label`, `access_method`, `retrieved_at`, `provider_name`, `model_name`, and coverage gaps. Finally open `7. Privacy`, review what is stored vs excluded, and click `Purge Selected Run` to delete the run from SQLite.
