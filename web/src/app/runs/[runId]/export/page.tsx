"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { RunShell } from "@/components/RunShell";
import {
  API_BASE,
  ApiError,
  apiFetch,
  CoverageReport,
  RunDetailResponse,
  RunRecord,
} from "@/lib/api";

export default function ExportPage() {
  const { runId } = useParams<{ runId: string }>();
  const [run, setRun] = useState<RunRecord | null>(null);
  const [analysisCount, setAnalysisCount] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const detail = await apiFetch<RunDetailResponse>(`/api/runs/${runId}`);
        setRun(detail.run);
        setAnalysisCount(detail.analysis_count);
      } catch (err) {
        setError(err instanceof ApiError ? err.detail : "Failed to load run.");
      }
    }
    load();
  }, [runId]);

  const coverage = run?.meta?.coverage_report as CoverageReport | undefined;

  return (
    <RunShell run={run} runId={runId}>
      <div className="space-y-6">
        {error && (
          <div
            role="alert"
            className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
          >
            {error}
          </div>
        )}

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">
            Export Ranked Results &amp; Traceability
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Exports include person fields, matched indicators, score breakdown, explanation,
            confidence, post-to-commenter traceability, <code>access_method</code>,{" "}
            <code>retrieved_at</code>, <code>data_label</code>, and model/provider provenance.
            Analyzed rows ready: <strong>{analysisCount}</strong>.
          </p>

          <div className="mt-5 grid gap-4 sm:grid-cols-3">
            <a
              href={`${API_BASE}/api/runs/${runId}/export/people.csv`}
              className="group rounded-xl border border-slate-200 bg-slate-50/70 p-5 text-left transition hover:border-indigo-400 hover:bg-indigo-50/40 hover:shadow-sm"
            >
              <div className="flex items-center justify-between">
                <span className="rounded bg-emerald-100 px-2 py-0.5 text-[11px] font-bold text-emerald-800">
                  CSV
                </span>
                <span className="text-xs font-semibold text-indigo-600 group-hover:underline">
                  Download &rarr;
                </span>
              </div>
              <div className="mt-3 text-sm font-semibold text-slate-900">People CSV</div>
              <div className="mt-1 text-xs text-slate-600">
                One row per person with joined post traceability
              </div>
            </a>
            <a
              href={`${API_BASE}/api/runs/${runId}/export/pairs.csv`}
              className="group rounded-xl border border-slate-200 bg-slate-50/70 p-5 text-left transition hover:border-indigo-400 hover:bg-indigo-50/40 hover:shadow-sm"
            >
              <div className="flex items-center justify-between">
                <span className="rounded bg-emerald-100 px-2 py-0.5 text-[11px] font-bold text-emerald-800">
                  CSV
                </span>
                <span className="text-xs font-semibold text-indigo-600 group-hover:underline">
                  Download &rarr;
                </span>
              </div>
              <div className="mt-3 text-sm font-semibold text-slate-900">Person-Post Pairs CSV</div>
              <div className="mt-1 text-xs text-slate-600">
                One row per (person, post) pair with comment snippet
              </div>
            </a>
            <a
              href={`${API_BASE}/api/runs/${runId}/export/json`}
              className="group rounded-xl border border-slate-200 bg-slate-50/70 p-5 text-left transition hover:border-indigo-400 hover:bg-indigo-50/40 hover:shadow-sm"
            >
              <div className="flex items-center justify-between">
                <span className="rounded bg-indigo-100 px-2 py-0.5 text-[11px] font-bold text-indigo-800">
                  JSON
                </span>
                <span className="text-xs font-semibold text-indigo-600 group-hover:underline">
                  Download &rarr;
                </span>
              </div>
              <div className="mt-3 text-sm font-semibold text-slate-900">Full JSON</div>
              <div className="mt-1 text-xs text-slate-600">
                Structured results, coverage report, and run metadata
              </div>
            </a>
          </div>
        </section>

        {coverage && (
          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h3 className="text-base font-semibold text-slate-900">
              Coverage Included in Export
            </h3>
            <ul className="mt-3 space-y-2 text-sm text-slate-700">
              {coverage.per_post.map((p) => (
                <li key={p.post_url} className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-xs">{p.post_url}</span>
                  <span
                    className={`rounded px-2 py-0.5 text-xs font-medium ${
                      p.has_gap
                        ? "bg-amber-100 text-amber-900"
                        : "bg-emerald-100 text-emerald-900"
                    }`}
                  >
                    {p.note}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </RunShell>
  );
}
