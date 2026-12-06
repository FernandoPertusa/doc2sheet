"""Layer 1: native text with coordinates via pdfplumber, and the text-layer test that routes a PDF.

A PDF goes to OCR only if its first page has fewer than MIN_CHARS extractable characters or
fewer than MIN_AMOUNTS Spanish amounts in its text: an image-only scan has neither, a payroll
export has hundreds of characters and dozens of amounts.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

import pdfplumber

from doc2sheet_extraction.extract import Box

AMOUNT = re.compile(r"\d,\d{2}\b")

MIN_CHARS = 200
MIN_AMOUNTS = 5


@dataclass(frozen=True)
class NativeResult:
    has_text_layer: bool
    boxes: list[Box]
    width: float
    height: float
    chars: int
    seconds: float


def read_native(path: Path) -> NativeResult:
    start = time.perf_counter()
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[0]
        words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
        text = page.extract_text() or ""
        chars = len(page.chars)
        width, height = float(page.width), float(page.height)
    boxes = [Box(w["text"], w["x0"], w["top"], w["x1"], w["bottom"]) for w in words]
    has_layer = chars >= MIN_CHARS and len(AMOUNT.findall(text)) >= MIN_AMOUNTS
    return NativeResult(has_layer, boxes, width, height, chars, time.perf_counter() - start)
