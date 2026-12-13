import type { Metadata } from "next";
import Link from "next/link";
import { ClientOnly } from "@/components/ClientOnly";
import "./globals.css";

export const metadata: Metadata = {
  title: "School Influencer Discovery Tool — EDXSO",
  description: "Discover and rank school-ecosystem influencers from LinkedIn post commenters.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="min-h-screen antialiased" suppressHydrationWarning>
        <header className="border-b border-slate-200 bg-white">
          <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6">
            <Link href="/" className="flex items-center gap-2 font-semibold text-slate-900">
              <span className="inline-block h-2.5 w-2.5 rounded-full bg-indigo-600" />
              <span>School Influencer Discovery</span>
            </Link>
            <nav className="flex items-center gap-4 text-sm text-slate-600">
              <Link href="/" className="hover:text-slate-900">
                Runs &amp; Phrase
              </Link>
              <Link href="/privacy" className="hover:text-slate-900">
                Data &amp; Privacy
              </Link>
            </nav>
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
          <ClientOnly>{children}</ClientOnly>
        </main>
      </body>
    </html>
  );
}
