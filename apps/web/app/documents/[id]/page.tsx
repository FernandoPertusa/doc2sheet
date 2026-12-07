"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { Dot, DocStatus } from "@/components/status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError, type Check, type DocDetail, type Field } from "@/lib/api";
import { cn } from "@/lib/utils";

const PLACEHOLDER: Record<Field["kind"], string> = {
  amount: "1234.56",
  date: "YYYY-MM-DD",
  integer: "30",
  text: "",
};

export default function ReviewPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [doc, setDoc] = useState<DocDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const boxes = useRef<Map<string, HTMLDivElement>>(new Map());

  useEffect(() => {
    setDoc(null);
    setSelected(null);
    api.document(id).then(setDoc, (e: Error) => setError(e.message));
  }, [id]);

  const select = useCallback((key: string | null) => {
    setSelected(key);
    if (key) boxes.current.get(key)?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.target instanceof HTMLInputElement) return;
      if (e.key === "ArrowLeft" && doc?.prev_id) router.push(`/documents/${doc.prev_id}`);
      if (e.key === "ArrowRight" && doc?.next_id) router.push(`/documents/${doc.next_id}`);
      if (e.key === "Escape") setSelected(null);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [doc, router]);

  if (error) return <p className="text-sm text-danger">{error}</p>;
  if (!doc) return <p className="text-sm text-muted">Loading…</p>;

  const all = doc.groups.flatMap((g) => g.fields);
  const amber = all.filter((f) => f.status === "amber");
  const withBox = all.filter((f) => f.bbox);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <Link href={`/batches/${doc.batch_id}`} className="text-xs text-muted hover:text-foreground">
            ← {doc.batch_name}
          </Link>
          <div className="mt-1 flex items-center gap-3">
            <h1 className="truncate font-mono text-lg font-medium">{doc.filename}</h1>
            <DocStatus doc={doc} />
          </div>
          <p className="mt-1 text-xs text-subtle">
            {doc.position} of {doc.of} · {doc.route === "ocr" ? `OCR (${doc.engine})` : "Text layer"}
            {amber.length > 0 && <span className="text-warn"> · {amber.length} amber fields</span>}
          </p>
        </div>
        <div className="flex gap-2">
          <Button
            variant="outline"
            size="icon"
            disabled={!doc.prev_id}
            onClick={() => router.push(`/documents/${doc.prev_id}`)}
            aria-label="Previous document"
          >
            <ChevronLeft />
          </Button>
          <Button
            variant="outline"
            size="icon"
            disabled={!doc.next_id}
            onClick={() => router.push(`/documents/${doc.next_id}`)}
            aria-label="Next document"
          >
            <ChevronRight />
          </Button>
        </div>
      </div>

      {doc.status !== "done" ? (
        <p className="text-sm text-muted">
          {doc.status === "error" ? `This document could not be read (${doc.error}).` : "Still processing…"}
        </p>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(420px,1fr)]">
          <div className="lg:sticky lg:top-20 lg:max-h-[calc(100vh-6rem)] lg:overflow-auto rounded-lg border border-border bg-white">
            <div className="relative" data-testid="page">
              {/* eslint-disable-next-line @next/next/no-img-element -- served by the API, not optimisable */}
              <img src={api.pageUrl(doc.id)} alt="Payslip page" className="block w-full select-none" draggable={false} />
              {withBox.map((f) => {
                const [x0, y0, x1, y1] = f.bbox!;
                const active = f.key === selected;
                return (
                  <div
                    key={f.key}
                    ref={(el) => {
                      if (el) boxes.current.set(f.key, el);
                      else boxes.current.delete(f.key);
                    }}
                    onClick={() => select(f.key)}
                    title={f.label}
                    data-box={f.key}
                    className={cn(
                      "absolute cursor-pointer rounded-[2px] transition-colors",
                      active
                        ? "z-10 bg-accent/20 outline-2 outline-accent"
                        : f.status === "amber"
                          ? "bg-warn/15 outline-1 outline-warn/80"
                          : "hover:bg-accent/10 hover:outline-1 hover:outline-accent/50",
                    )}
                    style={{
                      left: `${x0 / 10}%`,
                      top: `${y0 / 10}%`,
                      width: `${(x1 - x0) / 10}%`,
                      height: `${(y1 - y0) / 10}%`,
                      outlineStyle: "solid",
                      outlineOffset: 2,
                    }}
                  />
                );
              })}
            </div>
          </div>

          <div className="space-y-6">
            {doc.groups.map(
              (g) =>
                g.fields.length > 0 && (
                  <section key={g.name}>
                    <h2 className="mb-2 text-xs font-medium uppercase tracking-wider text-subtle">{g.name}</h2>
                    <div className="divide-y divide-border overflow-hidden rounded-lg border border-border">
                      {g.fields.map((f) => (
                        <FieldRow
                          key={f.key}
                          field={f}
                          docId={doc.id}
                          active={f.key === selected}
                          onSelect={() => select(f.key === selected ? null : f.key)}
                          onSaved={setDoc}
                        />
                      ))}
                    </div>
                  </section>
                ),
            )}
            <Checks checks={doc.checks} onSelect={(keys) => select(keys.find((k) => k !== selected) ?? null)} />
          </div>
        </div>
      )}
    </div>
  );
}

function FieldRow({
  field: f,
  docId,
  active,
  onSelect,
  onSaved,
}: {
  field: Field;
  docId: string;
  active: boolean;
  onSelect: () => void;
  onSaved: (doc: DocDetail) => void;
}) {
  const [draft, setDraft] = useState(f.corrected ?? f.value ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDraft(f.corrected ?? f.value ?? "");
    setError(null);
  }, [f.corrected, f.value, active]);

  async function save(value: string | null) {
    setSaving(true);
    setError(null);
    try {
      onSaved(await api.correct(docId, f.key, value));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className={cn("bg-surface", active && "bg-raised")} data-field={f.key}>
      <button
        type="button"
        onClick={onSelect}
        className="flex w-full items-center gap-3 px-3 py-2 text-left text-sm hover:bg-raised"
      >
        <Dot status={f.status} />
        <span className="min-w-0 flex-1 truncate" title={f.raw_label ? `Printed as “${f.raw_label}”` : undefined}>
          {f.label}
        </span>
        {f.corrected != null && (
          <span className="font-mono text-xs text-subtle line-through">{f.value ?? "—"}</span>
        )}
        <span className={cn("font-mono tabular-nums", f.status === "amber" && "text-warn", f.value == null && f.corrected == null && "text-subtle")}>
          {f.corrected ?? f.value ?? "not found"}
        </span>
      </button>
      {active && (
        <div className="space-y-2 border-t border-border px-3 py-3">
          {f.reasons.length > 0 && (
            <ul className="space-y-0.5 text-xs text-warn">
              {f.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
          <div className="flex items-center gap-2 text-xs text-subtle">
            {f.raw_label && <span>Printed as “{f.raw_label}”</span>}
            {f.confidence != null && <span>· confidence {f.confidence.toFixed(2)}</span>}
            {f.corrected != null && <span>· read as {f.value ?? "nothing"}</span>}
          </div>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              save(draft.trim() === "" ? null : draft.trim());
            }}
          >
            <Input
              autoFocus
              value={draft}
              placeholder={PLACEHOLDER[f.kind]}
              onChange={(e) => setDraft(e.target.value)}
              aria-label={`Value for ${f.label}`}
              inputMode={f.kind === "amount" ? "decimal" : f.kind === "integer" ? "numeric" : undefined}
            />
            <Button type="submit" size="sm" variant="accent" disabled={saving}>
              Save
            </Button>
            {f.corrected != null && (
              <Button type="button" size="sm" variant="outline" disabled={saving} onClick={() => save(null)}>
                Revert
              </Button>
            )}
          </form>
          {f.status === "amber" && f.corrected == null && f.value != null && (
            <p className="text-xs text-subtle">Saving the value unchanged confirms it as read.</p>
          )}
          {error && <p className="text-xs text-danger">{error}</p>}
        </div>
      )}
    </div>
  );
}

function Checks({ checks, onSelect }: { checks: Check[]; onSelect: (keys: string[]) => void }) {
  return (
    <section>
      <h2 className="mb-2 text-xs font-medium uppercase tracking-wider text-subtle">Checks</h2>
      <div className="divide-y divide-border overflow-hidden rounded-lg border border-border">
        {checks.map((c) => (
          <button
            type="button"
            key={c.id}
            onClick={() => onSelect(c.fields)}
            className="flex w-full items-start gap-3 bg-surface px-3 py-2 text-left text-sm hover:bg-raised"
          >
            <span className="w-5 shrink-0 text-right font-mono text-xs text-subtle">{c.id}</span>
            <span className="min-w-0 flex-1">
              <span className="block">{c.name}</span>
              {c.detail && <span className="block font-mono text-xs text-subtle">{c.detail}</span>}
            </span>
            <Badge tone={c.status === "pass" ? "ok" : c.status === "fail" ? "danger" : "neutral"}>{c.status}</Badge>
          </button>
        ))}
      </div>
    </section>
  );
}
