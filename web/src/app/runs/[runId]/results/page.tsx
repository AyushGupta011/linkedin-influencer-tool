"use client";

import { useParams } from "next/navigation";
import { Fragment, useEffect, useMemo, useState } from "react";
import { RunShell } from "@/components/RunShell";
import {
  AnalyzedCommenter,
  ApiError,
  apiFetch,
  RunDetailResponse,
  RunRecord,
} from "@/lib/api";

type SortField = "rank" | "score" | "confidence" | "posts" | "baseline";

export default function ResultsPage() {
  const { runId } = useParams<{ runId: string }>();
  const [run, setRun] = useState<RunRecord | null>(null);
  const [results, setResults] = useState<AnalyzedCommenter[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [indicatorFilter, setIndicatorFilter] = useState("all");
  const [sufficiencyFilter, setSufficiencyFilter] = useState("all");
  const [minScore, setMinScore] = useState(0);
  const [sortBy, setSortBy] = useState<SortField>("rank");
  const [sortAsc, setSortAsc] = useState(true);
  const [expandedId, setExpandedId] = useState<number | null>(null);

  useEffect(() => {
    async function load() {
      setError(null);
      try {
        const [detail, res] = await Promise.all([
          apiFetch<RunDetailResponse>(`/api/runs/${runId}`),
          apiFetch<AnalyzedCommenter[]>(`/api/runs/${runId}/results`),
        ]);
        setRun(detail.run);
        setResults(res);
      } catch (err) {
        setError(err instanceof ApiError ? err.detail : "Failed to load results.");
      }
    }
    load();
  }, [runId]);

  const availableIndicators = useMemo(() => {
    const set = new Set<string>();
    for (const r of results) {
      for (const ind of r.indicators) {
        set.add(ind.indicator);
      }
    }
    return Array.from(set).sort();
  }, [results]);

  const filteredAndSorted = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = results.filter((r) => {
      if (r.relevance_score < minScore) return false;
      if (sufficiencyFilter !== "all" && r.data_sufficiency !== sufficiencyFilter) return false;
      if (
        indicatorFilter !== "all" &&
        !r.indicators.some((ind) => ind.indicator === indicatorFilter)
      ) {
        return false;
      }
      if (q) {
        const hay = [
          r.name,
          r.current_role || "",
          r.organisation || "",
          r.location || "",
          r.explanation,
        ]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const dir = sortAsc ? 1 : -1;
    return [...filtered].sort((a, b) => {
      switch (sortBy) {
        case "rank":
          return (a.rank - b.rank) * dir;
        case "score":
          return (a.relevance_score - b.relevance_score) * dir;
        case "confidence":
          return (a.confidence - b.confidence) * dir;
        case "posts":
          return (a.posts.length - b.posts.length) * dir;
        case "baseline":
          return (
            (a.score_breakdown.keyword_baseline_score -
              b.score_breakdown.keyword_baseline_score) *
            dir
          );
      }
    });
  }, [results, query, indicatorFilter, sufficiencyFilter, minScore, sortBy, sortAsc]);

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

        <section className="grid gap-4 sm:grid-cols-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs font-medium text-slate-500">Total Ranked</div>
            <div className="mt-1 text-2xl font-bold text-slate-900">{results.length}</div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs font-medium text-slate-500">Showing</div>
            <div className="mt-1 text-2xl font-bold text-indigo-700">
              {filteredAndSorted.length}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs font-medium text-slate-500">High Relevance (70+)</div>
            <div className="mt-1 text-2xl font-bold text-emerald-700">
              {results.filter((r) => r.relevance_score >= 70).length}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs font-medium text-slate-500">Multi-Post Commenters</div>
            <div className="mt-1 text-2xl font-bold text-slate-900">
              {results.filter((r) => r.posts.length > 1).length}
            </div>
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter name, role, org, location..."
              className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={indicatorFilter}
              onChange={(e) => setIndicatorFilter(e.target.value)}
              className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="all">All indicators</option>
              {availableIndicators.map((ind) => (
                <option key={ind} value={ind}>
                  {ind}
                </option>
              ))}
            </select>
            <select
              value={sufficiencyFilter}
              onChange={(e) => setSufficiencyFilter(e.target.value)}
              className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="all">All data sufficiency</option>
              <option value="sufficient">sufficient</option>
              <option value="thin">thin</option>
              <option value="insufficient">insufficient</option>
            </select>
            <div className="flex items-center gap-2">
              <label className="text-xs font-medium text-slate-600">Min Score:</label>
              <input
                type="number"
                min={0}
                max={100}
                value={minScore}
                onChange={(e) => setMinScore(Number(e.target.value) || 0)}
                className="w-20 rounded-md border border-slate-300 px-2 py-1.5 text-sm"
              />
            </div>
            <div className="flex items-center gap-2">
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as SortField)}
                className="flex-1 rounded-md border border-slate-300 px-2.5 py-2 text-sm"
              >
                <option value="rank">Sort: Rank</option>
                <option value="score">Sort: Relevance Score</option>
                <option value="confidence">Sort: Confidence</option>
                <option value="posts">Sort: Posts Count</option>
                <option value="baseline">Sort: Keyword Baseline</option>
              </select>
              <button
                type="button"
                onClick={() => setSortAsc((prev) => !prev)}
                className="rounded-md border border-slate-300 px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                {sortAsc ? "Asc" : "Desc"}
              </button>
            </div>
          </div>
        </section>

        <section className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          {filteredAndSorted.length === 0 ? (
            <p className="p-6 text-sm text-slate-500">
              No ranked results match the current filters (or analysis has not been run yet).
            </p>
          ) : (
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-medium uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-3">Rank</th>
                  <th className="px-3 py-3">Person</th>
                  <th className="px-3 py-3">Role / Org / Location</th>
                  <th className="px-3 py-3">Indicators</th>
                  <th className="px-3 py-3">Score</th>
                  <th className="px-3 py-3">Confidence</th>
                  <th className="px-3 py-3">Posts</th>
                  <th className="px-3 py-3">Explanation</th>
                  <th className="px-3 py-3 text-right">Breakdown</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 align-top">
                {filteredAndSorted.map((item) => {
                  const isOpen = expandedId === item.commenter_id;
                  return (
                    <Fragment key={item.commenter_id}>
                      <tr className="hover:bg-slate-50/70">
                        <td className="px-3 py-3 font-semibold text-slate-900">#{item.rank}</td>
                        <td className="px-3 py-3">
                          <div className="font-medium text-slate-900">{item.name}</div>
                          <a
                            href={item.profile_url}
                            target="_blank"
                            rel="noreferrer"
                            className="break-all text-xs text-indigo-600 hover:underline"
                          >
                            {item.profile_url}
                          </a>
                        </td>
                        <td className="px-3 py-3 text-xs text-slate-700">
                          <div>
                            <span className="text-slate-400">Role:</span>{" "}
                            {item.current_role || "not available"}
                          </div>
                          <div>
                            <span className="text-slate-400">Org:</span>{" "}
                            {item.organisation || "not available"}
                          </div>
                          <div>
                            <span className="text-slate-400">Loc:</span>{" "}
                            {item.location || "not available"}
                          </div>
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex flex-wrap gap-1">
                            {item.indicators.map((ind, i) => (
                              <span
                                key={`${ind.indicator}-${i}`}
                                title={ind.evidence_quote}
                                className="rounded bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-800"
                              >
                                {ind.indicator}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td className="px-3 py-3">
                          <span
                            className={`inline-flex items-center rounded-md px-2 py-0.5 text-sm font-bold ${
                              item.relevance_score >= 70
                                ? "bg-emerald-100 text-emerald-900"
                                : item.relevance_score >= 45
                                  ? "bg-indigo-100 text-indigo-900"
                                  : "bg-slate-100 text-slate-700"
                            }`}
                          >
                            {item.relevance_score.toFixed(1)}
                          </span>
                          <div className="mt-1 text-xs text-slate-500">
                            base: {item.score_breakdown.keyword_baseline_score.toFixed(0)}
                          </div>
                        </td>
                        <td className="px-3 py-3 text-xs">
                          <div className="font-medium">
                            {(item.confidence * 100).toFixed(0)}%
                          </div>
                          <span
                            className={`mt-1 inline-block rounded px-1.5 py-0.5 text-[11px] font-medium ${
                              item.data_sufficiency === "sufficient"
                                ? "bg-emerald-100 text-emerald-800"
                                : "bg-amber-100 text-amber-900"
                            }`}
                          >
                            {item.data_sufficiency}
                          </span>
                        </td>
                        <td className="px-3 py-3 text-xs font-medium text-slate-700">
                          {item.posts.length} / 5
                        </td>
                        <td className="max-w-xs px-3 py-3 text-xs text-slate-700">
                          {item.explanation}
                        </td>
                        <td className="px-3 py-3 text-right">
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedId(isOpen ? null : item.commenter_id)
                            }
                            className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                          >
                            {isOpen ? "Hide" : "Details"}
                          </button>
                        </td>
                      </tr>
                      {isOpen && (
                        <tr className="bg-slate-50">
                          <td colSpan={9} className="px-4 py-4">
                            <div className="grid gap-4 lg:grid-cols-2">
                              <div>
                                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-600">
                                  Score Breakdown
                                </h4>
                                <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-slate-700">
                                  <dt>Embedding Similarity (w={item.score_breakdown.weights.embedding_similarity})</dt>
                                  <dd className="font-mono font-medium">
                                    {item.score_breakdown.embedding_similarity}
                                  </dd>
                                  <dt>LLM Classification (w={item.score_breakdown.weights.llm_classification})</dt>
                                  <dd className="font-mono font-medium">
                                    {item.score_breakdown.llm_classification_score}
                                  </dd>
                                  <dt>Engagement Context (w={item.score_breakdown.weights.engagement_context})</dt>
                                  <dd className="font-mono font-medium">
                                    {item.score_breakdown.engagement_context_score}
                                  </dd>
                                  <dt>Substantive Comments</dt>
                                  <dd className="font-mono">
                                    {item.score_breakdown.substantive_comment_count}
                                  </dd>
                                  <dt>School Expertise in Comment</dt>
                                  <dd className="font-mono">
                                    {item.score_breakdown.shows_school_expertise ? "yes" : "no"}
                                  </dd>
                                  <dt>Keyword Baseline</dt>
                                  <dd className="font-mono">
                                    {item.score_breakdown.keyword_baseline_score}
                                  </dd>
                                  <dt>Provider / Model</dt>
                                  <dd className="font-mono">
                                    {item.provider_name} / {item.model_name} (
                                    {item.model_version || "n/a"})
                                  </dd>
                                  <dt>Access / Label</dt>
                                  <dd className="font-mono">
                                    {item.access_method} / {item.data_label}
                                  </dd>
                                </dl>

                                <h4 className="mt-3 text-xs font-semibold uppercase tracking-wider text-slate-600">
                                  Indicator Evidence Quotes
                                </h4>
                                <ul className="mt-1 space-y-1 text-xs text-slate-700">
                                  {item.indicators.map((ind, idx) => (
                                    <li key={idx}>
                                      <strong>{ind.indicator}:</strong> &ldquo;{ind.evidence_quote}&rdquo;
                                    </li>
                                  ))}
                                </ul>
                              </div>

                              <div>
                                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-600">
                                  Post Traceability ({item.posts.length})
                                </h4>
                                <div className="mt-2 space-y-2">
                                  {item.posts.map((p, idx) => (
                                    <div
                                      key={idx}
                                      className="rounded border border-slate-200 bg-white p-2.5 text-xs"
                                    >
                                      <div className="flex flex-wrap justify-between gap-2">
                                        <a
                                          href={p.post_url}
                                          target="_blank"
                                          rel="noreferrer"
                                          className="break-all font-medium text-indigo-600 hover:underline"
                                        >
                                          {p.post_url}
                                        </a>
                                        <span className="text-slate-500">
                                          {p.post_author || "not available"} &middot;{" "}
                                          {p.post_date || "not available"}
                                        </span>
                                      </div>
                                      <p className="mt-1 text-slate-700">
                                        &ldquo;{p.comment_snippet}&rdquo;
                                      </p>
                                    </div>
                                  ))}
                                </div>
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          )}
        </section>
      </div>
    </RunShell>
  );
}
