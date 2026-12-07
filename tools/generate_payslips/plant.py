"""Deliberately broken payslips: one planted error per §6 check, for the validation engine's tests.

Each plant breaks exactly one check and keeps the other nine true: when a deduction is changed, the
totals and the líquido are moved with it, so only the base x rate relation is wrong. The generator
never writes these unless asked (`--plant-errors`), and marks them in the ground truth.
"""

from __future__ import annotations

from decimal import Decimal

from doc2sheet_schemas import Payslip
from doc2sheet_schemas.rates import Rates

from generate_payslips.payroll import pct

CHECKS = tuple(range(1, 11))


def _deduction(p: Payslip, concept: str, delta: Decimal) -> Payslip:
    deducciones = tuple(
        d.model_copy(update={"amount": d.amount + delta}) if d.concept == concept else d
        for d in p.deducciones
    )
    return p.model_copy(
        update={
            "deducciones": deducciones,
            "total_deducir": p.total_deducir + delta,
            "liquido": p.liquido - delta,
        }
    )


def plant(p: Payslip, check: int, rates: Rates) -> Payslip:
    if check == 1:  # a devengo line that does not add up to the total
        first, *rest = p.devengos
        broken = first.model_copy(update={"amount": first.amount + Decimal("12.34")})
        return p.model_copy(update={"devengos": (broken, *rest)})
    if check == 2:  # total a deducir off, líquido consistent with it
        return p.model_copy(update={"total_deducir": p.total_deducir + 5, "liquido": p.liquido - 5})
    if check == 3:
        return p.model_copy(update={"liquido": p.liquido + 1})
    if check == 4:
        return _deduction(p, "contingencias_comunes", Decimal("0.50"))
    if check == 5:  # 3 € is more than the indefinido/temporal gap at any base up to the tope
        return _deduction(p, "desempleo", Decimal("3.00"))
    if check == 6:
        return _deduction(p, "formacion_profesional", Decimal("0.50"))
    if check == 7:
        return _deduction(p, "mei", Decimal("0.50"))
    if check == 8:
        return _deduction(p, "irpf", Decimal("0.50"))
    if check == 9:  # base above the tope, with CC and MEI recomputed on it so checks 4 and 7 hold
        base = rates.max_base_monthly + Decimal("100.00")
        worker = {"contingencias_comunes": rates.contingencias_comunes.worker, "mei": rates.mei.worker}
        deducciones = tuple(
            d.model_copy(update={"base": base, "amount": pct(base, worker[d.concept])})
            if d.concept in worker
            else d
            for d in p.deducciones
        )
        delta = sum(
            (n.amount - o.amount for n, o in zip(deducciones, p.deducciones, strict=True)), Decimal(0)
        )
        return p.model_copy(
            update={
                "bases": p.bases.model_copy(update={"base_cc": base}),
                "deducciones": deducciones,
                "total_deducir": p.total_deducir + delta,
                "liquido": p.liquido - delta,
            }
        )
    if check == 10:  # a full month printed with 27 days
        return p.model_copy(update={"header": p.header.model_copy(update={"dias": 27})})
    raise ValueError(f"no check {check}")
