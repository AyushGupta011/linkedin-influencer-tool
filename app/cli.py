"""Command-line interface for running pipelines, purging data, and evaluating ranking."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import uuid
from pathlib import Path

from app.adapters.sources.csv_commenters import (
    CsvCommenterSource,
    deduplicate_commenters_and_build_coverage,
)
from app.adapters.sources.manual_posts import load_posts_from_csv
from app.adapters.storage.db import make_engine, make_session_factory
from app.adapters.storage.migrations import run_migrations
from app.adapters.storage.repository import SqliteLLMCache, SqliteRunRepository
from app.config import PROJECT_ROOT, get_settings
from app.domain.evaluation import ndcg_at_k, precision_at_k
from app.domain.models import AccessMethod, DataLabel, RunStatus
from app.domain.validation import canonicalize_profile_url
from app.services.export import (
    build_json_export,
    build_pairs_csv_export,
    build_people_csv_export,
)
from app.services.pipeline import analyze_run, build_embedding_provider, build_llm_router


def _init_storage(db_url: str | None = None):
    settings = get_settings()
    engine = make_engine(db_url or settings.database_url)
    run_migrations(engine)
    sf = make_session_factory(engine)
    return settings, SqliteRunRepository(sf), SqliteLLMCache(sf)


def cmd_run(args: argparse.Namespace) -> int:
    settings, repo, cache = _init_storage(args.db_url)
    data_label = DataLabel.TEST if args.test_data else DataLabel.REAL

    posts_path = Path(args.posts)
    comments_path = Path(args.comments)
    if not posts_path.exists():
        print(f"Error: posts file not found: {posts_path}", file=sys.stderr)
        return 1
    if not comments_path.exists():
        print(f"Error: comments file not found: {comments_path}", file=sys.stderr)
        return 1

    run_id = args.run_id or uuid.uuid4().hex[:12]
    repo.create_run(run_id=run_id, phrase=args.phrase, data_label=data_label)

    posts = load_posts_from_csv(posts_path, data_label=data_label)
    confirmed_posts = repo.confirm_posts(run_id, posts)

    access_method = AccessMethod.TEST_DATA if data_label == DataLabel.TEST else AccessMethod.MANUAL_CSV
    comment_src = CsvCommenterSource(
        csv_path=comments_path,
        confirmed_post_urls={p.url for p in confirmed_posts},
        data_label=data_label,
        access_method=access_method,
    )
    valid_rows, raw_rejected = comment_src.load_rows()
    commenters, coverage = deduplicate_commenters_and_build_coverage(
        run_id=run_id,
        confirmed_posts=confirmed_posts,
        valid_rows=valid_rows,
        raw_rejected=raw_rejected,
    )
    repo.save_commenters(run_id, commenters)
    repo.update_run_status(
        run_id,
        RunStatus.COMMENTERS_IMPORTED,
        meta_update={"coverage_report": coverage.model_dump(mode="json")},
    )

    llm_router = build_llm_router(settings, cache)
    embedding_provider = build_embedding_provider(settings)
    results = analyze_run(
        run_id=run_id,
        repo=repo,
        llm_router=llm_router,
        embedding_provider=embedding_provider,
    )

    run_record = repo.get_run(run_id)
    assert run_record is not None

    out_dir = Path(args.out_dir) if args.out_dir else (PROJECT_ROOT / "data" / "exports" / run_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(
        build_json_export(run=run_record, results=results, coverage=coverage),
        encoding="utf-8",
    )
    (out_dir / "people.csv").write_text(
        build_people_csv_export(results=results, coverage=coverage),
        encoding="utf-8",
    )
    (out_dir / "pairs.csv").write_text(
        build_pairs_csv_export(results=results, coverage=coverage),
        encoding="utf-8",
    )

    summary = {
        "run_id": run_id,
        "phrase": args.phrase,
        "data_label": data_label.value,
        "posts_confirmed": len(confirmed_posts),
        "unique_commenters": len(results),
        "rejected_rows": len(coverage.rejected_rows),
        "export_dir": str(out_dir),
    }
    print(json.dumps(summary, indent=2))
    return 0


def cmd_purge(args: argparse.Namespace) -> int:
    _, repo, _ = _init_storage(args.db_url)
    if args.all:
        count = repo.purge_all()
        print(f"Purged {count} run(s) and all associated posts, commenters, and analyses.")
        return 0
    if not args.run_id:
        print("Error: specify --run-id <id> or --all.", file=sys.stderr)
        return 1
    deleted = repo.purge_run(args.run_id)
    if not deleted:
        print(f"Run {args.run_id} not found.", file=sys.stderr)
        return 1
    print(f"Purged run {args.run_id} and all associated records.")
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    _, repo, _ = _init_storage(args.db_url)
    gold_path = Path(args.gold)
    out_path = Path(args.out)

    if not gold_path.exists():
        msg = (
            "# Evaluation\n\n"
            f"Evaluation has not been run because `{gold_path}` was not found.\n"
        )
        out_path.write_text(msg, encoding="utf-8")
        print(f"Gold file not found: {gold_path}. Wrote status to {out_path}.")
        return 1

    labels_by_profile: dict[str, int] = {}
    with gold_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            raw_url = (row.get("profile_url") or "").strip()
            raw_rel = (row.get("relevant") or "").strip()
            if not raw_url or raw_rel == "":
                continue
            try:
                rel_val = int(raw_rel)
            except ValueError:
                continue
            data_label = DataLabel.TEST if "example.invalid" in raw_url.lower() else DataLabel.REAL
            try:
                canonical = canonicalize_profile_url(raw_url, data_label)
            except ValueError:
                continue
            labels_by_profile[canonical] = 1 if rel_val > 0 else 0

    if not labels_by_profile:
        msg = (
            "# Evaluation\n\n"
            "Evaluation has not been run yet because `data/eval/gold_template.csv` has no labelled rows "
            "(the `relevant` column is empty).\n\n"
            "To run evaluation:\n"
            "1. Label rows in `data/eval/gold_template.csv` with `1` (relevant) or `0` (not relevant).\n"
            "2. Run `python -m app.cli evaluate --run-id <run_id>`.\n"
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(msg, encoding="utf-8")
        print("Evaluation has not been run: gold_template.csv contains no labelled rows.")
        return 0

    runs = repo.list_runs()
    target_run = repo.get_run(args.run_id) if args.run_id else (runs[0] if runs else None)
    if target_run is None:
        msg = (
            "# Evaluation\n\n"
            "Evaluation has not been run because no completed run exists in the local database.\n"
        )
        out_path.write_text(msg, encoding="utf-8")
        print("Evaluation has not been run: no run found in database.")
        return 1

    results = repo.get_analyses(target_run.id)
    if not results:
        print(f"Run {target_run.id} has no analysis results to evaluate.", file=sys.stderr)
        return 1

    matched_full = []
    for r in results:
        if r.profile_url in labels_by_profile:
            matched_full.append((r, labels_by_profile[r.profile_url]))

    if not matched_full:
        msg = (
            "# Evaluation\n\n"
            f"Evaluation has not been run: 0 profile URLs in run `{target_run.id}` matched `{gold_path}`.\n"
        )
        out_path.write_text(msg, encoding="utf-8")
        print("No overlapping profile URLs between run results and gold labels.")
        return 1

    full_rels = [rel for _, rel in sorted(matched_full, key=lambda x: x[0].rank)]
    baseline_sorted = sorted(
        matched_full,
        key=lambda x: (-x[0].score_breakdown.keyword_baseline_score, x[0].rank),
    )
    baseline_rels = [rel for _, rel in baseline_sorted]

    k = min(10, len(full_rels))
    full_p10 = precision_at_k(full_rels, k=10)
    full_ndcg = ndcg_at_k(full_rels, k=10)
    base_p10 = precision_at_k(baseline_rels, k=10)
    base_ndcg = ndcg_at_k(baseline_rels, k=10)

    report = (
        "# Evaluation\n\n"
        f"- Run ID: `{target_run.id}` (`{target_run.data_label.value}`)\n"
        f"- Phrase: `{target_run.phrase}`\n"
        f"- Gold file: `{gold_path}`\n"
        f"- Matched labelled profiles: {len(matched_full)}\n\n"
        f"| Method | Precision@{k} | nDCG@{k} |\n"
        "| --- | ---: | ---: |\n"
        f"| Full pipeline (embeddings + LLM + engagement) | {full_p10:.4f} | {full_ndcg:.4f} |\n"
        f"| Keyword baseline | {base_p10:.4f} | {base_ndcg:.4f} |\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    print(report)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="School Influencer Discovery Tool CLI",
    )
    parser.add_argument("--db-url", default=None, help="Override SQLite DATABASE_URL")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run end-to-end discovery pipeline from CSV inputs")
    run_p.add_argument("--phrase", required=True, help="Search phrase, e.g. 'K12 B2B Sales'")
    run_p.add_argument("--posts", required=True, help="CSV of 5 confirmed posts")
    run_p.add_argument("--comments", required=True, help="CSV of commenters")
    run_p.add_argument("--run-id", default=None, help="Optional explicit run ID")
    run_p.add_argument("--test-data", action="store_true", help="Mark run as TEST data")
    run_p.add_argument("--out-dir", default=None, help="Directory for JSON/CSV exports")
    run_p.set_defaults(func=cmd_run)

    purge_p = sub.add_parser("purge", help="Delete stored personal/outreach data")
    purge_p.add_argument("--run-id", default=None, help="Run ID to delete")
    purge_p.add_argument("--all", action="store_true", help="Delete all runs")
    purge_p.set_defaults(func=cmd_purge)

    eval_p = sub.add_parser("evaluate", help="Compute Precision@10 and nDCG against gold labels")
    eval_p.add_argument(
        "--gold",
        default=str(PROJECT_ROOT / "data" / "eval" / "gold_template.csv"),
        help="Path to gold labels CSV",
    )
    eval_p.add_argument("--run-id", default=None, help="Run ID to evaluate (defaults to latest)")
    eval_p.add_argument(
        "--out",
        default=str(PROJECT_ROOT / "docs" / "EVALUATION.md"),
        help="Output markdown report path",
    )
    eval_p.set_defaults(func=cmd_evaluate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
