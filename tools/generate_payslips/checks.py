"""Generator self-check: the §6 arithmetic a generated payslip must satisfy exactly.

This is a guard for the generator, not the product's validation engine (packages/validation,
Phase 2), which must work on extracted values with tolerance and report pass/fail/n.a. per check.
"""

from __future__ import annotations

from decimal import Decimal

from doc2sheet_schemas import Payslip
from doc2sheet_schemas.rates import Rates

from generate_payslips.payroll import pct


def arithmetic_errors(p: Payslip, rates: Rates) -> list[str]:
    errors: list[str] = []
    b = p.bases

    def expect(name: str, actual: Decimal | None, expected: Decimal) -> None:
        if actual != expected:
            errors.append(f"{name}: {actual} != {expected}")

    expect("sum(devengos)", p.total_devengado, sum((d.amount for d in p.devengos), Decimal(0)))
    expect("sum(deducciones)", p.total_deducir, sum((d.amount for d in p.deducciones), Decimal(0)))
    expect("liquido", p.liquido, p.total_devengado - p.total_deducir)

    def amount(concept: str) -> Decimal | None:
        d = p.deduccion(concept)
        return d.amount if d else None

    expect(
        "contingencias_comunes",
        amount("contingencias_comunes"),
        pct(b.base_cc, rates.contingencias_comunes.worker),
    )
    if p.contract_type is not None:
        expect("desempleo", amount("desempleo"), pct(b.base_cp, rates.desempleo[p.contract_type].worker))
    expect(
        "formacion_profesional",
        amount("formacion_profesional"),
        pct(b.base_cp, rates.formacion_profesional.worker),
    )
    expect("mei", amount("mei"), pct(b.base_cc, rates.mei.worker))
    expect("irpf", amount("irpf"), pct(b.base_irpf, b.tipo_irpf))

    group = rates.groups[p.header.grupo_cotizacion]
    if p.part_time_hours is None and not group.min <= b.base_cc <= group.max:
        errors.append(f"base_cc {b.base_cc} outside [{group.min}, {group.max}]")
    if b.base_cc > rates.max_base_monthly or b.base_cp > rates.max_base_monthly:
        errors.append("base above tope máximo")
    if p.header.dias != 30 and p.header.dias != (p.header.periodo_hasta - p.header.periodo_desde).days + 1:
        errors.append(f"dias {p.header.dias} inconsistent with period")
    return errors
