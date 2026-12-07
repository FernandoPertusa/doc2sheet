"use client";

import { FileUp } from "lucide-react";
import { useRef, useState } from "react";

import { cn } from "@/lib/utils";

// Drag-and-drop area for PDFs; also opens the file picker on click.
export function Dropzone({
  onFiles,
  busy,
  label,
}: {
  onFiles: (files: File[]) => void;
  busy?: string | null;
  label?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);

  function take(list: FileList | null) {
    const pdfs = Array.from(list ?? []).filter(
      (f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"),
    );
    if (pdfs.length) onFiles(pdfs);
  }

  return (
    <div
      role="button"
      tabIndex={0}
      data-testid="dropzone"
      onClick={() => !busy && input.current?.click()}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && !busy && input.current?.click()}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        if (!busy) take(e.dataTransfer.files);
      }}
      className={cn(
        "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-border-strong bg-surface px-6 py-10 text-center transition-colors",
        over && "border-accent bg-accent/5",
        busy && "cursor-progress",
      )}
    >
      <FileUp className="h-5 w-5 text-muted" />
      <p className="text-sm">{busy ?? label ?? "Drop payslip PDFs here, or click to choose"}</p>
      <p className="text-xs text-subtle">Synthetic payslips only. Never upload a real person&apos;s documents.</p>
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        multiple
        hidden
        onChange={(e) => {
          take(e.target.files);
          e.target.value = "";
        }}
      />
    </div>
  );
}
