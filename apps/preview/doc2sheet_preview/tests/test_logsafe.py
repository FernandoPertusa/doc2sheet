"""No extracted content in the service logs: canary values from a synthetic payslip must never appear."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from doc2sheet_extraction.extract import Box
from doc2sheet_extraction.ocr import OcrError
from doc2sheet_preview import logsafe
from doc2sheet_preview.app import create_app
from fastapi.testclient import TestClient
from generate_payslips.__main__ import main as generate

CANARY = "CANARY-12345678Z"


@pytest.fixture(scope="module")
def batch(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("logsafe")
    assert generate(["--out", str(out), "--count", "1", "--seed", "7"]) == 0
    return out


def _truth(batch: Path) -> list[str]:
    """Values that must not leak: the identifiers and amounts of the generated payslip."""
    data = json.loads(next((batch / "truth").glob("*.json")).read_text(encoding="utf-8"))
    text = json.dumps(data, ensure_ascii=False)
    keys = ("nif", "naf", "ccc", "cif", "liquido", "total_devengado")
    values = [str(v) for k, v in _walk(data) if k in keys and v]
    assert values, f"no canary values found in ground truth: {text[:200]}"
    return values


def _walk(obj: object) -> list[tuple[str, object]]:
    found: list[tuple[str, object]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.append((k, v))
            found.extend(_walk(v))
    elif isinstance(obj, list):
        for v in obj:
            found.extend(_walk(v))
    return found


def _upload(client: TestClient, pdf: Path) -> int:
    res = client.post("/api/extract", files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
    return res.status_code


def test_extraction_logs_no_content(
    batch: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    pdf = next((batch / "native").glob("*.pdf"))
    with TestClient(create_app(lambda: None)) as client:
        assert _upload(client, pdf) == 200
    out, err = capfd.readouterr()
    logged = caplog.text + out + err
    for value in _truth(batch):
        assert value not in logged


def test_ocr_error_with_content_is_not_logged_or_returned(
    batch: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    def leaky_ocr(_: Path) -> list[Box]:
        raise OcrError(f"could not parse {CANARY}")

    caplog.set_level(logging.DEBUG)
    pdf = next((batch / "scan").glob("*.pdf"))
    with TestClient(create_app(lambda: leaky_ocr)) as client:
        res = client.post("/api/extract", files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
    assert res.status_code == 503 and CANARY not in res.text
    out, err = capfd.readouterr()
    assert CANARY not in caplog.text + out + err


def test_unexpected_error_with_content_is_not_logged(
    batch: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    def crashing_ocr(_: Path) -> list[Box]:
        raise ValueError(f"bad amount {CANARY}")

    caplog.set_level(logging.DEBUG)
    pdf = next((batch / "scan").glob("*.pdf"))
    with TestClient(create_app(lambda: crashing_ocr)) as client:
        res = client.post("/api/extract", files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
    assert res.status_code == 422 and CANARY not in res.text
    out, err = capfd.readouterr()
    assert CANARY not in caplog.text + out + err


def test_filter_strips_exception_message_and_traceback() -> None:
    record = logging.LogRecord("uvicorn.error", logging.ERROR, __file__, 1, "Exception in %s", ("app",), None)
    try:
        raise ValueError(CANARY)
    except ValueError:
        import sys

        record.exc_info = sys.exc_info()
    assert logsafe.ContentFreeFilter().filter(record)
    rendered = logging.Formatter().format(record)
    assert CANARY not in rendered
    assert "Exception in app" in rendered and "ValueError" in rendered


def test_install_covers_handlers_added_before_it() -> None:
    handler = logging.StreamHandler()
    logger = logging.getLogger("uvicorn.error")
    logger.addHandler(handler)
    try:
        logsafe.install()
        logsafe.install()
        assert sum(isinstance(f, logsafe.ContentFreeFilter) for f in handler.filters) == 1
    finally:
        logger.removeHandler(handler)


def test_document_parsers_are_silenced_even_at_debug(caplog: pytest.LogCaptureFixture) -> None:
    logsafe.install()
    caplog.set_level(logging.DEBUG)
    for name in logsafe.SILENCED:
        logging.getLogger(f"{name}.sub").debug("token %s", CANARY)
        logging.getLogger(name).error("token %s", CANARY)
    assert CANARY not in caplog.text
