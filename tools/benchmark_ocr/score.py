"""Ground-truth fields of a payslip and how an extraction scores against them."""

from __future__ import annotations

from dataclasses import dataclass

from doc2sheet_extraction.extract import Extracted
from doc2sheet_schemas import Payslip

HEADER_FIELDS = ("cif", "ccc", "nif", "naf", "periodo_desde", "periodo_hasta", "dias")


def truth_fields(p: Payslip) -> dict[str, object]:
    h, b = p.header, p.bases
    fields: dict[str, object] = {
        "cif": h.cif,
        "ccc": h.ccc,
        "nif": h.nif,
        "naf": h.naf,
        "periodo_desde": h.periodo_desde,
        "periodo_hasta": h.periodo_hasta,
        "dias": h.dias,
        "total_devengado": p.total_devengado,
        "total_deducir": p.total_deducir,
        "liquido": p.liquido,
        "base_cc": b.base_cc,
        "base_cp": b.base_cp,
        "base_irpf": b.base_irpf,
        "tipo_irpf": b.tipo_irpf,
    }
    fields |= {f"devengos.{d.concept}": d.amount for d in p.devengos}
    fields |= {f"deducciones.{d.concept}": d.amount for d in p.deducciones}
    return fields


def group_of(key: str) -> str:
    if key in HEADER_FIELDS:
        return "header"
    if key.startswith(("devengos.", "deducciones.")):
        return "concepts"
    return "totals_bases"


@dataclass(frozen=True)
class FieldScore:
    key: str
    expected: object
    found: object
    correct: bool


def score(p: Payslip, extracted: Extracted) -> list[FieldScore]:
    out = []
    for key, expected in truth_fields(p).items():
        found = extracted.fields.get(key)
        out.append(FieldScore(key, expected, found, found == expected))
    return out


def value_strings(p: Payslip, thousands: bool) -> list[str]:
    """How the payslip's values are printed: used for engine-level token recall (OCR quality only)."""
    from generate_payslips.render import es, rate

    amounts = [d.amount for d in p.devengos] + [d.amount for d in p.deducciones]
    amounts += [
        p.total_devengado,
        p.total_deducir,
        p.liquido,
        p.bases.base_cc,
        p.bases.base_cp,
        p.bases.base_irpf,
    ]
    h = p.header
    return [es(a, thousands) for a in amounts] + [rate(p.bases.tipo_irpf), h.nif, h.cif, h.naf, h.ccc]
