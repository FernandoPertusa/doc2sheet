"""What the API and the worker do with documents: store, process, correct, export.

Files live on the data volume, never in the database: `documents/<id>.pdf` as uploaded and
`pages/<id>.png`, the page as the extractor read it (deskewed for scans), so the boxes stored with each
field line up with the image the reviewer sees. Errors are recorded as an exception type only.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from doc2sheet_export import Processed, RunError, write_workbook
from doc2sheet_extraction.ocr import LazyOcr
from doc2sheet_extraction.pipeline import Ocr, extract_pdf
from doc2sheet_extraction.record import to_record
from doc2sheet_schemas import FieldValue, PayslipRecord
from doc2sheet_schemas.record import coerce
from doc2sheet_validation import Review, review
from sqlalchemy import select
from sqlalchemy.orm import Session

from doc2sheet_api.db import Batch, Correction, Database, Document, now
from doc2sheet_api.present import as_text, labels

log = logging.getLogger("doc2sheet.service")


class NotFound(LookupError):
    pass


class BadValue(ValueError):
    pass


def pdf_path(data_dir: Path, doc_id: uuid.UUID) -> Path:
    return data_dir / "documents" / f"{doc_id}.pdf"


def page_path(data_dir: Path, doc_id: uuid.UUID) -> Path:
    return data_dir / "pages" / f"{doc_id}.png"


def create_batch(session: Session, name: str) -> Batch:
    batch = Batch(name=name.strip()[:200] or "Batch")
    session.add(batch)
    session.flush()
    return batch


def add_document(
    session: Session, data_dir: Path, batch_id: uuid.UUID, filename: str, data: bytes
) -> Document:
    if session.get(Batch, batch_id) is None:
        raise NotFound("batch")
    doc = Document(
        batch_id=batch_id,
        filename=Path(filename).name[:255] or "upload.pdf",
        file_sha256=hashlib.sha256(data).hexdigest(),
    )
    session.add(doc)
    session.flush()
    path = pdf_path(data_dir, doc.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return doc


def with_corrections(doc: Document) -> PayslipRecord:
    """The record as read, with the latest correction per field applied next to the value read."""
    assert doc.record is not None
    record = PayslipRecord.model_validate(doc.record)
    latest: dict[str, str | None] = {}
    for c in doc.corrections:
        latest[c.field] = c.corrected
    if not latest:
        return record
    fields = dict(record.fields)
    for key, corrected in latest.items():
        current = fields.get(key) or FieldValue(key=key, value=None, confidence=0.0)
        fields[key] = current.model_copy(update={"corrected": coerce(key, corrected)})
    return record.model_copy(update={"fields": fields})


def review_of(record: PayslipRecord) -> Review:
    return review(record.values(), record.confidence())


def _summarise(doc: Document, rev: Review) -> None:
    doc.validation_status = rev.status
    doc.amber_count = len(rev.amber)


def process(db: Database, data_dir: Path, doc_id: uuid.UUID, ocr: Ocr | None) -> None:
    """Extract, validate and store one document. Never raises for a bad document."""
    with db.session() as session:
        doc = session.get(Document, doc_id)
        if doc is None or doc.status not in ("queued", "processing"):
            return
        doc.status = "processing"
        filename = doc.filename
    try:
        pdf = pdf_path(data_dir, doc_id)
        result = extract_pdf(pdf, ocr)
        worker = ocr.worker if isinstance(ocr, LazyOcr) else None
        record = to_record(pdf, result, *(worker.engine, worker.version) if worker else ("", ""))
        record = record.model_copy(update={"source_file": filename})
        image = page_path(data_dir, doc_id)
        image.parent.mkdir(parents=True, exist_ok=True)
        result.image.save(image, format="PNG", optimize=True)
    except Exception as exc:  # one unreadable file must not stop the batch; type only, never the message
        with db.session() as session:
            doc = session.get(Document, doc_id)
            assert doc is not None
            doc.status, doc.error, doc.processed_at = "error", type(exc).__name__, now()
        log.warning("document %s failed (%s)", doc_id, type(exc).__name__)
        return
    rev = review_of(record)
    with db.session() as session:
        doc = session.get(Document, doc_id)
        assert doc is not None
        doc.record = record.model_dump(mode="json")
        doc.status, doc.error, doc.processed_at = "done", None, now()
        _summarise(doc, rev)
    log.info("document %s processed (%s, %s)", doc_id, record.route, rev.status)


def correct(session: Session, doc_id: uuid.UUID, key: str, raw: str | None) -> Document:
    """Store a reviewer's value for one field (None withdraws the correction) and re-validate."""
    doc = session.get(Document, doc_id)
    if doc is None or doc.record is None:
        raise NotFound("document")
    record = with_corrections(doc)
    if key not in record.fields and key not in labels():
        raise BadValue("unknown field")
    try:
        value = coerce(key, raw)
    except (ValueError, ArithmeticError):
        raise BadValue("not a valid value for this field") from None
    read = record.fields[key].value if key in record.fields else None
    doc.corrections.append(Correction(field=key, value_read=as_text(read), corrected=as_text(value)))
    session.flush()
    _summarise(doc, review_of(with_corrections(doc)))
    return doc


def export(session: Session, batch_id: uuid.UUID, out: Path) -> None:
    batch = session.get(Batch, batch_id)
    if batch is None:
        raise NotFound("batch")
    items: list[Processed] = []
    errors: list[RunError] = []
    for doc in batch.documents:
        if doc.status == "done" and doc.record is not None:
            record = with_corrections(doc)
            items.append(Processed(record, review_of(record)))
        else:
            reason = doc.error if doc.status == "error" else f"not processed ({doc.status})"
            errors.append(RunError(doc.filename, doc.file_sha256, reason or "unknown"))
    write_workbook(items, errors, out)


def batch_summaries(session: Session) -> Sequence[tuple[Batch, dict[str, int]]]:
    batches = session.scalars(select(Batch).order_by(Batch.created_at.desc())).all()
    return [(b, counts(b.documents)) for b in batches]


def counts(docs: Sequence[Document]) -> dict[str, int]:
    out = {"total": len(docs), "pending": 0, "valid": 0, "review": 0, "error": 0}
    for d in docs:
        if d.status in ("queued", "processing"):
            out["pending"] += 1
        elif d.status == "error":
            out["error"] += 1
        elif d.validation_status in ("valid", "review"):
            out[d.validation_status] += 1
    return out


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None
