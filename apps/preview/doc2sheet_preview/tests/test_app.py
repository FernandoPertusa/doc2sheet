from __future__ import annotations

from pathlib import Path

import pytest
from doc2sheet_extraction.extract import Box
from doc2sheet_extraction.native import read_native
from doc2sheet_preview.app import create_app
from fastapi.testclient import TestClient
from generate_payslips.__main__ import main as generate
from PIL import Image


@pytest.fixture(scope="module")
def batch(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("preview")
    assert generate(["--out", str(out), "--count", "2", "--seed", "11"]) == 0
    return out


def _fake_ocr_from(native_pdf: Path):  # type: ignore[no-untyped-def]
    native = read_native(native_pdf)

    def ocr(image: Path) -> list[Box]:
        width, height = Image.open(image).size
        sx, sy = width / native.width, height / native.height
        return [Box(b.text, b.x0 * sx, b.y0 * sy, b.x1 * sx, b.y1 * sy) for b in native.boxes]

    return ocr


def _post(client: TestClient, pdf: Path) -> dict[str, object]:
    res = client.post("/api/extract", files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
    assert res.status_code == 200, res.text
    body: dict[str, object] = res.json()
    return body


def _fields(body: dict[str, object]) -> dict[str, object]:
    groups = body["groups"]
    assert isinstance(groups, list)
    return {f["key"]: f["value"] for g in groups for f in g["fields"]}


def test_index_page_is_served() -> None:
    with TestClient(create_app(lambda: None)) as client:
        res = client.get("/")
        assert res.status_code == 200 and "Doc2Sheet" in res.text


def test_native_pdf_returns_page_image_and_grouped_fields(batch: Path) -> None:
    pdf = sorted((batch / "native").glob("*.pdf"))[0]
    with TestClient(create_app(lambda: None)) as client:
        body = _post(client, pdf)
    assert body["route"] == "native"
    assert str(body["image"]).startswith("data:image/png;base64,")
    fields = _fields(body)
    assert fields["liquido"] is not None and fields["nif"] is not None
    assert any(k.startswith("devengos.") for k in fields) and any(
        k.startswith("deducciones.") for k in fields
    )


def test_scan_uses_ocr_and_matches_native(batch: Path) -> None:
    native_pdf = sorted((batch / "native").glob("*.pdf"))[0]
    with TestClient(create_app(lambda: _fake_ocr_from(native_pdf))) as client:
        scan = _post(client, batch / "scan" / native_pdf.name)
        native = _post(client, native_pdf)
    assert scan["route"] == "ocr"
    assert _fields(scan) == _fields(native)


def test_scan_without_ocr_is_503(batch: Path) -> None:
    pdf = sorted((batch / "scan").glob("*.pdf"))[0]
    with TestClient(create_app(lambda: None)) as client:
        res = client.post("/api/extract", files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
    assert res.status_code == 503


def test_non_pdf_is_rejected() -> None:
    with TestClient(create_app(lambda: None)) as client:
        res = client.post("/api/extract", files={"file": ("x.pdf", b"hello", "application/pdf")})
    assert res.status_code == 400


def test_broken_pdf_is_422() -> None:
    with TestClient(create_app(lambda: None)) as client:
        res = client.post("/api/extract", files={"file": ("x.pdf", b"%PDF-1.7 garbage", "application/pdf")})
    assert res.status_code == 422


def test_fields_carry_green_or_amber_and_the_ten_checks(batch: Path) -> None:
    pdf = sorted((batch / "native").glob("*.pdf"))[0]
    with TestClient(create_app(lambda: None)) as client:
        body = _post(client, pdf)
    assert body["validation_status"] == "valid"
    checks = body["checks"]
    assert isinstance(checks, list) and [c["id"] for c in checks] == list(range(1, 11))
    assert {c["status"] for c in checks} == {"pass"}
    groups = body["groups"]
    assert isinstance(groups, list)
    assert {f["status"] for g in groups for f in g["fields"]} == {"green"}


def test_low_ocr_confidence_turns_fields_amber(batch: Path) -> None:
    native_pdf = sorted((batch / "native").glob("*.pdf"))[0]
    base = _fake_ocr_from(native_pdf)

    def shaky(image: Path) -> list[Box]:
        return [Box(b.text, b.x0, b.y0, b.x1, b.y1, 0.5 if b.text.count(",") else 0.99) for b in base(image)]

    with TestClient(create_app(lambda: shaky)) as client:
        body = _post(client, batch / "scan" / native_pdf.name)
    assert body["validation_status"] == "review"
    groups = body["groups"]
    assert isinstance(groups, list)
    liquido = next(f for g in groups for f in g["fields"] if f["key"] == "liquido")
    assert liquido["status"] == "amber" and liquido["reasons"][0].startswith("confidence 0.50")
