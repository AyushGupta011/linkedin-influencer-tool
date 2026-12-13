"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ApiError, apiFetch, RunRecord } from "@/lib/api";

const PRESET_PHRASES = [
  "K12 B2B Sales",
  "CBSE School Principals",
  "EdTech Institutional Sales",
  "School Network Partnerships",
];

const WORKFLOW_STEPS = [
  { num: "1", title: "Find 5 Posts", desc: "Search API or paste post URLs manually" },
  { num: "2", title: "Import Commenters", desc: "Upload CSV, paste from Sheets, or paste comments" },
  { num: "3", title: "AI Ranking", desc: "Embeddings + LLM indicators + engagement score" },
  { num: "4", title: "Traceable Export", desc: "People CSV, Pairs CSV, and JSON with audit fields" },
];

const DEMO_TEST_ONLY = process.env.NEXT_PUBLIC_DEMO_TEST_ONLY === "true";

export default function HomePage() {
  const router = useRouter();
  const [phrase, setPhrase] = useState("K12 B2B Sales");
  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function refreshRuns() {
    try {
      const data = await apiFetch<RunRecord[]>("/api/runs");
      setRuns(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach backend API.");
    }
  }

  useEffect(() => {
    refreshRuns();
  }, []);

  async function handleCreateRun(dataLabel: "REAL" | "TEST", preloadTest = false) {
    setError(null);
    setLoading(true);
    try {
      const run = await apiFetch<RunRecord>("/api/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ phrase: phrase.trim(), data_label: dataLabel }),
      });
      if (preloadTest) {
        await apiFetch(`/api/runs/${run.id}/load-test-dataset`, { method: "POST" });
      }
      router.push(`/runs/${run.id}/posts`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to create run.");
    } finally {
      setLoading(false);
    }
  }

  async function handleDeleteRun(runId: string) {
    setError(null);
    try {
      await apiFetch(`/api/runs/${runId}`, { method: "DELETE" });
      await refreshRuns();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to delete run.");
    }
  }

  return (
    <div className="space-y-8">
      <section className="rounded-2xl border border-slate-200/90 bg-gradient-to-br from-white via-white to-indigo-50/50 p-6 shadow-sm sm:p-8">
        <div className="max-w-3xl">
          <span className="inline-flex items-center rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700 ring-1 ring-inset ring-indigo-200">
            School-Network Outreach Discovery
          </span>
          <h1 className="mt-3 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
            Discover &amp; Rank School-Ecosystem Influencers
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-slate-600">
            Enter a LinkedIn topic phrase to collect 5 posts, import commenter exports, and rank
            consultants, advisors, former principals, directors, and trustees with explainable AI
            scoring. No automated requests are ever sent to <code>linkedin.com</code>.
          </p>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-5 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
          >
            {error}
          </div>
        )}

        <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex-1">
            <label htmlFor="phrase" className="block text-xs font-semibold uppercase tracking-wider text-slate-500">
              Topic Search Phrase
            </label>
            <input
              id="phrase"
              type="text"
              value={phrase}
              onChange={(e) => setPhrase(e.target.value)}
              placeholder="e.g. K12 B2B Sales"
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm transition focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
            />
          </div>
          {!DEMO_TEST_ONLY && (
            <button
              type="button"
              disabled={loading || phrase.trim().length < 2}
              onClick={() => handleCreateRun("REAL", false)}
              className="rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-700 disabled:opacity-50"
            >
              {loading ? "Starting..." : "New Run (Real Data)"}
            </button>
          )}
          <button
            type="button"
            disabled={loading || phrase.trim().length < 2}
            onClick={() => handleCreateRun("TEST", true)}
            className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm font-semibold text-amber-900 transition hover:bg-amber-100 disabled:opacity-50"
          >
            Load Test Dataset
          </button>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-xs text-slate-500">Try:</span>
          {PRESET_PHRASES.map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setPhrase(item)}
              className={`rounded-full px-2.5 py-1 text-xs font-medium transition ${
                phrase === item
                  ? "bg-indigo-100 text-indigo-800"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              {item}
            </button>
          ))}
        </div>

        <div className="mt-7 grid gap-3 border-t border-slate-200/70 pt-6 sm:grid-cols-2 lg:grid-cols-4">
          {WORKFLOW_STEPS.map((step) => (
            <div
              key={step.num}
              className="rounded-xl border border-slate-200/80 bg-white/80 p-3.5"
            >
              <div className="flex items-center gap-2">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-indigo-600 text-[11px] font-bold text-white">
                  {step.num}
                </span>
                <span className="text-xs font-semibold text-slate-900">{step.title}</span>
              </div>
              <p className="mt-1.5 text-xs text-slate-600">{step.desc}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Discovery Runs</h2>
            <p className="text-xs text-slate-500">
              Resume an existing run, inspect ranked results, or purge stored data.
            </p>
          </div>
          <button
            type="button"
            onClick={refreshRuns}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
          >
            Refresh
          </button>
        </div>

        {runs.length === 0 ? (
          <div className="mt-4 rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">
            No runs yet. Start a new run above or load the labelled test dataset.
          </div>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-3 py-2.5">Phrase</th>
                  <th className="px-3 py-2.5">Run ID</th>
                  <th className="px-3 py-2.5">Dataset</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Created</th>
                  <th className="px-3 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {runs.map((run) => (
                  <tr key={run.id} className="transition hover:bg-slate-50/80">
                    <td className="px-3 py-3 font-medium text-slate-900">{run.phrase}</td>
                    <td className="px-3 py-3 font-mono text-xs text-slate-500">{run.id}</td>
                    <td className="px-3 py-3">
                      {run.data_label === "TEST" ? (
                        <span className="inline-flex items-center rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
                          TEST DATA
                        </span>
                      ) : (
                        <span className="inline-flex items-center rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-900">
                          REAL
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-3">
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                        {run.status}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-xs text-slate-500">
                      {new Date(run.created_at).toLocaleString()}
                    </td>
                    <td className="space-x-2 px-3 py-3 text-right">
                      <Link
                        href={`/runs/${run.id}/posts`}
                        className="rounded-md bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
                      >
                        Open
                      </Link>
                      <Link
                        href={`/runs/${run.id}/results`}
                        className="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-200"
                      >
                        Results
                      </Link>
                      <button
                        type="button"
                        onClick={() => handleDeleteRun(run.id)}
                        className="rounded-md px-2.5 py-1 text-xs font-semibold text-red-600 hover:bg-red-50"
                      >
                        Purge
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
