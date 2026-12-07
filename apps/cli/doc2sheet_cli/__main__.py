"""doc2sheet: a folder of payslip PDFs in, the reviewed workbook out (BUILD-BRIEF Phase 2).

  doc2sheet run ./in --out payslips.xlsx [--no-ocr]

Each PDF goes through the extraction cascade (native text layer, else OCR), the ten §6 checks and
the green/amber review policy, then into the workbook. A PDF that cannot be read is logged in the Run
log sheet with the error type only, and the run continues. Nothing is printed from the documents.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from doc2sheet_export import Processed, RunError, write_workbook
from doc2sheet_extraction.extract import Box
from doc2sheet_extraction.ocr import PaddleWorker
from doc2sheet_extraction.pipeline import Ocr, extract_pdf
from doc2sheet_extraction.record import sha256, to_record
from doc2sheet_validation import review


class LazyOcr:
    """Starts the OCR worker only if a scan shows up; native-only batches never load the model."""

    def __init__(self, factory: Callable[[], PaddleWorker]) -> None:
        self._factory = factory
        self.worker: PaddleWorker | None = None

    def __call__(self, image: Path) -> list[Box]:
        if self.worker is None:
            self.worker = self._factory()
        return self.worker(image)

    def close(self) -> None:
        if self.worker is not None:
            self.worker.close()


def run(folder: Path, out: Path, ocr: Ocr | None) -> tuple[list[Processed], list[RunError]]:
    pdfs = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    items: list[Processed] = []
    errors: list[RunError] = []
    for pdf in pdfs:
        try:
            result = extract_pdf(pdf, ocr)
            worker = ocr.worker if isinstance(ocr, LazyOcr) else None
            record = to_record(pdf, result, *(worker.engine, worker.version) if worker else ("", ""))
        except Exception as exc:  # one unreadable file must not stop the batch
            errors.append(RunError(pdf.name, sha256(pdf), type(exc).__name__))
            continue
        items.append(Processed(record, review(record.values(), record.confidence())))
    write_workbook(items, errors, out)
    return items, errors


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="doc2sheet", description="Payslip PDFs -> reviewed Excel workbook")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("run", help="process a folder of PDFs")
    cmd.add_argument("folder", type=Path)
    cmd.add_argument("--out", type=Path, required=True, help="output .xlsx")
    cmd.add_argument("--no-ocr", action="store_true", help="native PDFs only; scans are logged as errors")
    args = parser.parse_args(argv)
    if not args.folder.is_dir():
        parser.error(f"not a folder: {args.folder}")
    ocr = None if args.no_ocr else LazyOcr(PaddleWorker.default)
    try:
        items, errors = run(args.folder, args.out, ocr)
    finally:
        if isinstance(ocr, LazyOcr):
            ocr.close()
    valid = sum(it.review.status == "valid" for it in items)
    print(
        f"{len(items) + len(errors)} PDFs: {valid} valid, {len(items) - valid} to review, "
        f"{len(errors)} unreadable -> {args.out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
