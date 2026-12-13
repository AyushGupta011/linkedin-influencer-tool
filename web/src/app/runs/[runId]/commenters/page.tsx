"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { RunShell } from "@/components/RunShell";
import {
  API_BASE,
  ApiError,
  apiFetch,
  CommenterImportResponse,
  CoverageReport,
  RunDetailResponse,
  RunRecord,
} from "@/lib/api";

export default function CommentersPage() {
  const { runId } = useParams<{ runId: string }>();
  const [run, setRun] = useState<RunRecord | null>(null);
  const [coverage, setCoverage] = useState<CoverageReport | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function loadData() {
    setError(null);
    try {
      const [detail, comm] = await Promise.all([
        apiFetch<RunDetailResponse>(`/api/runs/${runId}`),
        apiFetch<CommenterImportResponse>(`/api/runs/${runId}/commenters`),
      ]);
      setRun(detail.run);
      setCoverage(comm.coverage);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load commenter data.");
    }
  }

  useEffect(() => {
    loadData();
  }, [runId]);

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) {
      setError("Choose a CSV file first.");
      return;
    }
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const res = await fetch(`${API_BASE}/api/runs/${runId}/commenters/upload`, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new ApiError(res.status, body.detail || `HTTP ${res.status}`);
      }
      const data = (await res.json()) as CommenterImportResponse;
      setCoverage(data.coverage);
      setNotice(
        `Imported ${data.coverage.accepted_rows} rows into ${data.coverage.unique_commenters} unique commenters.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "CSV upload failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReloadTestDataset() {
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      await apiFetch(`/api/runs/${runId}/load-test-dataset`, { method: "POST" });
      await loadData();
      setNotice("Reloaded labelled test dataset.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load test dataset.");
    } finally {
      setBusy(false);
    }
  }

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
        {notice && (
          <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
            {notice}
          </div>
        )}

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-lg font-semibold text-slate-900">Import Commenters CSV</h2>
              <p className="text-sm text-slate-600">
                Export commenters manually and upload them using the 7-column template. Rows are
                validated, deduplicated by canonical profile URL, and linked back to each post.
              </p>
            </div>
            <a
              href={`${API_BASE}/api/templates/comments.csv`}
              className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Download CSV Template
            </a>
          </div>

          <form onSubmit={handleUpload} className="mt-4 flex flex-wrap items-center gap-3">
            <input
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="text-sm text-slate-700"
            />
            <button
              type="submit"
              disabled={busy}
              className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {busy ? "Uploading..." : "Upload & Validate CSV"}
            </button>
            {run?.data_label === "TEST" && (
              <button
                type="button"
                disabled={busy}
                onClick={handleReloadTestDataset}
                className="rounded-md border border-amber-400 bg-amber-50 px-4 py-2 text-sm font-medium text-amber-900 hover:bg-amber-100"
              >
                Reload Test Comments
              </button>
            )}
            <Link
              href={`/runs/${runId}/analyze`}
              className="ml-auto rounded-md bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700"
            >
              Proceed to Analysis
            </Link>
          </form>
        </section>

        {coverage && (
          <>
            <section className="grid gap-4 sm:grid-cols-4">
              <div className="rounded-lg border border-slate-200 bg-white p-4">
                <div className="text-xs text-slate-500">Rows Read</div>
                <div className="mt-1 text-2xl font-semibold">{coverage.total_rows_read}</div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-4">
                <div className="text-xs text-slate-500">Accepted Rows</div>
                <div className="mt-1 text-2xl font-semibold text-emerald-700">
                  {coverage.accepted_rows}
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-4">
                <div className="text-xs text-slate-500">Unique Commenters</div>
                <div className="mt-1 text-2xl font-semibold text-indigo-700">
                  {coverage.unique_commenters}
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-4">
                <div className="text-xs text-slate-500">Rejected Rows</div>
                <div className="mt-1 text-2xl font-semibold text-red-700">
                  {coverage.rejected_rows.length}
                </div>
              </div>
            </section>

            <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h3 className="text-base font-semibold text-slate-900">
                Per-Post Coverage Check
              </h3>
              <p className="text-sm text-slate-600">
                Compares imported unique commenters per post against the visible comment counts you
                entered.
              </p>

              <div className="mt-4 overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-sm">
                  <thead className="bg-slate-50 text-left text-xs font-medium uppercase text-slate-500">
                    <tr>
                      <th className="px-3 py-2">Post URL</th>
                      <th className="px-3 py-2">Author</th>
                      <th className="px-3 py-2">Expected</th>
                      <th className="px-3 py-2">Imported</th>
                      <th className="px-3 py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {coverage.per_post.map((p) => (
                      <tr key={p.post_url}>
                        <td className="px-3 py-2 font-mono text-xs text-slate-700">
                          {p.post_url}
                        </td>
                        <td className="px-3 py-2 text-slate-700">
                          {p.post_author || "not available"}
                        </td>
                        <td className="px-3 py-2">
                          {p.expected_comment_count ?? "not entered"}
                        </td>
                        <td className="px-3 py-2 font-medium">{p.imported_comment_count}</td>
                        <td className="px-3 py-2">
                          {p.has_gap ? (
                            <span className="rounded bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-900">
                              GAP: {p.note}
                            </span>
                          ) : (
                            <span className="rounded bg-emerald-100 px-2 py-0.5 text-xs font-semibold text-emerald-900">
                              {p.note}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {coverage.rejected_rows.length > 0 && (
              <section className="rounded-xl border border-red-200 bg-white p-6 shadow-sm">
                <h3 className="text-base font-semibold text-red-900">Rejected Rows</h3>
                <div className="mt-3 overflow-x-auto">
                  <table className="min-w-full divide-y divide-red-100 text-sm">
                    <thead className="bg-red-50 text-left text-xs font-medium uppercase text-red-700">
                      <tr>
                        <th className="px-3 py-2">CSV Row</th>
                        <th className="px-3 py-2">Identifier</th>
                        <th className="px-3 py-2">Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-red-100">
                      {coverage.rejected_rows.map((r, i) => (
                        <tr key={`${r.row_number}-${i}`}>
                          <td className="px-3 py-2 font-mono text-xs">{r.row_number}</td>
                          <td className="px-3 py-2 font-mono text-xs">{r.raw_identifier}</td>
                          <td className="px-3 py-2 text-red-800">{r.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </RunShell>
  );
}
