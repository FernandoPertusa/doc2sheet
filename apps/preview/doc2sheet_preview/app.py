"""Provisional preview: one HTML page + one endpoint. No queue, no database, no Excel.

Uploads are written to a temporary directory for the duration of the request and deleted; nothing
is stored. No extracted content is ever logged: see `logsafe` and the OCR worker client.
Bound to the Tailscale IP only (see the systemd unit in deploy/).

Run: uv run uvicorn doc2sheet_preview.app:app --host <tailscale ip> --port 8090
"""

from __future__ import annotations

import base64
import io
import tempfile
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from doc2sheet_extraction.ocr import OcrError, PaddleWorker
from doc2sheet_extraction.pipeline import Ocr, OcrUnavailable, PageResult, extract_pdf
from doc2sheet_schemas.concepts import load_concepts
from doc2sheet_validation import CheckResult, Review, review
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse

from doc2sheet_preview import logsafe

MAX_BYTES = 20 * 1024 * 1024
INDEX = Path(__file__).with_name("index.html")

HEADER = [
    ("cif", "Company CIF"),
    ("ccc", "CCC"),
    ("nif", "Employee NIF"),
    ("naf", "NAF"),
    ("periodo_desde", "Period from"),
    ("periodo_hasta", "Period to"),
    ("dias", "Days"),
    ("grupo", "Grupo de cotización"),
    ("horas_jornada", "Part-time hours / month"),
]
OPTIONAL = {"horas_jornada"}  # listed only when printed
TOTALS = [
    ("total_devengado", "Total devengado"),
    ("total_deducir", "Total a deducir"),
    ("liquido", "Líquido"),
]
BASES = [
    ("base_cc", "Base de cotización CC"),
    ("base_cp", "Base de cotización AT/EP"),
    ("base_irpf", "Base IRPF"),
    ("tipo_irpf", "Tipo IRPF %"),
]


def _value(v: object) -> str:
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return f"{v:.2f}"
    return str(v)


def _kind(v: object) -> str:
    return "date" if isinstance(v, date) else "amount" if isinstance(v, Decimal) else "text"


def present(fields: dict[str, object], rev: Review | None = None) -> list[dict[str, Any]]:
    """Group fields for display. Fixed fields always listed (missing ones as null); concepts if found.
    With a review, each field carries its colour (green / amber) and the reasons for amber."""
    concepts = load_concepts()

    def row(key: str, label: str) -> dict[str, Any]:
        v = fields.get(key)
        out: dict[str, Any] = {
            "key": key,
            "label": label,
            "value": None if v is None else _value(v),
            "kind": _kind(v),
        }
        if rev is not None:
            fr = rev.fields.get(key)
            out["status"] = fr.status if fr else ("green" if v is not None else None)
            out["reasons"] = list(fr.reasons) if fr else []
        return out

    def found(prefix: str, names: list[tuple[str, str]]) -> list[dict[str, Any]]:
        return [row(f"{prefix}.{name}", label) for name, label in names if f"{prefix}.{name}" in fields]

    devengos = [(name, syn[0]) for name, (_, syn) in concepts.devengos.items()]
    deducciones = [(name, syn[0]) for name, syn in concepts.deducciones.items()]
    return [
        {
            "name": "Header",
            "fields": [row(k, label) for k, label in HEADER if k not in OPTIONAL or k in fields],
        },
        {"name": "Devengos", "fields": found("devengos", devengos)},
        {"name": "Deducciones", "fields": found("deducciones", deducciones)},
        {"name": "Totals", "fields": [row(k, label) for k, label in TOTALS]},
        {"name": "Bases", "fields": [row(k, label) for k, label in BASES]},
    ]


def _check_detail(c: CheckResult) -> str:
    """Numbers of a check, for display. Only computed figures and the payslip's own values: nothing
    here is logged."""
    if c.declared is not None and c.computed is not None and c.status == "fail":
        return f"declared {c.declared}, expected {c.computed} (delta {c.delta})"
    return str(c.detail)


def _png(result: PageResult) -> str:
    buffer = io.BytesIO()
    result.image.save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def create_app(ocr_factory: Callable[[], Ocr | None]) -> FastAPI:
    state: dict[str, Ocr | None] = {"ocr": None}

    logsafe.install()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logsafe.install()  # again: uvicorn may (re)configure its handlers after importing the app
        ocr = ocr_factory()
        state["ocr"] = ocr
        if isinstance(ocr, PaddleWorker):  # warm the model in the background; first scan waits on the lock
            threading.Thread(target=ocr.start, daemon=True).start()
        yield
        if isinstance(ocr, PaddleWorker):
            ocr.close()

    app = FastAPI(title="Doc2Sheet preview", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return INDEX.read_text(encoding="utf-8")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/extract")
    async def extract(file: UploadFile) -> dict[str, Any]:
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "PDF larger than 20 MB")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(400, "Not a PDF")

        def run() -> PageResult:
            with tempfile.TemporaryDirectory(prefix="doc2sheet-upload-") as tmp:
                path = Path(tmp) / "upload.pdf"
                path.write_bytes(data)
                return extract_pdf(path, state["ocr"])

        try:
            result = await run_in_threadpool(run)
        except (OcrUnavailable, OcrError) as exc:
            raise HTTPException(503, f"OCR unavailable ({type(exc).__name__})") from None
        except Exception as exc:  # a malformed PDF must produce a message, not a stack trace page
            raise HTTPException(422, f"Could not read this PDF ({type(exc).__name__})") from None
        rev = review(result.fields, result.extracted.confidence)
        return {
            "validation_status": rev.status,
            "checks": [
                {"id": c.id, "name": c.name, "status": str(c.status), "detail": _check_detail(c)}
                for c in rev.checks
            ],
            "route": result.route,
            "seconds": round(result.seconds, 2),
            "deskew_degrees": result.deskew_degrees,
            "image": _png(result),
            "groups": present(result.fields, rev),
        }

    return app


app = create_app(PaddleWorker.default)
