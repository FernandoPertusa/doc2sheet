"""HTTP API for the review web: batches, documents, corrections, workbook export.

Only reachable inside the compose network: the web app proxies `/api/*` to it, and Traefik routes
only the web app. No authentication: access is Tailscale-only (see DECISIONS.md). Error responses
carry no document content; uploads are processed by the Dramatiq worker (`tasks.py`).

Run locally: uv run uvicorn --factory doc2sheet_api.app:create_app --port 8000
"""

from __future__ import annotations

import re
import tempfile
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from doc2sheet_api import logsafe, service
from doc2sheet_api.db import Batch, Database, Document
from doc2sheet_api.present import checks, groups
from doc2sheet_api.settings import Settings, from_env

Enqueue = Callable[[uuid.UUID], None]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class NewBatch(BaseModel):
    name: str = Field(default="", max_length=200)


class FieldCorrection(BaseModel):
    value: str | None = Field(default=None, max_length=100)


def _batch_out(batch: Batch, counts: dict[str, int]) -> dict[str, Any]:
    return {
        "id": str(batch.id),
        "name": batch.name,
        "created_at": service.iso(batch.created_at),
        "counts": counts,
    }


def _doc_row(doc: Document) -> dict[str, Any]:
    return {
        "id": str(doc.id),
        "filename": doc.filename,
        "status": doc.status,
        "validation_status": doc.validation_status,
        "amber_count": doc.amber_count,
        "error": doc.error,
        "route": (doc.record or {}).get("route"),
        "seconds": (doc.record or {}).get("seconds"),
    }


def _doc_detail(doc: Document) -> dict[str, Any]:
    out = _doc_row(doc)
    siblings = [d.id for d in doc.batch.documents]
    i = siblings.index(doc.id)
    out.update(
        batch_id=str(doc.batch_id),
        batch_name=doc.batch.name,
        prev_id=str(siblings[i - 1]) if i > 0 else None,
        next_id=str(siblings[i + 1]) if i + 1 < len(siblings) else None,
        position=i + 1,
        of=len(siblings),
        groups=[],
        checks=[],
        corrections=[
            {
                "field": c.field,
                "value_read": c.value_read,
                "corrected": c.corrected,
                "at": service.iso(c.created_at),
            }
            for c in doc.corrections
        ],
    )
    if doc.status == "done" and doc.record is not None:
        record = service.with_corrections(doc)
        rev = service.review_of(record)
        out.update(
            groups=groups(record, rev),
            checks=checks(rev),
            engine=record.engine,
            deskew_degrees=record.deskew_degrees,
        )
    return out


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()[:60] or "batch"


def create_app(settings: Settings | None = None, enqueue: Enqueue | None = None) -> FastAPI:
    settings = settings or from_env()
    db = Database(settings.database_url)
    logsafe.install()

    if enqueue is None:
        from doc2sheet_api import tasks  # imports the Redis broker; tests inject their own

        def enqueue(doc_id: uuid.UUID) -> None:
            tasks.process_document.send(str(doc_id))

    send: Enqueue = enqueue

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logsafe.install()  # again: uvicorn may (re)configure its handlers after importing the app
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        db.create_all()
        yield
        db.engine.dispose()

    app = FastAPI(title="Doc2Sheet API", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def _uuid(raw: str) -> uuid.UUID:
        try:
            return uuid.UUID(raw)
        except ValueError:
            raise HTTPException(404, "Not found") from None

    @app.get("/api/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/batches")
    def list_batches() -> list[dict[str, Any]]:
        with db.session() as s:
            return [_batch_out(b, c) for b, c in service.batch_summaries(s)]

    @app.post("/api/batches", status_code=201)
    def new_batch(body: NewBatch) -> dict[str, Any]:
        name = body.name or datetime.now(UTC).strftime("Batch %Y-%m-%d %H:%M")
        with db.session() as s:
            batch = service.create_batch(s, name)
            return _batch_out(batch, service.counts([]))

    @app.get("/api/batches/{batch_id}")
    def get_batch(batch_id: str) -> dict[str, Any]:
        with db.session() as s:
            batch = s.get(Batch, _uuid(batch_id))
            if batch is None:
                raise HTTPException(404, "Batch not found")
            out = _batch_out(batch, service.counts(batch.documents))
            out["documents"] = [_doc_row(d) for d in batch.documents]
            return out

    @app.post("/api/batches/{batch_id}/documents", status_code=201)
    async def upload(batch_id: str, file: UploadFile) -> dict[str, Any]:
        bid = _uuid(batch_id)
        data = await file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(413, "PDF larger than 20 MB")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(400, "Not a PDF")

        def store() -> Document:
            with db.session() as s:
                return service.add_document(s, settings.data_dir, bid, file.filename or "upload.pdf", data)

        try:
            doc = await run_in_threadpool(store)
        except service.NotFound:
            raise HTTPException(404, "Batch not found") from None
        try:
            await run_in_threadpool(send, doc.id)
        except Exception as exc:
            with db.session() as s:
                d = s.get(Document, doc.id)
                assert d is not None
                d.status, d.error = "error", f"not queued ({type(exc).__name__})"
            raise HTTPException(503, "Queue unavailable") from None
        return _doc_row(doc)

    @app.get("/api/documents/{doc_id}")
    def get_document(doc_id: str) -> dict[str, Any]:
        with db.session() as s:
            doc = s.get(Document, _uuid(doc_id))
            if doc is None:
                raise HTTPException(404, "Document not found")
            return _doc_detail(doc)

    @app.get("/api/documents/{doc_id}/page.png")
    def page_image(doc_id: str) -> FileResponse:
        path = service.page_path(settings.data_dir, _uuid(doc_id))
        if not path.is_file():
            raise HTTPException(404, "Page image not available")
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    @app.put("/api/documents/{doc_id}/fields/{key}")
    def correct_field(doc_id: str, key: str, body: FieldCorrection) -> dict[str, Any]:
        with db.session() as s:
            try:
                doc = service.correct(s, _uuid(doc_id), key, body.value)
            except service.NotFound:
                raise HTTPException(404, "Document not found or not processed") from None
            except service.BadValue as exc:
                raise HTTPException(422, str(exc)) from None
            return _doc_detail(doc)

    @app.get("/api/batches/{batch_id}/export.xlsx")
    def export(batch_id: str) -> Response:
        bid = _uuid(batch_id)
        with tempfile.TemporaryDirectory(prefix="doc2sheet-export-") as tmp:
            out = Path(tmp) / "payslips.xlsx"
            with db.session() as s:
                batch = s.get(Batch, bid)
                if batch is None:
                    raise HTTPException(404, "Batch not found")
                name = batch.name
                service.export(s, bid, out)
            content = out.read_bytes()
        filename = f"doc2sheet-{_slug(name)}.xlsx"
        return Response(
            content, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{filename}"'}
        )

    return app
