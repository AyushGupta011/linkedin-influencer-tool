"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { RunShell } from "@/components/RunShell";
import {
  ApiError,
  apiFetch,
  PostRecord,
  RunDetailResponse,
  RunRecord,
} from "@/lib/api";

interface EditablePost extends PostRecord {
  selected: boolean;
}

export default function PostsPage() {
  const { runId } = useParams<{ runId: string }>();
  const router = useRouter();

  const [run, setRun] = useState<RunRecord | null>(null);
  const [posts, setPosts] = useState<EditablePost[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Manual entry form
  const [manualUrl, setManualUrl] = useState("");
  const [manualAuthor, setManualAuthor] = useState("");
  const [manualDate, setManualDate] = useState("");
  const [manualExpected, setManualExpected] = useState("");
  const [manualSnippet, setManualSnippet] = useState("");

  async function loadRun() {
    setError(null);
    try {
      const detail = await apiFetch<RunDetailResponse>(`/api/runs/${runId}`);
      setRun(detail.run);
      const anyConfirmed = detail.posts.some((p) => p.confirmed);
      setPosts(
        detail.posts.map((p, idx) => ({
          ...p,
          selected: anyConfirmed ? p.confirmed : idx < 5,
        }))
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load run.");
    }
  }

  useEffect(() => {
    loadRun();
  }, [runId]);

  async function handleSearchApi() {
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const updated = await apiFetch<PostRecord[]>(`/api/runs/${runId}/posts/search`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ limit: 10 }),
      });
      setPosts(
        updated.map((p, idx) => ({
          ...p,
          selected: p.confirmed || idx < 5,
        }))
      );
      setNotice(`Loaded ${updated.length} candidate posts.`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        setError(`Rate limit (429): ${err.detail}. You can paste post URLs manually below.`);
      } else {
        setError(err instanceof ApiError ? err.detail : "Search API request failed.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleAddManual(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const updated = await apiFetch<PostRecord[]>(`/api/runs/${runId}/posts/manual`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          posts: [
            {
              url: manualUrl,
              author: manualAuthor || null,
              post_date: manualDate || null,
              snippet: manualSnippet || null,
              expected_comment_count: manualExpected ? Number(manualExpected) : null,
            },
          ],
        }),
      });
      setManualUrl("");
      setManualAuthor("");
      setManualDate("");
      setManualExpected("");
      setManualSnippet("");
      setPosts((prev) => {
        const selectedUrls = new Set(prev.filter((p) => p.selected).map((p) => p.url));
        selectedUrls.add(updated[updated.length - 1]?.url);
        return updated.map((p) => ({ ...p, selected: p.confirmed || selectedUrls.has(p.url) }));
      });
      setNotice("Added manual post candidate.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to add manual post.");
    } finally {
      setBusy(false);
    }
  }

  function updateField(idx: number, field: keyof EditablePost, value: string | boolean | number | null) {
    setPosts((prev) =>
      prev.map((p, i) => (i === idx ? { ...p, [field]: value } : p))
    );
  }

  async function handleConfirmFive() {
    setError(null);
    setNotice(null);
    const selected = posts.filter((p) => p.selected);
    if (selected.length !== 5) {
      setError(`Select exactly 5 posts before continuing (currently selected: ${selected.length}).`);
      return;
    }
    setBusy(true);
    try {
      await apiFetch<PostRecord[]>(`/api/runs/${runId}/posts/confirm`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          posts: selected.map((p) => ({
            url: p.url,
            author: p.author || null,
            post_date: p.post_date || null,
            date_source: p.date_source,
            access_method: p.access_method,
            snippet: p.snippet || null,
            expected_comment_count:
              p.expected_comment_count !== null && p.expected_comment_count !== undefined
                ? Number(p.expected_comment_count)
                : null,
            retrieved_at: p.retrieved_at,
          })),
        }),
      });
      router.push(`/runs/${runId}/commenters`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to confirm 5 posts.");
    } finally {
      setBusy(false);
    }
  }

  const selectedCount = posts.filter((p) => p.selected).length;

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
              <h2 className="text-lg font-semibold text-slate-900">
                1. Discover Candidate Posts
              </h2>
              <p className="text-sm text-slate-600">
                Use the configured search API (<code>site:linkedin.com/posts</code>) or paste post
                URLs manually. Missing author or date fields stay null until you fill them in.
              </p>
            </div>
            {run?.data_label !== "TEST" && (
              <button
                type="button"
                disabled={busy}
                onClick={handleSearchApi}
                className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                {busy ? "Searching..." : "Search via API"}
              </button>
            )}
          </div>

          <form onSubmit={handleAddManual} className="mt-5 grid gap-3 border-t border-slate-100 pt-4 sm:grid-cols-2 lg:grid-cols-6">
            <input
              type="url"
              required
              value={manualUrl}
              onChange={(e) => setManualUrl(e.target.value)}
              placeholder={
                run?.data_label === "TEST"
                  ? "https://example.invalid/posts/test-post-6"
                  : "https://www.linkedin.com/posts/..."
              }
              className="rounded-md border border-slate-300 px-3 py-2 text-sm lg:col-span-2"
            />
            <input
              type="text"
              value={manualAuthor}
              onChange={(e) => setManualAuthor(e.target.value)}
              placeholder="Author (optional)"
              className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="text"
              value={manualDate}
              onChange={(e) => setManualDate(e.target.value)}
              placeholder="Date YYYY-MM-DD"
              className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="number"
              min={0}
              value={manualExpected}
              onChange={(e) => setManualExpected(e.target.value)}
              placeholder="Visible comments"
              className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={busy}
              className="rounded-md bg-slate-800 px-4 py-2 text-sm font-medium text-white hover:bg-slate-900 disabled:opacity-50"
            >
              Add Manual Post
            </button>
            <input
              type="text"
              value={manualSnippet}
              onChange={(e) => setManualSnippet(e.target.value)}
              placeholder="Post snippet / topic summary (optional)"
              className="rounded-md border border-slate-300 px-3 py-2 text-sm sm:col-span-2 lg:col-span-6"
            />
          </form>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-slate-900">
                2. Edit &amp; Confirm Exactly 5 Posts
              </h2>
              <p className="text-sm text-slate-600">
                Selected: <strong>{selectedCount} / 5</strong>. Enter visible comment counts to track
                import completeness later.
              </p>
            </div>
            <button
              type="button"
              disabled={busy || selectedCount !== 5}
              onClick={handleConfirmFive}
              className="rounded-md bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              Confirm 5 Posts &amp; Continue
            </button>
          </div>

          {posts.length === 0 ? (
            <p className="mt-4 text-sm text-slate-500">
              No candidate posts yet. Run Search via API or add 5 post URLs manually above.
            </p>
          ) : (
            <div className="mt-4 space-y-3">
              {posts.map((post, idx) => (
                <div
                  key={post.url}
                  className={`rounded-lg border p-4 ${
                    post.selected ? "border-indigo-300 bg-indigo-50/40" : "border-slate-200"
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <label className="flex items-center gap-2 text-sm font-medium text-slate-900">
                      <input
                        type="checkbox"
                        checked={post.selected}
                        onChange={(e) => updateField(idx, "selected", e.target.checked)}
                        className="h-4 w-4 rounded border-slate-300"
                      />
                      <a
                        href={post.url}
                        target="_blank"
                        rel="noreferrer"
                        className="break-all text-indigo-700 hover:underline"
                      >
                        {post.url}
                      </a>
                    </label>
                    <div className="flex flex-wrap gap-2 text-xs">
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-slate-700">
                        access: {post.access_method}
                      </span>
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-slate-700">
                        date_source: {post.date_source}
                      </span>
                      {post.confirmed && (
                        <span className="rounded bg-emerald-100 px-2 py-0.5 font-semibold text-emerald-800">
                          confirmed
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="mt-3 grid gap-3 sm:grid-cols-3">
                    <div>
                      <label className="block text-xs font-medium text-slate-500">
                        Author (null if not supplied)
                      </label>
                      <input
                        type="text"
                        value={post.author ?? ""}
                        placeholder="not available"
                        onChange={(e) => updateField(idx, "author", e.target.value || null)}
                        className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-500">
                        Post Date
                      </label>
                      <input
                        type="text"
                        value={post.post_date ?? ""}
                        placeholder="not available"
                        onChange={(e) => updateField(idx, "post_date", e.target.value || null)}
                        className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-500">
                        Visible Comment Count
                      </label>
                      <input
                        type="number"
                        min={0}
                        value={post.expected_comment_count ?? ""}
                        placeholder="optional"
                        onChange={(e) =>
                          updateField(
                            idx,
                            "expected_comment_count",
                            e.target.value === "" ? null : Number(e.target.value)
                          )
                        }
                        className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                  </div>

                  <div className="mt-2">
                    <label className="block text-xs font-medium text-slate-500">Snippet</label>
                    <input
                      type="text"
                      value={post.snippet ?? ""}
                      placeholder="not available"
                      onChange={(e) => updateField(idx, "snippet", e.target.value || null)}
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </RunShell>
  );
}
