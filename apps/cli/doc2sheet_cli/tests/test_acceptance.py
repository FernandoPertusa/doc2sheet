"""Phase 2 acceptance: 20 generated payslips in, a correct workbook out, every planted error caught.

Native PDFs run the real cascade end to end. Scans use a stand-in OCR built from the native text layer
(the real PP-OCRv6 worker is too slow for the test suite; it is exercised in the manual acceptance run).
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from doc2sheet_cli.__main__ import main, run
from doc2sheet_extraction.extract import Box
from doc2sheet_extraction.native import read_native
from doc2sheet_extraction.record import sha256
from doc2sheet_schemas import Payslip
from generate_payslips.__main__ import main as generate
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from PIL import Image

SHEETS = ["Payslips", "Concepts", "Bases", "Review", "Run log"]


def _generate(out: Path, *extra: str) -> dict[str, dict[str, Any]]:
    assert generate(["--out", str(out), "--count", "20", "--seed", "42", "--layouts", "all", *extra]) == 0
    return {f.stem: json.loads(f.read_text()) for f in sorted((out / "truth").glob("*.json"))}


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, dict[str, Any]]]:
    out = tmp_path_factory.mktemp("clean")
    truths = _generate(out)
    run(out / "native", out / "payslips.xlsx", ocr=None)
    return out, truths


@pytest.fixture(scope="module")
def planted(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, dict[str, Any]]]:
    out = tmp_path_factory.mktemp("planted")
    truths = _generate(out, "--plant-errors")
    run(out / "native", out / "payslips.xlsx", ocr=None)
    return out, truths


def _rows(ws: Worksheet) -> list[dict[str, Any]]:
    header = [str(c.value) for c in ws[1]]
    return [dict(zip(header, row, strict=True)) for row in ws.iter_rows(min_row=2, values_only=True)]


def _day(value: object) -> date:
    return value.date() if isinstance(value, datetime) else value  # type: ignore[return-value]


def _money(value: object) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def test_workbook_has_the_five_sheets_formatted(clean: tuple[Path, dict[str, dict[str, Any]]]) -> None:
    out, _ = clean
    wb = load_workbook(out / "payslips.xlsx")
    assert wb.sheetnames == SHEETS
    for name in SHEETS:
        ws = wb[name]
        assert ws.freeze_panes == "A2", name
        assert ws.auto_filter.ref == ws.dimensions, name
        letters = [get_column_letter(i) for i in range(1, ws.max_column + 1)]
        assert all(ws.column_dimensions[letter].width for letter in letters), name
    ws = wb["Payslips"]
    for cell in ws["G"][1:] + ws["I"][1:]:  # total_devengado, liquido
        assert cell.data_type == "n" and cell.number_format == "#,##0.00"
    assert all(c.is_date and c.number_format == "dd/mm/yyyy" for c in ws["D"][1:])


def test_twenty_payslips_in_a_correct_workbook_out(clean: tuple[Path, dict[str, dict[str, Any]]]) -> None:
    out, truths = clean
    wb = load_workbook(out / "payslips.xlsx")
    rows = {Path(r["source_file"]).stem: r for r in _rows(wb["Payslips"])}
    assert set(rows) == set(truths) and len(rows) == 20
    for pid, truth in truths.items():
        p, r = Payslip.model_validate(truth["payslip"]), rows[pid]
        h, b = p.header, p.bases
        assert (r["company"], r["employee_ref"], r["nif"]) == (h.cif, h.naf, h.nif), pid
        assert (_day(r["period_from"]), _day(r["period_to"]), r["dias"]) == (
            h.periodo_desde,
            h.periodo_hasta,
            h.dias,
        )
        expected = {
            "total_devengado": p.total_devengado,
            "total_deducir": p.total_deducir,
            "liquido": p.liquido,
            "base_cc": b.base_cc,
            "base_cp": b.base_cp,
            "base_irpf": b.base_irpf,
            "tipo_irpf": b.tipo_irpf,
        }
        assert {k: _money(r[k]) for k in expected} == expected, (pid, truth["layout"])
        assert (r["validation_status"], r["confidence"], r["page"]) == ("valid", 1.0, 1), pid

    concepts = _rows(wb["Concepts"])
    for pid, truth in truths.items():
        p = Payslip.model_validate(truth["payslip"])
        got = {
            (c["canonical_concept"], c["raw_label"], _money(c["amount"]))
            for c in concepts
            if c["source_file"] == f"{pid}.pdf"
        }
        lines = [(d.concept, d.raw_label, d.amount) for d in p.devengos]
        lines += [(d.concept, d.raw_label, d.amount) for d in p.deducciones]
        upper = truth["layout"] in ("compact", "abbrev")
        want = {(c, label.upper() if upper else label, amount) for c, label, amount in lines}
        assert got == want, pid

    bases = _rows(wb["Bases"])
    assert len(bases) == 200 and {b["status"] for b in bases} == {"pass"}
    assert _rows(wb["Review"]) == []
    log = {r["source_file"]: r for r in _rows(wb["Run log"])}
    assert all(log[f"{pid}.pdf"]["file_sha256"] == sha256(out / "native" / f"{pid}.pdf") for pid in truths)
    assert {r["route"] for r in log.values()} == {"native"} and {r["status"] for r in log.values()} == {"ok"}


def test_every_planted_error_is_caught(planted: tuple[Path, dict[str, dict[str, Any]]]) -> None:
    out, truths = planted
    wb = load_workbook(out / "payslips.xlsx")
    status = {Path(r["source_file"]).stem: r["validation_status"] for r in _rows(wb["Payslips"])}
    failed: dict[str, set[int]] = {pid: set() for pid in truths}
    for b in _rows(wb["Bases"]):
        if b["status"] == "fail":
            failed[Path(b["source_file"]).stem].add(b["check"])
    review = _rows(wb["Review"])
    caught = set()
    for pid, truth in truths.items():
        check = truth["planted_check"]
        if check is None:
            assert status[pid] == "valid" and failed[pid] == set(), pid
            continue
        assert status[pid] == "review" and failed[pid] == {check}, (pid, check, failed[pid])
        flagged = [
            r
            for r in review
            if r["source_file"] == f"{pid}.pdf" and str(check) in str(r["failed_checks"]).split(", ")
        ]
        assert flagged, (pid, check)
        caught.add(check)
    assert caught == set(range(1, 11))


def test_scans_go_through_ocr_and_land_in_the_same_workbook(tmp_path: Path) -> None:
    truths = _generate(tmp_path)
    folder = tmp_path / "mixed"
    folder.mkdir()
    ids = sorted(truths)[:6]
    for pid in ids[:3]:
        (folder / f"{pid}.pdf").write_bytes((tmp_path / "native" / f"{pid}.pdf").read_bytes())
    for pid in ids[3:]:
        (folder / f"{pid}.pdf").write_bytes((tmp_path / "scan" / f"{pid}.pdf").read_bytes())

    def ocr(image: Path) -> list[Box]:  # stand-in engine: the matching native page's words, scaled
        width, height = Image.open(image).size
        native = read_native(tmp_path / "native" / f"{current[0]}.pdf")
        sx, sy = width / native.width, height / native.height
        return [Box(b.text, b.x0 * sx, b.y0 * sy, b.x1 * sx, b.y1 * sy, 0.97) for b in native.boxes]

    current = [""]
    items: list[Any] = []
    for pid in ids:
        current[0] = pid
        sub = tmp_path / "one" / pid
        sub.mkdir(parents=True)
        (sub / f"{pid}.pdf").write_bytes((folder / f"{pid}.pdf").read_bytes())
        done, errors = run(sub, sub / "out.xlsx", ocr)
        assert errors == []
        items += done
    routes = {it.record.source_file: it.record.route for it in items}
    assert routes == {f"{p}.pdf": "native" for p in ids[:3]} | {f"{p}.pdf": "ocr" for p in ids[3:]}
    assert all(it.review.status == "valid" for it in items)
    assert all(
        it.record.confidence()["liquido"] == (0.97 if it.record.route == "ocr" else 1.0) for it in items
    )


def test_unreadable_and_scan_without_ocr_are_logged_not_fatal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    truths = _generate(tmp_path)
    folder = tmp_path / "in"
    folder.mkdir()
    pid = sorted(truths)[0]
    (folder / "a.pdf").write_bytes((tmp_path / "native" / f"{pid}.pdf").read_bytes())
    (folder / "b.pdf").write_bytes((tmp_path / "scan" / f"{pid}.pdf").read_bytes())
    (folder / "c.pdf").write_bytes(b"%PDF-1.7 broken")
    (folder / "notes.txt").write_text("ignored")
    assert main(["run", str(folder), "--out", str(tmp_path / "o.xlsx"), "--no-ocr"]) == 0
    assert "3 PDFs: 1 valid, 0 to review, 2 unreadable" in capsys.readouterr().out
    log = {r["source_file"]: r for r in _rows(load_workbook(tmp_path / "o.xlsx")["Run log"])}
    assert (log["a.pdf"]["status"], log["b.pdf"]["error"], log["c.pdf"]["status"]) == (
        "ok",
        "OcrUnavailable",
        "error",
    )
