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
  CommenterRecord,
  CoverageReport,
  PostRecord,
  RunDetailResponse,
  RunRecord,
} from "@/lib/api";

interface EnrichCommentersResponse {
  commenters: CommenterRecord[];
  provider_used?: string;
  queried_count: number;
  enriched_count: number;
  skipped_count: number;
}

type InputMode = "linkedin_copy" | "upload" | "paste" | "inline";

interface InlineRowDraft {
  post_url: string;
  name: string;
  profile_url: string;
  headline: string;
  organisation: string;
  location: string;
  comment_text: string;
}

export default function CommentersPage() {
  const { runId } = useParams<{ runId: string }>();
  const [run, setRun] = useState<RunRecord | null>(null);
  const [confirmedPosts, setConfirmedPosts] = useState<PostRecord[]>([]);
  const [commenters, setCommenters] = useState<CommenterRecord[]>([]);
  const [coverage, setCoverage] = useState<CoverageReport | null>(null);

  const [mode, setMode] = useState<InputMode>("linkedin_copy");
  const [selectedPostUrl, setSelectedPostUrl] = useState("");
  const [linkedinCopyText, setLinkedinCopyText] = useState("");
  const [mergeExisting, setMergeExisting] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [pastedText, setPastedText] = useState("");
  const [inlineRows, setInlineRows] = useState<InlineRowDraft[]>([]);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  function emptyDraft(defaultPostUrl = ""): InlineRowDraft {
    return {
      post_url: defaultPostUrl,
      name: "",
      profile_url: "",
      headline: "",
      organisation: "",
      location: "",
      comment_text: "",
    };
  }

  async function loadData() {
    setError(null);
    try {
      const [detail, comm] = await Promise.all([
        apiFetch<RunDetailResponse>(`/api/runs/${runId}`),
        apiFetch<CommenterImportResponse>(`/api/runs/${runId}/commenters`),
      ]);
      setRun(detail.run);
      const confirmed = detail.posts.filter((p) => p.confirmed);
      setConfirmedPosts(confirmed);
      setSelectedPostUrl((prev) => prev || confirmed[0]?.url || "");
      setCommenters(comm.commenters);
      setCoverage(comm.coverage);
      setInlineRows((prev) =>
        prev.length > 0 ? prev : [emptyDraft(confirmed[0]?.url || "")]
      );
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

  function handleRichPaste(e: React.ClipboardEvent<HTMLTextAreaElement>) {
    const html = e.clipboardData.getData("text/html");
    if (!html || !html.toLowerCase().includes("linkedin.com/in/")) {
      return; // fall back to normal plain-text paste
    }
    e.preventDefault();
    const doc = new DOMParser().parseFromString(html, "text/html");
    doc.querySelectorAll("a[href]").forEach((a) => {
      const href = a.getAttribute("href") || "";
      const text = (a.textContent || "").replace(/\s+/g, " ").trim();
      if (href && text) {
        a.replaceWith(doc.createTextNode(`\n[${text}](${href})\n`));
      }
    });
    doc.querySelectorAll("br, p, div, li").forEach((el) => {
      el.appendChild(doc.createTextNode("\n"));
    });
    const converted = (doc.body.textContent || "")
      .replace(/\n{2,}/g, "\n")
      .trim();
    setLinkedinCopyText(converted);
  }

  async function handleLinkedInCopySubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedPostUrl) {
      setError("Select which confirmed post these comments came from.");
      return;
    }
    if (!linkedinCopyText.trim()) {
      setError("Paste copied LinkedIn comments first.");
      return;
    }
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const data = await apiFetch<CommenterImportResponse>(
        `/api/runs/${runId}/commenters/paste`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            post_url: selectedPostUrl,
            raw_text: linkedinCopyText,
            append: mergeExisting,
          }),
        }
      );
      setCoverage(data.coverage);
      setLinkedinCopyText("");
      setNotice(
        `Extracted and saved commenters. Total unique commenters in run: ${data.coverage.unique_commenters}.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to parse LinkedIn comments.");
    } finally {
      setBusy(false);
    }
  }

  async function handlePasteSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!pastedText.trim()) {
      setError("Paste spreadsheet or CSV rows first.");
      return;
    }
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const data = await apiFetch<CommenterImportResponse>(
        `/api/runs/${runId}/commenters/paste`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ raw_text: pastedText }),
        }
      );
      setCoverage(data.coverage);
      setNotice(
        `Imported ${data.coverage.accepted_rows} pasted rows into ${data.coverage.unique_commenters} unique commenters.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Pasted import failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleInlineSubmit(e: React.FormEvent) {
    e.preventDefault();
    const nonEmpty = inlineRows.filter((r) => r.name.trim() || r.profile_url.trim());
    if (nonEmpty.length === 0) {
      setError("Enter at least one commenter row.");
      return;
    }
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const data = await apiFetch<CommenterImportResponse>(
        `/api/runs/${runId}/commenters/paste`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            rows: nonEmpty.map((r) => ({
              post_url: r.post_url,
              name: r.name,
              profile_url: r.profile_url,
              headline: r.headline || null,
              organisation: r.organisation || null,
              location: r.location || null,
              comment_text: r.comment_text,
            })),
          }),
        }
      );
      setCoverage(data.coverage);
      setNotice(
        `Imported ${data.coverage.accepted_rows} inline rows into ${data.coverage.unique_commenters} unique commenters.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Inline import failed.");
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

  async function handleEnrichViaSearch() {
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const data = await apiFetch<EnrichCommentersResponse>(
        `/api/runs/${runId}/commenters/enrich`,
        { method: "POST" }
      );
      setCommenters(data.commenters);
      const via = data.provider_used ? ` (${data.provider_used})` : "";
      setNotice(
        `Search API lookup${via} finished: queried ${data.queried_count} profile(s), enriched ${data.enriched_count}, skipped ${data.skipped_count} already complete.`
      );
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        setError(`Search API rate limit (429): ${err.detail}`);
      } else {
        setError(err instanceof ApiError ? err.detail : "Search API enrichment failed.");
      }
    } finally {
      setBusy(false);
    }
  }

  function updateInlineRow(idx: number, field: keyof InlineRowDraft, value: string) {
    setInlineRows((prev) =>
      prev.map((row, i) => (i === idx ? { ...row, [field]: value } : row))
    );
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
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2 className="text-lg font-semibold text-slate-900">Import Commenters</h2>
              <p className="text-sm text-slate-600">
                Because LinkedIn cannot be scraped from code, download a template pre-filled with
                your 5 confirmed posts, upload a CSV, paste rows from Excel/Sheets, or add rows
                inline.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {confirmedPosts.length === 5 && (
                <a
                  href={`${API_BASE}/api/runs/${runId}/commenters/template.csv`}
                  className="rounded-md border border-indigo-300 bg-indigo-50 px-3 py-2 text-sm font-medium text-indigo-800 hover:bg-indigo-100"
                >
                  Download Pre-filled Template (5 Posts)
                </a>
              )}
              <a
                href={`${API_BASE}/api/templates/comments.csv`}
                className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Blank CSV Template
              </a>
            </div>
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2 border-b border-slate-200 pb-3">
            <button
              type="button"
              onClick={() => setMode("linkedin_copy")}
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                mode === "linkedin_copy"
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Paste Copied LinkedIn Comments
            </button>
            <button
              type="button"
              onClick={() => setMode("upload")}
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                mode === "upload"
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Upload CSV File
            </button>
            <button
              type="button"
              onClick={() => setMode("paste")}
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                mode === "paste"
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Paste from Excel / Sheets
            </button>
            <button
              type="button"
              onClick={() => setMode("inline")}
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                mode === "inline"
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Add Rows Inline
            </button>

            <div className="ml-auto flex flex-wrap items-center gap-2">
              {run?.data_label === "REAL" && commenters.length > 0 && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleEnrichViaSearch}
                  title="Uses 1 search credit per commenter missing role, organisation, or location"
                  className="rounded-md border border-indigo-300 bg-indigo-50 px-3 py-1.5 text-sm font-medium text-indigo-800 hover:bg-indigo-100 disabled:opacity-50"
                >
                  {busy ? "Enriching..." : "Enrich Missing Fields via Search API"}
                </button>
              )}
              {run?.data_label === "TEST" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleReloadTestDataset}
                  className="rounded-md border border-amber-400 bg-amber-50 px-3 py-1.5 text-sm font-medium text-amber-900 hover:bg-amber-100"
                >
                  Reload Test Comments
                </button>
              )}
              <Link
                href={`/runs/${runId}/analyze`}
                className="rounded-md bg-emerald-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-emerald-700"
              >
                Proceed to Analysis
              </Link>
            </div>
          </div>

          {mode === "linkedin_copy" && (
            <form onSubmit={handleLinkedInCopySubmit} className="mt-4 space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-slate-600">
                    Which of your 5 confirmed posts did you copy these comments from?
                  </label>
                  <div className="mt-1 flex items-center gap-2">
                    <select
                      value={selectedPostUrl}
                      onChange={(e) => setSelectedPostUrl(e.target.value)}
                      className="min-w-0 flex-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                    >
                      {confirmedPosts.map((p, idx) => (
                        <option key={p.url} value={p.url}>
                          Post {idx + 1}: {p.author ? `${p.author} — ` : ""}
                          {p.url}
                        </option>
                      ))}
                    </select>
                    {selectedPostUrl && (
                      <a
                        href={selectedPostUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="shrink-0 rounded-md border border-indigo-300 bg-indigo-50 px-3 py-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
                      >
                        Open Post ↗
                      </a>
                    )}
                  </div>
                  {selectedPostUrl && (
                    <a
                      href={selectedPostUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-1 inline-block break-all font-mono text-[11px] text-indigo-600 hover:underline"
                    >
                      {selectedPostUrl}
                    </a>
                  )}
                </div>
                <label className="flex items-center gap-2 self-end pb-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={mergeExisting}
                    onChange={(e) => setMergeExisting(e.target.checked)}
                    className="h-4 w-4 rounded border-slate-300"
                  />
                  Merge with commenters already imported for other posts
                </label>
              </div>
              <p className="text-xs text-slate-600">
                Select and copy comments directly on the LinkedIn post page in your browser, then
                paste below. Profile links and headlines are preserved automatically from clipboard
                HTML or Markdown links.
              </p>
              <textarea
                rows={8}
                value={linkedinCopyText}
                onPaste={handleRichPaste}
                onChange={(e) => setLinkedinCopyText(e.target.value)}
                placeholder="Paste copied LinkedIn comments here..."
                className="w-full rounded-md border border-slate-300 p-3 font-mono text-xs focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="submit"
                disabled={busy}
                className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                {busy ? "Extracting..." : "Extract & Import Comments"}
              </button>
            </form>
          )}

          {mode === "upload" && (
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
            </form>
          )}

          {mode === "paste" && (
            <form onSubmit={handlePasteSubmit} className="mt-4 space-y-3">
              <p className="text-xs text-slate-600">
                Paste tab-separated rows copied from Excel/Google Sheets or comma-separated CSV
                with columns:{" "}
                <code>post_url, name, profile_url, headline, organisation, location, comment_text</code>{" "}
                (header row is optional).
              </p>
              <textarea
                rows={6}
                value={pastedText}
                onChange={(e) => setPastedText(e.target.value)}
                placeholder={
                  confirmedPosts[0]
                    ? `${confirmedPosts[0].url}\tJane Doe\thttps://www.linkedin.com/in/jane-doe\tK-12 Consultant\tEdBridge\tDelhi\tGreat point on school buying cycles.`
                    : "post_url\tname\tprofile_url\theadline\torganisation\tlocation\tcomment_text"
                }
                className="w-full rounded-md border border-slate-300 p-3 font-mono text-xs focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="submit"
                disabled={busy}
                className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                {busy ? "Importing..." : "Validate & Import Pasted Rows"}
              </button>
            </form>
          )}

          {mode === "inline" && (
            <form onSubmit={handleInlineSubmit} className="mt-4 space-y-3">
              <div className="space-y-3">
                {inlineRows.map((row, idx) => (
                  <div
                    key={idx}
                    className="grid gap-2 rounded-lg border border-slate-200 bg-slate-50/70 p-3 sm:grid-cols-2 lg:grid-cols-4"
                  >
                    <select
                      value={row.post_url}
                      onChange={(e) => updateInlineRow(idx, "post_url", e.target.value)}
                      className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs lg:col-span-2"
                    >
                      {confirmedPosts.map((p, pIdx) => (
                        <option key={p.url} value={p.url}>
                          Post {pIdx + 1}: {p.author || p.url}
                        </option>
                      ))}
                    </select>
                    <input
                      type="text"
                      required
                      value={row.name}
                      onChange={(e) => updateInlineRow(idx, "name", e.target.value)}
                      placeholder="Full Name *"
                      className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                    <input
                      type="url"
                      required
                      value={row.profile_url}
                      onChange={(e) => updateInlineRow(idx, "profile_url", e.target.value)}
                      placeholder={
                        run?.data_label === "TEST"
                          ? "https://example.invalid/in/test-person-01"
                          : "https://www.linkedin.com/in/username"
                      }
                      className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                    <input
                      type="text"
                      value={row.headline}
                      onChange={(e) => updateInlineRow(idx, "headline", e.target.value)}
                      placeholder="Headline / Role (optional)"
                      className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                    <input
                      type="text"
                      value={row.organisation}
                      onChange={(e) => updateInlineRow(idx, "organisation", e.target.value)}
                      placeholder="Organisation (optional)"
                      className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                    <input
                      type="text"
                      value={row.location}
                      onChange={(e) => updateInlineRow(idx, "location", e.target.value)}
                      placeholder="Location (optional)"
                      className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                    <div className="flex gap-2">
                      <input
                        type="text"
                        value={row.comment_text}
                        onChange={(e) => updateInlineRow(idx, "comment_text", e.target.value)}
                        placeholder="Comment snippet (max 300 chars)"
                        className="flex-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      />
                      {inlineRows.length > 1 && (
                        <button
                          type="button"
                          onClick={() =>
                            setInlineRows((prev) => prev.filter((_, i) => i !== idx))
                          }
                          className="rounded border border-red-200 px-2 py-1 text-xs text-red-700 hover:bg-red-50"
                        >
                          Remove
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
              <div className="flex flex-wrap gap-3">
                <button
                  type="button"
                  onClick={() =>
                    setInlineRows((prev) => [
                      ...prev,
                      emptyDraft(confirmedPosts[0]?.url || ""),
                    ])
                  }
                  className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                >
                  + Add Another Row
                </button>
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                >
                  {busy ? "Saving..." : "Validate & Import Inline Rows"}
                </button>
              </div>
            </form>
          )}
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
                        <td className="px-3 py-2 font-mono text-xs">
                          <a
                            href={p.post_url}
                            target="_blank"
                            rel="noreferrer"
                            className="break-all text-indigo-600 hover:underline"
                          >
                            {p.post_url}
                          </a>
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

            {commenters.length > 0 && (
              <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-base font-semibold text-slate-900">
                      Imported Commenters ({commenters.length})
                    </h3>
                    <p className="text-xs text-slate-600">
                      Missing fields stay <code>null</code> (&ldquo;not available&rdquo;) unless
                      supplied or enriched via Search API snippets.
                    </p>
                  </div>
                </div>
                <div className="mt-4 overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-200 text-sm">
                    <thead className="bg-slate-50 text-left text-xs font-medium uppercase text-slate-500">
                      <tr>
                        <th className="px-3 py-2">Name</th>
                        <th className="px-3 py-2">Role / Headline</th>
                        <th className="px-3 py-2">Organisation</th>
                        <th className="px-3 py-2">Location</th>
                        <th className="px-3 py-2">Posts</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {commenters.map((c) => (
                        <tr key={c.canonical_profile_url}>
                          <td className="px-3 py-2">
                            <div className="font-medium text-slate-900">{c.name}</div>
                            <a
                              href={c.profile_url}
                              target="_blank"
                              rel="noreferrer"
                              className="break-all font-mono text-[11px] text-indigo-600 hover:underline"
                            >
                              {c.profile_url}
                            </a>
                          </td>
                          <td className="px-3 py-2 text-xs text-slate-700">
                            {c.current_role || "not available"}
                          </td>
                          <td className="px-3 py-2 text-xs text-slate-700">
                            {c.organisation || "not available"}
                          </td>
                          <td className="px-3 py-2 text-xs text-slate-700">
                            {c.location || "not available"}
                          </td>
                          <td className="px-3 py-2 text-xs font-medium text-slate-700">
                            {c.posts.length}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}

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
