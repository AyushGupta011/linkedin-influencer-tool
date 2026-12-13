import type { Metadata } from "next";
import Link from "next/link";
import { ClientOnly } from "@/components/ClientOnly";
import "./globals.css";

export const metadata: Metadata = {
  title: "School Influencer Discovery",
  description:
    "Discover and rank K-12 school-ecosystem influencers from LinkedIn post commenters.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body
        className="min-h-screen bg-slate-50 text-slate-900 antialiased"
        suppressHydrationWarning
      >
        <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/90 backdrop-blur">
          <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6">
            <Link href="/" className="flex items-center gap-3">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-xs font-bold tracking-tight text-white shadow-sm">
                SI
              </span>
              <div>
                <div className="text-sm font-semibold leading-tight text-slate-900">
                  School Influencer Discovery
                </div>
                <div className="text-[11px] text-slate-500">
                  K-12 Outreach &amp; Commenter Intelligence
                </div>
              </div>
            </Link>
            <nav className="flex items-center gap-2 text-sm">
              <Link
                href="/"
                className="rounded-lg px-3 py-1.5 font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
              >
                Runs &amp; Phrase
              </Link>
              <Link
                href="/privacy"
                className="rounded-lg px-3 py-1.5 font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
              >
                Data &amp; Privacy
              </Link>
            </nav>
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
          <ClientOnly>{children}</ClientOnly>
        </main>
      </body>
    </html>
  );
}
