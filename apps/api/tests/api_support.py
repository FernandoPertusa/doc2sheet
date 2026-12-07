"""Test harness for the API: SQLite in a temp dir, and a queue that processes inline.

The real queue is Dramatiq on Redis and the real OCR is the PP-OCRv6 worker; both are swapped for
in-process stand-ins here. Scans use an OCR built from the native text layer of the same payslip.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from doc2sheet_api import service
from doc2sheet_api.app import create_app
from doc2sheet_api.db import Database
from doc2sheet_api.settings import Settings
from doc2sheet_extraction.extract import Box
from doc2sheet_extraction.native import read_native
from doc2sheet_extraction.pipeline import Ocr
from fastapi.testclient import TestClient
from generate_payslips.__main__ import main as generate
from PIL import Image


@pytest.fixture(scope="session")
def payslips(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("payslips")
    assert generate(["--out", str(out), "--count", "3", "--seed", "11"]) == 0
    return out


def ocr_from(native_pdf: Path, score: Callable[[str], float] = lambda _: 0.99) -> Ocr:
    native = read_native(native_pdf)

    def ocr(image: Path) -> list[Box]:
        width, height = Image.open(image).size
        sx, sy = width / native.width, height / native.height
        return [Box(b.text, b.x0 * sx, b.y0 * sy, b.x1 * sx, b.y1 * sy, score(b.text)) for b in native.boxes]

    return ocr


class Harness:
    def __init__(self, tmp: Path) -> None:
        self.settings = Settings(database_url=f"sqlite:///{tmp}/test.db", redis_url="", data_dir=tmp / "data")
        self.ocr: Ocr | None = None
        self.queued: list[uuid.UUID] = []
        self.inline = True
        self.queue_down = False
        self._db = Database(self.settings.database_url)

    def enqueue(self, doc_id: uuid.UUID) -> None:
        if self.queue_down:
            raise ConnectionError("redis down")
        self.queued.append(doc_id)
        if self.inline:
            self.run(doc_id)

    def run(self, doc_id: uuid.UUID) -> None:
        service.process(self._db, self.settings.data_dir, doc_id, self.ocr)


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    return Harness(tmp_path)


@pytest.fixture
def client(harness: Harness) -> Iterator[TestClient]:
    with TestClient(create_app(harness.settings, harness.enqueue)) as c:
        yield c


def new_batch(client: TestClient, name: str = "test") -> str:
    res = client.post("/api/batches", json={"name": name})
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def upload(client: TestClient, batch_id: str, pdf: Path, name: str | None = None) -> dict[str, Any]:
    res = client.post(
        f"/api/batches/{batch_id}/documents",
        files={"file": (name or pdf.name, pdf.read_bytes(), "application/pdf")},
    )
    assert res.status_code == 201, res.text
    body: dict[str, Any] = res.json()
    return body


def fields(detail: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f["key"]: f for g in detail["groups"] for f in g["fields"]}
