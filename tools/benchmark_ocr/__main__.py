"""OCR benchmark: native text path + every engine output found, scored with one extractor.

Usage:
  uv run python -m benchmark_ocr render  --data out/synthetic --bench out/bench   # scan pages -> PNG
  (run each engine in tools/ocr_engines/<engine>/, writing out/bench/engines/<engine>.json)
  uv run python -m benchmark_ocr report  --data out/synthetic --bench out/bench   # tables + report.json

Engine output contract (out/bench/engines/<engine>.json):
  {"engine": str, "version": str, "threads": int|null, "notes": str,
   "pages": [{"id": str, "seconds": float, "width": int, "height": int,
              "boxes": [{"text", "x0", "y0", "x1", "y1"}] | null, "text": str | null}]}
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from doc2sheet_extraction.extract import Box, extract, tokens_from_boxes, tokens_from_text
from doc2sheet_extraction.native import read_native
from doc2sheet_extraction.preprocess import deskew
from doc2sheet_schemas import Payslip

from benchmark_ocr.score import group_of, score, value_strings


def render(data: Path, bench: Path) -> None:
    """Scan pages -> deskewed PNG (layer 2 preprocessing). Deskew time is added to every engine's cost."""
    pages = bench / "pages"
    pages.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((data / "manifest.json").read_text())
    dpi = manifest["params"]["dpi"]
    meta = {}
    for entry in manifest["payslips"]:
        pdf = pdfium.PdfDocument(str(data / entry["scan"]))
        try:
            image = pdf[0].render(scale=dpi / 72, grayscale=True).to_pil()
        finally:
            pdf.close()
        start = time.perf_counter()
        straight, angle = deskew(image)
        meta[entry["id"]] = {"deskew_degrees": angle, "deskew_seconds": time.perf_counter() - start}
        straight.save(pages / f"{entry['id']}.png")
    (pages / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"{len(manifest['payslips'])} scan pages at {dpi} dpi, deskewed -> {pages}")


def _truths(data: Path) -> dict[str, tuple[dict[str, Any], Payslip]]:
    out = {}
    for f in sorted((data / "truth").glob("*.json")):
        t = json.loads(f.read_text())
        out[t["id"]] = (t, Payslip.model_validate(t["payslip"]))
    return out


def _summary(
    name: str, results: list[dict[str, Any]], seconds: list[float], extra: dict[str, Any]
) -> dict[str, Any]:
    fields = [f for r in results for f in r["fields"]]
    by_group: dict[str, list[bool]] = defaultdict(list)
    by_layout: dict[str, list[bool]] = defaultdict(list)
    for r in results:
        for f in r["fields"]:
            by_group[f["group"]].append(f["correct"])
            by_layout[r["layout"]].append(f["correct"])
    extracted = [f for f in fields if f["found"] is not None]
    return {
        "engine": name,
        "pages": len(results),
        "field_accuracy": sum(f["correct"] for f in fields) / len(fields),
        "field_precision": (sum(f["correct"] for f in extracted) / len(extracted)) if extracted else 0.0,
        "payslips_all_fields_correct": sum(all(f["correct"] for f in r["fields"]) for r in results),
        "token_recall": statistics.mean(r["token_recall"] for r in results) if results else 0.0,
        "seconds_per_page_median": statistics.median(seconds) if seconds else None,
        "seconds_per_page_max": max(seconds) if seconds else None,
        "by_group": {k: sum(v) / len(v) for k, v in sorted(by_group.items())},
        "by_layout": {k: sum(v) / len(v) for k, v in sorted(by_layout.items())},
        **extra,
        "results": results,
    }


def _score_page(truth: dict[str, Any], payslip: Payslip, rows: list[Any], page_text: str) -> dict[str, Any]:
    fields = score(payslip, extract(rows))
    flat = re.sub(r"\s+", "", page_text)
    values = value_strings(payslip, thousands=truth["layout"] != "compact")
    return {
        "id": truth["id"],
        "layout": truth["layout"],
        "situation": truth["situation"],
        "token_recall": sum(re.sub(r"\s+", "", v) in flat for v in values) / len(values),
        "fields": [
            {
                "key": f.key,
                "group": group_of(f.key),
                "expected": str(f.expected),
                "found": None if f.found is None else str(f.found),
                "correct": f.correct,
            }
            for f in fields
        ],
    }


def native_path(data: Path, truths: dict[str, tuple[dict[str, Any], Payslip]]) -> dict[str, Any]:
    results, seconds = [], []
    routed_native = routed_scan_to_ocr = 0
    for pid, (truth, payslip) in truths.items():
        native = read_native(data / "native" / f"{pid}.pdf")
        scan = read_native(data / "scan" / f"{pid}.pdf")
        routed_native += native.has_text_layer
        routed_scan_to_ocr += not scan.has_text_layer
        seconds.append(native.seconds)
        rows = tokens_from_boxes(native.boxes, native.width, native.height)
        results.append(_score_page(truth, payslip, rows, " ".join(b.text for b in native.boxes)))
    n = len(truths)
    return _summary(
        "native (layer 1, pdfplumber)",
        results,
        seconds,
        {
            "routing": {
                "native_pdfs_kept_on_layer_1": f"{routed_native}/{n}",
                "scans_sent_to_ocr": f"{routed_scan_to_ocr}/{n}",
            },
        },
    )


def engine(
    path: Path, truths: dict[str, tuple[dict[str, Any], Payslip]], meta: dict[str, Any]
) -> dict[str, Any]:
    """Score one engine; its seconds per page include the shared deskew step."""
    data = json.loads(path.read_text())
    results, seconds = [], []
    for page in data["pages"]:
        truth, payslip = truths[page["id"]]
        if page.get("boxes") is not None:
            boxes = [Box(b["text"], b["x0"], b["y0"], b["x1"], b["y1"]) for b in page["boxes"]]
            rows, text = (
                tokens_from_boxes(boxes, page["width"], page["height"]),
                " ".join(b.text for b in boxes),
            )
        else:
            rows, text = tokens_from_text(page["text"] or ""), page["text"] or ""
        seconds.append(page["seconds"] + meta.get(page["id"], {}).get("deskew_seconds", 0.0))
        results.append(_score_page(truth, payslip, rows, text))
    meta = {k: data.get(k) for k in ("version", "threads", "notes")}
    return _summary(data["engine"], results, seconds, meta)


def report(data: Path, bench: Path) -> None:
    truths = _truths(data)
    summaries = [native_path(data, truths)]
    meta_file = bench / "pages" / "meta.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    summaries += [engine(p, truths, meta) for p in sorted((bench / "engines").glob("*.json"))]
    (bench / "report.json").write_text(json.dumps(summaries, indent=2, ensure_ascii=False))
    columns = (
        "Path / engine",
        "Field accuracy",
        "Field precision",
        "Payslips 100%",
        "Token recall",
        "s/page",
    )
    print("| " + " | ".join(columns) + " |")
    print("|---|---|---|---|---|---|")
    for s in summaries:
        sec = s["seconds_per_page_median"]
        print(
            f"| {s['engine']} | {s['field_accuracy']:.1%} | {s['field_precision']:.1%} | "
            f"{s['payslips_all_fields_correct']}/{s['pages']} | {s['token_recall']:.1%} | "
            f"{sec:.2f} |"
            if sec is not None
            else "| n/a |"
        )
    print()
    for s in summaries:
        groups = ", ".join(f"{k} {v:.1%}" for k, v in s["by_group"].items())
        layouts = ", ".join(f"{k} {v:.1%}" for k, v in s["by_layout"].items())
        print(
            f"- {s['engine']}: {groups} | {layouts}"
            + (f" | routing {s['routing']}" if "routing" in s else "")
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OCR benchmark")
    parser.add_argument("command", choices=("render", "report"))
    parser.add_argument("--data", type=Path, default=Path("out/synthetic"))
    parser.add_argument("--bench", type=Path, default=Path("out/bench"))
    args = parser.parse_args(argv)
    (args.bench / "engines").mkdir(parents=True, exist_ok=True)
    if args.command == "render":
        render(args.data, args.bench)
    else:
        report(args.data, args.bench)
    return 0


if __name__ == "__main__":
    sys.exit(main())
