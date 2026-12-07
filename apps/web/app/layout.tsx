import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import type { Metadata } from "next";
import Link from "next/link";

import "./globals.css";

export const metadata: Metadata = {
  title: "Doc2Sheet",
  description: "Payslips to a validated Excel workbook, reviewed by a person.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <body className="min-h-screen">
        <header className="sticky top-0 z-20 border-b border-border bg-background/80 backdrop-blur">
          <div className="mx-auto flex h-14 max-w-[1600px] items-center gap-6 px-6">
            <Link href="/" className="flex items-center gap-2 text-sm font-semibold tracking-tight">
              <span className="inline-block h-4 w-4 rounded-sm bg-accent" aria-hidden />
              Doc2Sheet
            </Link>
            <nav className="text-sm text-muted">
              <Link href="/" className="hover:text-foreground">
                Batches
              </Link>
            </nav>
            <span className="ml-auto text-xs text-subtle">Synthetic data only</span>
          </div>
        </header>
        <main className="mx-auto max-w-[1600px] px-6 py-8">{children}</main>
      </body>
    </html>
  );
}
