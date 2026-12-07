"""Payslip values as the extractor reports them, built from the generator (synthetic only)."""

from __future__ import annotations

from doc2sheet_schemas import ContractType, Payslip
from doc2sheet_schemas.rates import load_rates
from generate_payslips.payroll import build_payslip
from generate_payslips.scenarios import plan

RATES = load_rates(2026)


def values_of(p: Payslip) -> dict[str, object]:
    """A payslip as the extractor reports it: flat keys, typed values."""
    h, b = p.header, p.bases
    v: dict[str, object] = {
        "cif": h.cif,
        "ccc": h.ccc,
        "nif": h.nif,
        "naf": h.naf,
        "periodo_desde": h.periodo_desde,
        "periodo_hasta": h.periodo_hasta,
        "dias": h.dias,
        "grupo": h.grupo_cotizacion,
        "total_devengado": p.total_devengado,
        "total_deducir": p.total_deducir,
        "liquido": p.liquido,
        "base_cc": b.base_cc,
        "base_cp": b.base_cp,
        "base_irpf": b.base_irpf,
        "tipo_irpf": b.tipo_irpf,
    }
    if p.part_time_hours is not None:
        v["horas_jornada"] = p.part_time_hours
    v |= {f"devengos.{d.concept}": d.amount for d in p.devengos}
    v |= {f"deducciones.{d.concept}": d.amount for d in p.deducciones}
    return v


def values_of_generated(
    situation: str = "horas_extra", contract: ContractType | None = None
) -> dict[str, object]:
    for item in plan(40, 42, 2026):
        if item.situation == situation and (contract is None or item.scenario.contract == contract):
            return values_of(build_payslip(item.scenario, RATES))
    raise AssertionError(situation)
