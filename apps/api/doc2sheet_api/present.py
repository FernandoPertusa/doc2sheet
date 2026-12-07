"""Shape a payslip record and its review for the review screen.

Fixed fields are always listed (missing ones with a null value, so a reviewer can type them in);
concept lines only when found. Labels for concepts come from config/concepts.yaml.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from doc2sheet_schemas import PayslipRecord
from doc2sheet_schemas.concepts import load_concepts
from doc2sheet_schemas.record import field_type
from doc2sheet_validation import CheckResult, Review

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
KINDS = {date: "date", int: "integer", str: "text", Decimal: "amount"}


def as_text(v: object) -> str | None:
    if v is None:
        return None
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return f"{v:.2f}"
    return str(v)


def labels() -> dict[str, str]:
    concepts = load_concepts()
    out = dict(HEADER + TOTALS + BASES)
    out.update({f"devengos.{name}": syn[0] for name, (_, syn) in concepts.devengos.items()})
    out.update({f"deducciones.{name}": syn[0] for name, syn in concepts.deducciones.items()})
    return out


def groups(record: PayslipRecord, rev: Review) -> list[dict[str, Any]]:
    concepts = load_concepts()

    def row(key: str, label: str) -> dict[str, Any]:
        fv = record.fields.get(key)
        fr = rev.fields.get(key)
        value = fv.value if fv else None
        corrected = fv.corrected if fv else None
        effective = corrected if corrected is not None else value
        return {
            "key": key,
            "label": label,
            "kind": KINDS[field_type(key)],
            "value": as_text(value),
            "corrected": as_text(corrected),
            "raw_label": fv.raw_label if fv else None,
            "bbox": list(fv.bbox) if fv and fv.bbox else None,
            "confidence": fv.confidence if fv and value is not None else None,
            "status": fr.status if fr else ("green" if effective is not None else None),
            "reasons": list(fr.reasons) if fr else [],
        }

    def found(prefix: str, names: list[tuple[str, str]]) -> list[dict[str, Any]]:
        return [row(f"{prefix}.{n}", label) for n, label in names if f"{prefix}.{n}" in record.fields]

    devengos = [(name, syn[0]) for name, (_, syn) in concepts.devengos.items()]
    deducciones = [(name, syn[0]) for name, syn in concepts.deducciones.items()]
    return [
        {
            "name": "Header",
            "fields": [row(k, label) for k, label in HEADER if k not in OPTIONAL or k in record.fields],
        },
        {"name": "Devengos", "fields": found("devengos", devengos)},
        {"name": "Deducciones", "fields": found("deducciones", deducciones)},
        {"name": "Totals", "fields": [row(k, label) for k, label in TOTALS]},
        {"name": "Bases", "fields": [row(k, label) for k, label in BASES]},
    ]


def check_detail(c: CheckResult) -> str:
    if c.declared is not None and c.computed is not None and c.status == "fail":
        return f"declared {c.declared}, expected {c.computed} (delta {c.delta})"
    return str(c.detail)


def checks(rev: Review) -> list[dict[str, Any]]:
    return [
        {"id": c.id, "name": c.name, "status": str(c.status), "detail": check_detail(c), "fields": c.fields}
        for c in rev.checks
    ]
