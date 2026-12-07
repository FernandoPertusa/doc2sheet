"""One PDF in, extracted fields out: the entry point shared by the preview page and Phase 2.

Layer 1: a PDF with a usable text layer is read natively (pdfplumber words with positions).
Layer 2: otherwise the page is rendered, deskewed and sent to OCR (PP-OCRv6 medium, chosen by the benchmark).
Both feed the same positional extractor. Only the first page is read (one payslip per PDF for now).
"""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pypdfium2 as pdfium
from PIL import Image

from doc2sheet_extraction.extract import Box, Extracted, extract, tokens_from_boxes
from doc2sheet_extraction.native import read_native
from doc2sheet_extraction.preprocess import deskew

DPI = 150  # what the benchmark measured at

Ocr = Callable[[Path], list[Box]]  # page image -> boxes in image pixels


class OcrUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class PageResult:
    route: Literal["native", "ocr"]
    image: Image.Image  # the page as read (deskewed for scans)
    extracted: Extracted  # values with box, printed label and confidence
    seconds: float
    deskew_degrees: float

    @property
    def fields(self) -> dict[str, object]:
        return self.extracted.fields


def render_page(pdf: Path, dpi: int = DPI) -> Image.Image:
    doc = pdfium.PdfDocument(str(pdf))
    try:
        image: Image.Image = doc[0].render(scale=dpi / 72, grayscale=True).to_pil()
        return image
    finally:
        doc.close()


def extract_pdf(pdf: Path, ocr: Ocr | None) -> PageResult:
    start = time.perf_counter()
    native = read_native(pdf)
    image = render_page(pdf)
    if native.has_text_layer:
        rows = tokens_from_boxes(native.boxes, native.width, native.height)
        return PageResult("native", image, extract(rows), time.perf_counter() - start, 0.0)
    if ocr is None:
        raise OcrUnavailable("this PDF has no text layer and no OCR engine is configured")
    straight, angle = deskew(image)
    with tempfile.TemporaryDirectory(prefix="doc2sheet-") as tmp:
        page = Path(tmp) / "page.png"
        straight.save(page)
        boxes = ocr(page)
    rows = tokens_from_boxes(boxes, straight.width, straight.height)
    return PageResult("ocr", straight, extract(rows), time.perf_counter() - start, angle)
