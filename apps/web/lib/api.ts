// Types and calls for the FastAPI service, reached through the /api rewrite in next.config.ts.

export type Counts = { total: number; pending: number; valid: number; review: number; error: number };

export type BatchSummary = { id: string; name: string; created_at: string; counts: Counts };

export type DocStatus = "queued" | "processing" | "done" | "error";

export type DocRow = {
  id: string;
  filename: string;
  status: DocStatus;
  validation_status: "valid" | "review" | null;
  amber_count: number;
  error: string | null;
  route: "native" | "ocr" | null;
  seconds: number | null;
};

export type Batch = BatchSummary & { documents: DocRow[] };

export type BBox = [number, number, number, number]; // x0, y0, x1, y1 in 1/1000 of the page

export type Field = {
  key: string;
  label: string;
  kind: "amount" | "date" | "integer" | "text";
  value: string | null;
  corrected: string | null;
  raw_label: string | null;
  bbox: BBox | null;
  confidence: number | null;
  status: "green" | "amber" | null;
  reasons: string[];
};

export type Check = { id: number; name: string; status: "pass" | "fail" | "n/a"; detail: string; fields: string[] };

export type Correction = { field: string; value_read: string | null; corrected: string | null; at: string };

export type DocDetail = DocRow & {
  batch_id: string;
  batch_name: string;
  prev_id: string | null;
  next_id: string | null;
  position: number;
  of: number;
  groups: { name: string; fields: Field[] }[];
  checks: Check[];
  corrections: Correction[];
  engine?: string;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { cache: "no-store", ...init });
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // keep the status line
    }
    throw new ApiError(res.status, message);
  }
  return (await res.json()) as T;
}

const json = (body: unknown): RequestInit => ({
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  batches: () => call<BatchSummary[]>("/api/batches"),
  batch: (id: string) => call<Batch>(`/api/batches/${id}`),
  createBatch: (name: string) => call<BatchSummary>("/api/batches", { method: "POST", ...json({ name }) }),
  upload: (batchId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return call<DocRow>(`/api/batches/${batchId}/documents`, { method: "POST", body: form });
  },
  document: (id: string) => call<DocDetail>(`/api/documents/${id}`),
  correct: (id: string, key: string, value: string | null) =>
    call<DocDetail>(`/api/documents/${id}/fields/${encodeURIComponent(key)}`, { method: "PUT", ...json({ value }) }),
  pageUrl: (id: string) => `/api/documents/${id}/page.png`,
  exportUrl: (batchId: string) => `/api/batches/${batchId}/export.xlsx`,
};

// Upload a list of PDFs, a few at a time, reporting progress. Returns how many failed.
export async function uploadAll(
  batchId: string,
  files: File[],
  onProgress: (done: number, failed: number) => void,
  parallel = 3,
): Promise<number> {
  let next = 0;
  let done = 0;
  let failed = 0;
  async function lane() {
    while (next < files.length) {
      const file = files[next++]!;
      try {
        await api.upload(batchId, file);
      } catch {
        failed++;
      }
      done++;
      onProgress(done, failed);
    }
  }
  await Promise.all(Array.from({ length: Math.min(parallel, files.length) }, lane));
  return failed;
}
