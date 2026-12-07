"""The output workbook of BUILD-BRIEF §7: Payslips, Concepts, Bases, Review, Run log.

Amounts are real numbers with a two-decimal format, never strings; dates are dates. Every sheet has a
frozen header row, an autofilter and set column widths. An amber value is still written (the reviewer
needs it) but its cell is filled amber, its payslip is `review`, and it is listed in the Review sheet:
nothing unvalidated is presented as validated. A field a reviewer corrected stays in the Review sheet,
value read next to the correction, even once it turns green: the sheet is also the audit of what a
person changed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from doc2sheet_schemas import PayslipRecord
from doc2sheet_schemas.concepts import load_concepts
from doc2sheet_validation import Review, Status
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

AMOUNT = "#,##0.00"
RATE = "0.00"
DATE = "dd/mm/yyyy"
AMBER = PatternFill("solid", fgColor="FFE699")
BOLD = Font(bold=True)


@dataclass(frozen=True)
class Processed:
    record: PayslipRecord
    review: Review


@dataclass(frozen=True)
class RunError:
    source_file: str
    file_sha256: str
    error: str  # exception type only: a message could quote document content


Column = tuple[str, float, str | None]  # header, width, number format

PAYSLIP_COLUMNS: list[tuple[str, str | None, float, str | None]] = [
    # header, field key (None: computed), width, format
    ("company", "cif", 12, None),
    ("employee_ref", "naf", 15, None),
    ("nif", "nif", 12, None),
    ("period_from", "periodo_desde", 12, DATE),
    ("period_to", "periodo_hasta", 12, DATE),
    ("dias", "dias", 6, "0"),
    ("total_devengado", "total_devengado", 15, AMOUNT),
    ("total_deducir", "total_deducir", 14, AMOUNT),
    ("liquido", "liquido", 13, AMOUNT),
    ("base_cc", "base_cc", 12, AMOUNT),
    ("base_cp", "base_cp", 12, AMOUNT),
    ("base_irpf", "base_irpf", 12, AMOUNT),
    ("tipo_irpf", "tipo_irpf", 10, RATE),
    ("source_file", None, 28, None),
    ("page", None, 6, "0"),
    ("confidence", None, 11, RATE),
    ("validation_status", None, 17, None),
]


def _cell(value: object) -> Any:
    if isinstance(value, Decimal):
        return float(value)  # openpyxl writes numbers; exact to the cent at this magnitude
    return value


def _sheet(wb: Workbook, title: str, columns: Sequence[Column], first: bool = False) -> Worksheet:
    ws = wb.active if first else wb.create_sheet()
    assert ws is not None
    ws.title = title
    ws.append([c[0] for c in columns])
    for i, (_, width, _) in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
        ws.cell(row=1, column=i).font = BOLD
    ws.freeze_panes = "A2"
    return ws


def _append(
    ws: Worksheet, columns: Sequence[Column], values: Sequence[object], amber: set[int] | None = None
) -> None:
    amber = amber or set()
    ws.append([_cell(v) for v in values])
    row = ws.max_row
    for i, (_, _, fmt) in enumerate(columns, start=1):
        cell = ws.cell(row=row, column=i)
        if fmt and cell.value is not None:
            cell.number_format = fmt
        if i in amber:
            cell.fill = AMBER


def _finish(ws: Worksheet) -> None:
    ws.auto_filter.ref = ws.dimensions


def _kind(key: str) -> str:
    concepts = load_concepts()
    section, _, concept = key.partition(".")
    if section == "devengos" and concept in concepts.devengos:
        return str(concepts.devengos[concept][0])
    return "deduccion"


def write_workbook(items: Sequence[Processed], errors: Sequence[RunError], path: Path) -> None:
    wb = Workbook()

    cols: list[Column] = [(h, w, f) for h, _, w, f in PAYSLIP_COLUMNS]
    ws = _sheet(wb, "Payslips", cols, first=True)
    for it in items:
        values = it.record.values()
        amber = {f.key for f in it.review.fields.values() if f.status == "amber"}
        row: list[object] = []
        amber_cols: set[int] = set()
        for i, (_, key, _, _) in enumerate(PAYSLIP_COLUMNS, start=1):
            if key is not None:
                row.append(values.get(key))
                if key in amber:
                    amber_cols.add(i)
        row[13:] = [it.record.source_file, it.record.page, it.review.confidence, it.review.status]
        if it.review.status == "review":
            amber_cols.add(len(PAYSLIP_COLUMNS))
        _append(ws, cols, row, amber_cols)
    _finish(ws)

    cols = [
        ("source_file", 28, None),
        ("canonical_concept", 26, None),
        ("raw_label", 34, None),
        ("kind", 12, None),
        ("amount", 12, AMOUNT),
        ("status", 8, None),
    ]
    ws = _sheet(wb, "Concepts", cols)
    for it in items:
        for key, f in it.record.fields.items():
            if key.startswith(("devengos.", "deducciones.")) and f.effective is not None:
                status = it.review.fields[key].status if key in it.review.fields else "green"
                amber_cols = {5, 6} if status == "amber" else set()
                row = [
                    it.record.source_file,
                    key.partition(".")[2],
                    f.raw_label,
                    _kind(key),
                    f.effective,
                    status,
                ]
                _append(ws, cols, row, amber_cols)
    _finish(ws)

    cols = [
        ("source_file", 28, None),
        ("check", 6, "0"),
        ("name", 46, None),
        ("status", 8, None),
        ("base", 12, AMOUNT),
        ("rate", 8, RATE),
        ("declared", 12, AMOUNT),
        ("computed", 12, AMOUNT),
        ("delta", 10, AMOUNT),
        ("detail", 60, None),
    ]
    ws = _sheet(wb, "Bases", cols)
    for it in items:
        for c in it.review.checks:
            row = [
                it.record.source_file,
                c.id,
                c.name,
                str(c.status),
                c.base,
                c.rate,
                c.declared,
                c.computed,
                c.delta,
                c.detail,
            ]
            _append(ws, cols, row, {4} if c.status is Status.FAIL else set())
    _finish(ws)

    cols = [
        ("source_file", 28, None),
        ("page", 6, "0"),
        ("field", 30, None),
        ("value_read", 14, None),
        ("corrected_value", 15, None),
        ("confidence", 11, RATE),
        ("x0", 7, "0.0"),
        ("y0", 7, "0.0"),
        ("x1", 7, "0.0"),
        ("y1", 7, "0.0"),
        ("failed_checks", 13, None),
        ("reasons", 50, None),
    ]
    ws = _sheet(wb, "Review", cols)
    for it in items:
        for fr in sorted(it.review.fields.values(), key=lambda f: f.key):
            fv = it.record.fields.get(fr.key)
            corrected = fv is not None and fv.corrected is not None
            if fr.status != "amber" and not corrected:
                continue
            box = fv.bbox if fv and fv.bbox else (None, None, None, None)
            row = [
                it.record.source_file,
                it.record.page,
                fr.key,
                fv.value if fv else None,
                fv.corrected if fv else None,
                fv.confidence if fv else None,
                *box,
                ", ".join(str(c) for c in fr.failed_checks),
                "; ".join(fr.reasons) or "corrected by reviewer; all checks pass",
            ]
            _append(ws, cols, row)
            for col in (4, 5):  # numbers stay numbers, dates stay dates, in a mixed column
                cell = ws.cell(row=ws.max_row, column=col)
                if isinstance(cell.value, float):
                    cell.number_format = AMOUNT
                elif isinstance(cell.value, date):
                    cell.number_format = DATE
    _finish(ws)

    cols = [
        ("source_file", 28, None),
        ("file_sha256", 66, None),
        ("route", 8, None),
        ("engine", 30, None),
        ("model_version", 60, None),
        ("seconds_per_page", 16, "0.00"),
        ("deskew_degrees", 14, "0.00"),
        ("status", 8, None),
        ("error", 30, None),
    ]
    ws = _sheet(wb, "Run log", cols)
    for it in items:
        r = it.record
        row = [r.source_file, r.file_sha256, r.route, r.engine, r.engine_version, r.seconds, r.deskew_degrees]
        _append(ws, cols, [*row, "ok", None])
    for e in errors:
        _append(
            ws, cols, [e.source_file, e.file_sha256, None, None, None, None, None, "error", e.error], {8, 9}
        )
    _finish(ws)

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
