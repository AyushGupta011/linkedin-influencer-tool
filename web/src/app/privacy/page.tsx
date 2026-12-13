"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ApiError, apiFetch, RunRecord } from "@/lib/api";

function PrivacyContent() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const initialRunId = searchParams.get("runId") || "";

  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [selectedRunId, setSelectedRunId] = useState(initialRunId);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function loadRuns() {
    try {
      const data = await apiFetch<RunRecord[]>("/api/runs");
      setRuns(data);
      if (!selectedRunId && data.length > 0) {
        setSelectedRunId(data[0].id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not fetch runs.");
    }
  }

  useEffect(() => {
    loadRuns();
  }, []);

  async function handlePurgeRun() {
    if (!selectedRunId) return;
    setError(null);
    setMessage(null);
    setBusy(true);
    try {
      await apiFetch(`/api/runs/${selectedRunId}`, { method: "DELETE" });
      setMessage(`Purged run ${selectedRunId} and all associated posts, commenters, and scores.`);
      setSelectedRunId("");
      await loadRuns();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to purge run.");
    } finally {
      setBusy(false);
    }
  }

  async function handlePurgeAll() {
    setError(null);
    setMessage(null);
    setBusy(true);
    try {
      const res = await apiFetch<{ purged_runs: number }>("/api/runs", { method: "DELETE" });
      setMessage(`Purged ${res.purged_runs} run(s) from local SQLite storage.`);
      setSelectedRunId("");
      await loadRuns();
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to purge all data.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">Data Minimization &amp; Privacy</h1>
        <p className="mt-1 text-sm text-slate-600">
          This tool stores only the fields required for EDXSO school-network outreach evaluation.
        </p>

        <div className="mt-5 grid gap-4 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-200 p-4">
            <h2 className="text-sm font-semibold text-slate-900">What Is Stored</h2>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
              <li>Run search phrase, timestamp, status, and data label (REAL or TEST)</li>
              <li>Confirmed post URLs, optional author/date/snippet, access_method, date_source</li>
              <li>Commenter name, canonical profile URL, supplied headline/organisation/location</li>
              <li>Comment snippet truncated to 300 characters max</li>
              <li>AI indicator labels, score breakdown, explanation, confidence, model/provider</li>
            </ul>
          </div>
          <div className="rounded-lg border border-slate-200 p-4">
            <h2 className="text-sm font-semibold text-slate-900">What Is Never Stored or Logged</h2>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
              <li>No emails, phone numbers, or contact details (scrubbed on import)</li>
              <li>No LinkedIn cookies, session tokens, or automated requests to linkedin.com</li>
              <li>No personal data written to application logs (only prompt hashes and counts)</li>
              <li>No inferred or guessed roles, organisations, or locations</li>
            </ul>
          </div>
        </div>
      </section>

      <section className="rounded-xl border border-red-200 bg-white p-6 shadow-sm">
        <h2 className="text-lg font-semibold text-red-900">Purge Stored Data</h2>
        <p className="mt-1 text-sm text-slate-600">
          Delete a single run or wipe all stored runs, posts, commenters, and analysis rows from
          the SQLite database. You can also run <code>python -m app.cli purge --all</code>.
        </p>

        {error && (
          <div
            role="alert"
            className="mt-4 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
          >
            {error}
          </div>
        )}
        {message && (
          <div className="mt-4 rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
            {message}
          </div>
        )}

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <select
            value={selectedRunId}
            onChange={(e) => setSelectedRunId(e.target.value)}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Select a run to purge...</option>
            {runs.map((r) => (
              <option key={r.id} value={r.id}>
                {r.phrase} ({r.id} - {r.data_label})
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={busy || !selectedRunId}
            onClick={handlePurgeRun}
            className="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
          >
            Purge Selected Run
          </button>
          <button
            type="button"
            disabled={busy || runs.length === 0}
            onClick={handlePurgeAll}
            className="rounded-md border border-red-400 bg-red-50 px-4 py-2 text-sm font-medium text-red-900 hover:bg-red-100 disabled:opacity-50"
          >
            Purge All Runs ({runs.length})
          </button>
        </div>
      </section>
    </div>
  );
}

export default function PrivacyPage() {
  return (
    <Suspense fallback={<div className="text-sm text-slate-500">Loading privacy settings...</div>}>
      <PrivacyContent />
    </Suspense>
  );
}
