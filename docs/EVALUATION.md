# Evaluation

Evaluation has not been run yet because `data/eval/gold_template.csv` has no labelled rows (the `relevant` column is empty).

To run evaluation:
1. Label rows in `data/eval/gold_template.csv` with `1` (relevant) or `0` (not relevant).
2. Run `python -m app.cli evaluate --run-id <run_id>`.
