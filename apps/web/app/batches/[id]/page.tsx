"use client";

import { Download } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Dropzone } from "@/components/dropzone";
import { DocStatus } from "@/components/status";
import { Button, buttonVariants } from "@/components/ui/button";
import { api, uploadAll, type Batch } from "@/lib/api";
import { cn } from "@/lib/utils";

export default function BatchPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [batch, setBatch] = useState<Batch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => api.batch(id).then(setBatch, (e: Error) => setError(e.message)), [id]);

  useEffect(() => {
    load();
  }, [load]);

  // Poll while anything is queued or processing.
  const pending = batch?.counts.pending ?? 0;
  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [pending, load]);

  async function add(files: File[]) {
    setError(null);
    const failed = await uploadAll(id, files, (done) => setBusy(`Uploading ${done} / ${files.length}…`));
    if (failed) setError(`${failed} file(s) could not be uploaded.`);
    setBusy(null);
    load();
  }

  if (error && !batch) return <p className="text-sm text-danger">{error}</p>;
  if (!batch) return <p className="text-sm text-muted">Loading…</p>;

  const c = batch.counts;
  const firstReview = batch.documents.find((d) => d.validation_status === "review");

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link href="/" className="text-xs text-muted hover:text-foreground">
            ← Batches
          </Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">{batch.name}</h1>
          <p className="mt-1 text-sm text-muted">
            {c.total} documents · <span className="text-ok">{c.valid} valid</span> ·{" "}
            <span className="text-warn">{c.review} to review</span>
            {c.pending > 0 && <> · {c.pending} pending</>}
            {c.error > 0 && (
              <>
                {" "}
                · <span className="text-danger">{c.error} errors</span>
              </>
            )}
          </p>
        </div>
        <div className="flex gap-2">
          {firstReview && (
            <Button variant="outline" onClick={() => router.push(`/documents/${firstReview.id}`)}>
              Review next
            </Button>
          )}
          <a
            href={api.exportUrl(batch.id)}
            className={cn(buttonVariants({ variant: "accent" }), pending && "pointer-events-none opacity-50")}
            aria-disabled={pending > 0}
            data-testid="export"
          >
            <Download /> Export to Excel
          </a>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}

      <div className="overflow-hidden rounded-lg border border-border">
        <table className="w-full text-sm">
          <thead className="bg-surface text-left text-xs text-muted">
            <tr>
              <th className="px-4 py-2.5 font-medium">File</th>
              <th className="px-4 py-2.5 font-medium">Status</th>
              <th className="px-4 py-2.5 text-right font-medium">Amber fields</th>
              <th className="px-4 py-2.5 font-medium">Read from</th>
              <th className="px-4 py-2.5 text-right font-medium">Seconds</th>
            </tr>
          </thead>
          <tbody>
            {batch.documents.map((d) => (
              <tr
                key={d.id}
                onClick={() => d.status === "done" && router.push(`/documents/${d.id}`)}
                className={cn("border-t border-border", d.status === "done" && "cursor-pointer hover:bg-surface")}
              >
                <td className="px-4 py-3 font-mono text-[13px]">
                  {d.status === "done" ? (
                    <Link href={`/documents/${d.id}`} className="hover:text-accent">
                      {d.filename}
                    </Link>
                  ) : (
                    d.filename
                  )}
                </td>
                <td className="px-4 py-3">
                  <DocStatus doc={d} />
                  {d.error && <span className="ml-2 font-mono text-xs text-subtle">{d.error}</span>}
                </td>
                <td className="px-4 py-3 text-right tabular-nums">
                  {d.status === "done" ? (d.amber_count ? <span className="text-warn">{d.amber_count}</span> : "0") : "–"}
                </td>
                <td className="px-4 py-3 text-muted">
                  {d.route === "native" ? "Text layer" : d.route === "ocr" ? "OCR" : "–"}
                </td>
                <td className="px-4 py-3 text-right tabular-nums text-muted">
                  {d.seconds != null ? d.seconds.toFixed(1) : "–"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <Dropzone onFiles={add} busy={busy} label="Add more PDFs to this batch" />
    </div>
  );
}
