# Privacy and Data Minimization

## What is stored

The local SQLite database (`data/app.db`) stores only the fields needed to evaluate and trace school-network outreach candidates:

- Run metadata: search phrase, run ID, status, timestamps, and `data_label` (`REAL` or `TEST`).
- Post metadata: canonical post URL, optional author, optional post date, optional snippet (up to 400 characters), `date_source`, `access_method`, `retrieved_at`, and optional visible comment count.
- Commenter metadata: name, canonical LinkedIn profile URL (or `example.invalid` URL in `TEST` mode), supplied headline/role, supplied organisation, supplied location, `access_method`, `retrieved_at`, and `data_label`. Missing fields are stored as `null` and displayed as `"not available"`.
- Comment linkage: comment snippet truncated to a maximum of 300 characters per `(person, post)` pair.
- Analysis output: matched school-ecosystem indicators with evidence quotes, score breakdown, explanation, confidence, `data_sufficiency`, and the provider/model/version used.

## What is not stored or logged

- Emails, phone numbers, physical addresses, and messaging IDs are never stored. `sanitize_outreach_text` redacts accidental email or 10+ digit phone patterns during import.
- No LinkedIn login credentials, cookies, or session tokens are requested or stored.
- Application logs (`app.llm`, `app.search`, `app.pipeline`, `app.embeddings`) record only prompt hash prefixes, provider names, model names, counts, latencies, and error classes. Names, profile URLs, and comment text are never written to logs.
- `llm_cache` stores structured JSON classification outputs keyed by SHA-256 prompt hash to avoid duplicate API calls; purging or deleting `data/app.db` removes it completely.

## Retention, deletion, and consent

Real commenter data is stored only locally in SQLite and must never be deployed publicly. A public demo, if any, must use only the labelled test dataset (`data/test/`).

Users can delete data at any time through two supported paths:

1. **UI:** Open the `Data & Privacy` page (`/privacy`) and click `Purge Selected Run` (deletes one run and all cascading posts, commenters, and analyses) or `Purge All Runs`.
2. **CLI:** Run `python -m app.cli purge --run-id <run_id>` or `python -m app.cli purge --all`.

Because this MVP processes publicly visible post engagement exported manually by an operator, production outreach should incorporate legitimate-interest review or direct opt-in consent and official API access agreements before scaling.
