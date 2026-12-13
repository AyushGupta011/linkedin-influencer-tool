"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ApiError, apiFetch, RunRecord } from "@/lib/api";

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
        router.push(`/runs/${run.id}/posts`);
      } else {
        router.push(`/runs/${run.id}/posts`);
      }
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
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">
          Start a School Influencer Discovery Run
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Enter a LinkedIn topic phrase to find 5 recent posts, import commenter exports, and rank
          school-ecosystem influencers for EDXSO outreach. No automated requests are ever made to
          linkedin.com.
        </p>

        {error && (
          <div
            role="alert"
            className="mt-4 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
          >
            {error}
          </div>
        )}

        <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex-1">
            <label htmlFor="phrase" className="block text-sm font-medium text-slate-700">
              Search Phrase
            </label>
            <input
              id="phrase"
              type="text"
              value={phrase}
              onChange={(e) => setPhrase(e.target.value)}
              placeholder="e.g. K12 B2B Sales"
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm shadow-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <button
            type="button"
            disabled={loading || phrase.trim().length < 2}
            onClick={() => handleCreateRun("REAL", false)}
            className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {loading ? "Starting..." : "New Run (Real Data)"}
          </button>
          <button
            type="button"
            disabled={loading || phrase.trim().length < 2}
            onClick={() => handleCreateRun("TEST", true)}
            className="rounded-md border border-amber-400 bg-amber-50 px-4 py-2 text-sm font-medium text-amber-900 hover:bg-amber-100 disabled:opacity-50"
          >
            Load Labelled Test Dataset
          </button>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-slate-900">Existing Runs</h2>
          <button
            type="button"
            onClick={refreshRuns}
            className="text-sm font-medium text-indigo-600 hover:text-indigo-800"
          >
            Refresh
          </button>
        </div>

        {runs.length === 0 ? (
          <p className="mt-4 text-sm text-slate-500">
            No runs yet. Start a new run above or load the labelled test dataset.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-medium uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Phrase</th>
                  <th className="px-3 py-2">Run ID</th>
                  <th className="px-3 py-2">Label</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Created</th>
                  <th className="px-3 py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {runs.map((run) => (
                  <tr key={run.id} className="hover:bg-slate-50">
                    <td className="px-3 py-2.5 font-medium text-slate-900">{run.phrase}</td>
                    <td className="px-3 py-2.5 font-mono text-xs text-slate-600">{run.id}</td>
                    <td className="px-3 py-2.5">
                      {run.data_label === "TEST" ? (
                        <span className="rounded bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-900">
                          TEST DATA
                        </span>
                      ) : (
                        <span className="rounded bg-emerald-100 px-2 py-0.5 text-xs font-semibold text-emerald-900">
                          REAL
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-slate-700">{run.status}</td>
                    <td className="px-3 py-2.5 text-slate-500">
                      {new Date(run.created_at).toLocaleString()}
                    </td>
                    <td className="space-x-3 px-3 py-2.5 text-right">
                      <Link
                        href={`/runs/${run.id}/posts`}
                        className="font-medium text-indigo-600 hover:underline"
                      >
                        Open
                      </Link>
                      <Link
                        href={`/runs/${run.id}/results`}
                        className="font-medium text-slate-700 hover:underline"
                      >
                        Results
                      </Link>
                      <button
                        type="button"
                        onClick={() => handleDeleteRun(run.id)}
                        className="font-medium text-red-600 hover:underline"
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
