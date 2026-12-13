"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { RunRecord } from "@/lib/api";

interface RunShellProps {
  run: RunRecord | null;
  runId: string;
  children: React.ReactNode;
}

export function RunShell({ run, runId, children }: RunShellProps) {
  const pathname = usePathname();

  const tabs = [
    { num: "1", label: "Phrase", href: "/" },
    { num: "2", label: "Posts", href: `/runs/${runId}/posts` },
    { num: "3", label: "Commenters", href: `/runs/${runId}/commenters` },
    { num: "4", label: "Analyze", href: `/runs/${runId}/analyze` },
    { num: "5", label: "Results", href: `/runs/${runId}/results` },
    { num: "6", label: "Export", href: `/runs/${runId}/export` },
    { num: "7", label: "Privacy", href: `/privacy?runId=${encodeURIComponent(runId)}` },
  ];

  return (
    <div className="space-y-6">
      {run?.data_label === "TEST" && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950 shadow-sm"
        >
          <div className="flex items-center gap-2.5">
            <span className="rounded-md bg-amber-600 px-2 py-0.5 text-xs font-bold tracking-wide text-white">
              TEST DATA
            </span>
            <span>
              This run uses labelled synthetic profiles on <code>example.invalid</code>. Never mix
              with real rows.
            </span>
          </div>
          <span className="font-mono text-xs text-amber-800">run_id: {runId}</span>
        </div>
      )}

      {run && (
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Active Discovery Run
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <h1 className="text-xl font-bold text-slate-900">{run.phrase}</h1>
                <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-600">
                  {run.id}
                </span>
                <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
                  {run.status}
                </span>
                {run.data_label === "TEST" ? (
                  <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
                    TEST DATA
                  </span>
                ) : (
                  <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-900">
                    REAL DATA
                  </span>
                )}
              </div>
            </div>
          </div>

          <nav className="mt-4 flex flex-wrap gap-2 border-t border-slate-100 pt-3.5">
            {tabs.map((tab) => {
              const active = pathname === tab.href.split("?")[0];
              return (
                <Link
                  key={tab.href}
                  href={tab.href}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                    active
                      ? "bg-indigo-600 text-white shadow-sm"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  <span
                    className={`flex h-4 w-4 items-center justify-center rounded-full text-[10px] font-bold ${
                      active ? "bg-white/20 text-white" : "bg-slate-200 text-slate-600"
                    }`}
                  >
                    {tab.num}
                  </span>
                  <span>{tab.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>
      )}

      {children}
    </div>
  );
}
