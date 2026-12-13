"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { RunShell } from "@/components/RunShell";
import {
  AnalyzedCommenter,
  ApiError,
  apiFetch,
  RunDetailResponse,
  RunRecord,
} from "@/lib/api";

interface AnalysisProgress {
  total?: number;
  completed?: number;
  last_provider?: string;
  last_model?: string;
  embedding_model?: string;
}

export default function AnalyzePage() {
  const { runId } = useParams<{ runId: string }>();
  const [detail, setDetail] = useState<RunDetailResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    try {
      const data = await apiFetch<RunDetailResponse>(`/api/runs/${runId}`);
      setDetail(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load run state.");
    }
  }

  useEffect(() => {
    refresh();
  }, [runId]);

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => {
      refresh();
    }, 1200);
    return () => clearInterval(timer);
  }, [running]);

  async function handleRunAnalysis() {
    setError(null);
    setRunning(true);
    try {
      await apiFetch<AnalyzedCommenter[]>(`/api/runs/${runId}/analyze`, {
        method: "POST",
      });
      await refresh();
    } catch (err) {
      if (err instanceof ApiError && (err.status === 429 || err.status === 503)) {
        setError(
          `LLM Provider Error (${err.status}): ${err.detail}. Check API keys in .env or try again after rate-limit reset.`
        );
      } else {
        setError(err instanceof ApiError ? err.detail : "Analysis failed.");
      }
      await refresh();
    } finally {
      setRunning(false);
    }
  }

  const run: RunRecord | null = detail?.run ?? null;
  const progress = (run?.meta?.analysis_progress ?? {}) as AnalysisProgress;

  return (
    <RunShell run={run} runId={runId}>
      <div className="space-y-6">
        {(error || run?.error_message) && (
          <div
            role="alert"
            className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900"
          >
            <strong>Analysis Error:</strong> {error || run?.error_message}
          </div>
        )}

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-lg font-semibold text-slate-900">
                Run AI Analysis &amp; Ranking
              </h2>
              <p className="text-sm text-slate-600">
                Computes persona embeddings (<code>gemini-embedding-001</code> by default), calls
                the configured LLM fallback chain with prompt-hash caching, and ranks commenters.
              </p>
            </div>
            <button
              type="button"
              disabled={running}
              onClick={handleRunAnalysis}
              className="rounded-md bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {running ? "Analyzing..." : "Start Analysis"}
            </button>
          </div>

          <div className="mt-6 grid gap-4 sm:grid-cols-4">
            <div className="rounded-lg border border-slate-200 p-4">
              <div className="text-xs text-slate-500">Confirmed Posts</div>
              <div className="mt-1 text-xl font-semibold">
                {detail ? detail.posts.filter((p) => p.confirmed).length : 0} / 5
              </div>
            </div>
            <div className="rounded-lg border border-slate-200 p-4">
              <div className="text-xs text-slate-500">Unique Commenters</div>
              <div className="mt-1 text-xl font-semibold">{detail?.commenter_count ?? 0}</div>
            </div>
            <div className="rounded-lg border border-slate-200 p-4">
              <div className="text-xs text-slate-500">Progress</div>
              <div className="mt-1 text-xl font-semibold">
                {progress.completed ?? detail?.analysis_count ?? 0} /{" "}
                {progress.total ?? detail?.commenter_count ?? 0}
              </div>
            </div>
            <div className="rounded-lg border border-slate-200 p-4">
              <div className="text-xs text-slate-500">Last Provider / Model</div>
              <div className="mt-1 truncate text-sm font-mono text-slate-800">
                {progress.last_provider
                  ? `${progress.last_provider} / ${progress.last_model}`
                  : "not run yet"}
              </div>
            </div>
          </div>

          {run?.status === "completed" && (
            <div className="mt-6 flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
              <span>
                Analysis complete for <strong>{detail?.analysis_count}</strong> commenters.
              </span>
              <Link
                href={`/runs/${runId}/results`}
                className="rounded-md bg-emerald-600 px-4 py-2 font-medium text-white hover:bg-emerald-700"
              >
                View Ranked Results
              </Link>
            </div>
          )}
        </section>
      </div>
    </RunShell>
  );
}
