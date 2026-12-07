from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from api_support import Harness, fields, new_batch, ocr_from, upload
from fastapi.testclient import TestClient
from openpyxl import load_workbook


def _detail(client: TestClient, doc_id: str) -> dict[str, Any]:
    res = client.get(f"/api/documents/{doc_id}")
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    return body


def _sheet(content: bytes, name: str) -> list[dict[str, Any]]:
    ws = load_workbook(io.BytesIO(content))[name]
    header = [str(c.value) for c in ws[1]]
    return [dict(zip(header, row, strict=True)) for row in ws.iter_rows(min_row=2, values_only=True)]


def _put(client: TestClient, doc_id: str, key: str, value: str | None) -> Any:
    return client.put(f"/api/documents/{doc_id}/fields/{key}", json={"value": value})


def test_native_batch_is_processed_and_listed(client: TestClient, payslips: Path) -> None:
    batch = new_batch(client, "October")
    pdfs = sorted((payslips / "native").glob("*.pdf"))
    for pdf in pdfs:
        assert upload(client, batch, pdf)["status"] == "queued"
    body = client.get(f"/api/batches/{batch}").json()
    assert body["name"] == "October"
    assert body["counts"] == {"total": 3, "pending": 0, "valid": 3, "review": 0, "error": 0}
    assert [d["filename"] for d in body["documents"]] == [p.name for p in pdfs]
    assert {d["route"] for d in body["documents"]} == {"native"}
    listed = client.get("/api/batches").json()
    assert [b["id"] for b in listed] == [batch]


def test_document_detail_has_fields_boxes_checks_and_page(client: TestClient, payslips: Path) -> None:
    batch = new_batch(client)
    pdfs = sorted((payslips / "native").glob("*.pdf"))[:2]
    ids = [upload(client, batch, p)["id"] for p in pdfs]
    detail = _detail(client, ids[0])
    assert (
        detail["validation_status"] == "valid" and detail["next_id"] == ids[1] and detail["prev_id"] is None
    )
    assert [c["id"] for c in detail["checks"]] == list(range(1, 11))
    f = fields(detail)
    assert f["liquido"]["status"] == "green" and f["liquido"]["kind"] == "amount"
    x0, y0, x1, y1 = f["liquido"]["bbox"]
    assert 0 <= x0 < x1 <= 1000 and 0 <= y0 < y1 <= 1000
    page = client.get(f"/api/documents/{ids[0]}/page.png")
    assert page.status_code == 200 and page.content.startswith(b"\x89PNG")


def test_amber_field_corrected_is_persisted_and_in_review_sheet(
    client: TestClient, harness: Harness, payslips: Path
) -> None:
    """The Phase 3 acceptance path: an amber field, a correction, the workbook's Review sheet."""
    native = sorted((payslips / "native").glob("*.pdf"))[0]
    harness.ocr = ocr_from(native, score=lambda text: 0.5 if "," in text else 0.99)
    batch = new_batch(client)
    doc = upload(client, batch, payslips / "scan" / native.name)["id"]
    detail = _detail(client, doc)
    assert detail["route"] == "ocr" and detail["validation_status"] == "review"
    liquido = fields(detail)["liquido"]
    assert liquido["status"] == "amber" and liquido["reasons"][0].startswith("confidence 0.50")

    wrong = _put(client, doc, "liquido", "1.00")  # a wrong figure fails check 3: stays amber
    assert wrong.status_code == 200
    assert fields(wrong.json())["liquido"]["status"] == "amber"
    fixed = _put(client, doc, "liquido", liquido["value"])
    assert fixed.status_code == 200
    after = fields(fixed.json())["liquido"]
    assert after["status"] == "green" and after["corrected"] == liquido["value"]

    # persisted: a fresh read and the audit trail both show it
    again = _detail(client, doc)
    assert fields(again)["liquido"]["corrected"] == liquido["value"]
    assert [c["corrected"] for c in again["corrections"]] == ["1.00", liquido["value"]]

    xlsx = client.get(f"/api/batches/{batch}/export.xlsx")
    assert xlsx.status_code == 200 and "attachment" in xlsx.headers["content-disposition"]
    review = {r["field"]: r for r in _sheet(xlsx.content, "Review")}
    row = review["liquido"]
    assert f"{row['value_read']:.2f}" == liquido["value"]
    assert f"{row['corrected_value']:.2f}" == liquido["value"]
    payslip = _sheet(xlsx.content, "Payslips")[0]
    assert payslip["source_file"] == native.name


def test_correcting_every_amber_field_makes_the_payslip_valid(
    client: TestClient, harness: Harness, payslips: Path
) -> None:
    native = sorted((payslips / "native").glob("*.pdf"))[1]
    harness.ocr = ocr_from(native, score=lambda text: 0.5 if "," in text else 0.99)
    batch = new_batch(client)
    doc = upload(client, batch, payslips / "scan" / native.name)["id"]
    detail = _detail(client, doc)
    amber = [f for f in fields(detail).values() if f["status"] == "amber"]
    assert amber
    for f in amber:  # confirming the value read is a correction too
        assert _put(client, doc, f["key"], f["value"]).status_code == 200
    final = _detail(client, doc)
    assert final["validation_status"] == "valid" and final["amber_count"] == 0
    assert client.get(f"/api/batches/{batch}").json()["counts"]["valid"] == 1


def test_withdrawing_a_correction_restores_the_value_read(client: TestClient, payslips: Path) -> None:
    batch = new_batch(client)
    doc = upload(client, batch, sorted((payslips / "native").glob("*.pdf"))[0])["id"]
    assert fields(_put(client, doc, "liquido", "1.00").json())["liquido"]["status"] == "amber"
    restored = _put(client, doc, "liquido", None).json()
    assert fields(restored)["liquido"]["corrected"] is None
    assert restored["validation_status"] == "valid"


def test_bad_values_and_unknown_fields_are_422(client: TestClient, payslips: Path) -> None:
    batch = new_batch(client)
    doc = upload(client, batch, sorted((payslips / "native").glob("*.pdf"))[0])["id"]
    assert _put(client, doc, "liquido", "abc").status_code == 422
    assert _put(client, doc, "periodo_desde", "31/02/2026").status_code == 422
    assert _put(client, doc, "dias", "x").status_code == 422
    assert _put(client, doc, "not_a_field", "1").status_code == 422
    assert _put(client, doc, "devengos.dietas", "10.00").status_code == 200  # known, not read


def test_upload_rejections(client: TestClient) -> None:
    batch = new_batch(client)
    res = client.post(
        f"/api/batches/{batch}/documents", files={"file": ("x.pdf", b"hello", "application/pdf")}
    )
    assert res.status_code == 400
    missing = "00000000-0000-0000-0000-000000000000"
    res = client.post(f"/api/batches/{missing}/documents", files={"file": ("x.pdf", b"%PDF-1.7", "x")})
    assert res.status_code == 404
    assert client.get("/api/batches/not-a-uuid").status_code == 404
    assert client.get(f"/api/documents/{missing}").status_code == 404


def test_unreadable_pdf_is_an_error_row_with_type_only(client: TestClient) -> None:
    batch = new_batch(client)
    res = client.post(
        f"/api/batches/{batch}/documents", files={"file": ("bad.pdf", b"%PDF-1.7 garbage", "application/pdf")}
    )
    doc = res.json()["id"]
    detail = _detail(client, doc)
    assert detail["status"] == "error" and detail["error"] and " " not in detail["error"]
    log = _sheet(client.get(f"/api/batches/{batch}/export.xlsx").content, "Run log")
    assert log[0]["status"] == "error" and log[0]["error"] == detail["error"]


def test_scan_without_ocr_is_an_error(client: TestClient, payslips: Path) -> None:
    batch = new_batch(client)
    doc = upload(client, batch, sorted((payslips / "scan").glob("*.pdf"))[0])["id"]
    assert _detail(client, doc)["error"] == "OcrUnavailable"


def test_pending_documents_are_logged_not_exported(
    client: TestClient, harness: Harness, payslips: Path
) -> None:
    harness.inline = False
    batch = new_batch(client)
    doc = upload(client, batch, sorted((payslips / "native").glob("*.pdf"))[0])["id"]
    assert client.get(f"/api/batches/{batch}").json()["counts"]["pending"] == 1
    assert _detail(client, doc)["groups"] == []
    log = _sheet(client.get(f"/api/batches/{batch}/export.xlsx").content, "Run log")
    assert log[0]["error"] == "not processed (queued)"
    harness.run(harness.queued[0])
    assert _detail(client, doc)["status"] == "done"


def test_queue_down_is_503_and_marks_the_document(
    client: TestClient, harness: Harness, payslips: Path
) -> None:
    harness.queue_down = True
    batch = new_batch(client)
    pdf = sorted((payslips / "native").glob("*.pdf"))[0]
    res = client.post(f"/api/batches/{batch}/documents", files={"file": (pdf.name, pdf.read_bytes(), "x")})
    assert res.status_code == 503
    doc = client.get(f"/api/batches/{batch}").json()["documents"][0]
    assert doc["status"] == "error" and doc["error"] == "not queued (ConnectionError)"
