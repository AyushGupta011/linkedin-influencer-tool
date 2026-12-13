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
    { label: "1. Phrase", href: "/" },
    { label: "2. Posts", href: `/runs/${runId}/posts` },
    { label: "3. Commenters", href: `/runs/${runId}/commenters` },
    { label: "4. Analyze", href: `/runs/${runId}/analyze` },
    { label: "5. Results", href: `/runs/${runId}/results` },
    { label: "6. Export", href: `/runs/${runId}/export` },
    { label: "7. Privacy", href: `/privacy?runId=${encodeURIComponent(runId)}` },
  ];

  return (
    <div className="space-y-6">
      {run?.data_label === "TEST" && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
        >
          <div className="flex items-center gap-2">
            <span className="rounded bg-amber-600 px-2 py-0.5 text-xs font-bold tracking-wide text-white">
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
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-xs font-medium uppercase tracking-wider text-slate-500">
                Active Run
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-2">
                <h1 className="text-lg font-semibold text-slate-900">{run.phrase}</h1>
                <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700">
                  {run.id}
                </span>
                <span className="rounded bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">
                  {run.status}
                </span>
                {run.data_label === "TEST" ? (
                  <span className="rounded bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-900">
                    TEST DATA
                  </span>
                ) : (
                  <span className="rounded bg-emerald-100 px-2 py-0.5 text-xs font-semibold text-emerald-900">
                    REAL DATA
                  </span>
                )}
              </div>
            </div>
          </div>

          <nav className="mt-4 flex flex-wrap gap-2 border-t border-slate-100 pt-3">
            {tabs.map((tab) => {
              const active = pathname === tab.href.split("?")[0];
              return (
                <Link
                  key={tab.href}
                  href={tab.href}
                  className={`rounded-md px-3 py-1.5 text-sm font-medium transition ${
                    active
                      ? "bg-indigo-600 text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  {tab.label}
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
