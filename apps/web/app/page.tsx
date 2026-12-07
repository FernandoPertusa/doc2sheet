"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Dropzone } from "@/components/dropzone";
import { api, uploadAll, type BatchSummary } from "@/lib/api";

function when(iso: string) {
  return new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
}

export default function BatchesPage() {
  const router = useRouter();
  const [batches, setBatches] = useState<BatchSummary[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.batches().then(setBatches, (e: Error) => setError(e.message));
  }, []);

  async function start(files: File[]) {
    setError(null);
    try {
      setBusy(`Creating batch for ${files.length} PDFs…`);
      const batch = await api.createBatch("");
      const failed = await uploadAll(batch.id, files, (done) => setBusy(`Uploading ${done} / ${files.length}…`));
      if (failed === files.length) {
        setError("No file could be uploaded. Nothing was queued.");
        setBusy(null);
        return;
      }
      router.push(`/batches/${batch.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
    }
  }

  return (
    <div className="space-y-10">
      <section className="space-y-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Batches</h1>
          <p className="mt-1 text-sm text-muted">
            Drop payslips to start a batch. Every figure is checked arithmetically; anything that does not add up
            goes to review.
          </p>
        </div>
        <Dropzone onFiles={start} busy={busy} />
        {error && <p className="text-sm text-danger">{error}</p>}
      </section>

      <section>
        <div className="overflow-hidden rounded-lg border border-border">
          <table className="w-full text-sm">
            <thead className="bg-surface text-left text-xs text-muted">
              <tr>
                <th className="px-4 py-2.5 font-medium">Batch</th>
                <th className="px-4 py-2.5 font-medium">Created</th>
                <th className="px-4 py-2.5 text-right font-medium">Documents</th>
                <th className="px-4 py-2.5 text-right font-medium">Valid</th>
                <th className="px-4 py-2.5 text-right font-medium">To review</th>
                <th className="px-4 py-2.5 text-right font-medium">Pending</th>
                <th className="px-4 py-2.5 text-right font-medium">Errors</th>
              </tr>
            </thead>
            <tbody>
              {batches?.map((b) => (
                <tr key={b.id} className="border-t border-border hover:bg-surface">
                  <td className="px-4 py-3">
                    <Link href={`/batches/${b.id}`} className="font-medium hover:text-accent">
                      {b.name}
                    </Link>
                  </td>
                  <td className="px-4 py-3 text-muted">{when(b.created_at)}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{b.counts.total}</td>
                  <td className="px-4 py-3 text-right tabular-nums text-ok">{b.counts.valid || "–"}</td>
                  <td className="px-4 py-3 text-right tabular-nums text-warn">{b.counts.review || "–"}</td>
                  <td className="px-4 py-3 text-right tabular-nums text-muted">{b.counts.pending || "–"}</td>
                  <td className="px-4 py-3 text-right tabular-nums text-danger">{b.counts.error || "–"}</td>
                </tr>
              ))}
              {batches?.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-muted">
                    No batches yet.
                  </td>
                </tr>
              )}
              {batches === null && !error && (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-muted">
                    Loading…
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
