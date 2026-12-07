"""PageResult -> PayslipRecord: the extraction handed to validation, export and review."""

from __future__ import annotations

import hashlib
from importlib.metadata import version
from pathlib import Path

from doc2sheet_schemas import FieldValue, PayslipRecord

from doc2sheet_extraction.pipeline import PageResult

NATIVE_ENGINE = "native text layer (pdfplumber)"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def to_record(pdf: Path, result: PageResult, ocr_engine: str = "", ocr_version: str = "") -> PayslipRecord:
    ex = result.extracted
    native = result.route == "native"
    return PayslipRecord(
        source_file=pdf.name,
        file_sha256=sha256(pdf),
        page=1,
        route=result.route,
        engine=NATIVE_ENGINE if native else ocr_engine or "OCR",
        engine_version=f"pdfplumber {version('pdfplumber')}" if native else ocr_version or "unknown",
        seconds=round(result.seconds, 3),
        deskew_degrees=result.deskew_degrees,
        fields={
            key: FieldValue(
                key=key,
                value=value,  # typed by key in FieldValue
                raw_label=ex.labels.get(key),
                bbox=ex.boxes.get(key),
                confidence=ex.confidence.get(key, 1.0),
            )
            for key, value in ex.fields.items()
        },
    )
