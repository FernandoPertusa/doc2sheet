import { Badge } from "@/components/ui/badge";
import type { DocRow } from "@/lib/api";

export function DocStatus({ doc }: { doc: Pick<DocRow, "status" | "validation_status" | "error"> }) {
  if (doc.status === "queued") return <Badge>Queued</Badge>;
  if (doc.status === "processing") return <Badge tone="accent">Processing</Badge>;
  if (doc.status === "error") return <Badge tone="danger">Error</Badge>;
  if (doc.validation_status === "valid") return <Badge tone="ok">Valid</Badge>;
  return <Badge tone="warn">Review</Badge>;
}

export function Dot({ status }: { status: "green" | "amber" | null }) {
  const colour = status === "green" ? "bg-ok" : status === "amber" ? "bg-warn" : "bg-border-strong";
  return <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${colour}`} aria-label={status ?? "missing"} />;
}
