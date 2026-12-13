# What Is Still Needed From the Author

The MVP is complete and verified against the labelled synthetic test dataset (`data/test/`), mocked HTTP provider tests, and local `sentence-transformers/all-MiniLM-L6-v2` embeddings. To run against real LinkedIn posts and finalize the submission, I still need the following from you:

1. **API keys in `.env`** (copy `.env.example` to `.env`):
   - `SERPER_API_KEY` (or `TAVILY_API_KEY` with `SEARCH_PROVIDER=tavily`) for post discovery search.
   - `GROQ_API_KEY` and/or `GEMINI_API_KEY` for live LLM classification (or a running local Ollama instance with `llama3.2:3b`).
2. **5 confirmed LinkedIn post URLs** for `"K12 B2B Sales"` (either via `Search via API` in the UI, pasted in `2. Posts`, or in a `posts.csv` file for the CLI), along with visible comment counts if you want gap tracking.
3. **Hand-exported commenter CSV** matching `GET /api/templates/comments.csv` (`post_url,name,profile_url,headline,organisation,location,comment_text`) for those 5 posts.
4. **Relevance labels in `data/eval/gold_template.csv`**: fill the `relevant` column (`1` or `0`) for ~30 real or test commenters, then run `.venv\Scripts\python.exe -m app.cli evaluate` to populate real `Precision@10` and `nDCG@10` numbers in `docs/EVALUATION.md`.
5. **Submission metadata placeholders** (`TODO(author)` in `README.md`): your name, a recorded 5-10 minute demo video link, UI screenshots in `docs/evidence/`, and a live demo URL if you choose to deploy the `TEST DATA` mode.
