"""Compute a synthetic payslip from a scenario, using only config/rates/<year>.yaml.

Modelling choices (synthetic data; the §6 checks verify arithmetic, not labour law):
- Two pagas extra (June, December) of salario base + antigüedad, not prorated in pay; their
  monthly prorrata is added to base_cc every month.
- base_cc = salarial fixed pay + prorrata pagas + plus transporte (cotizable), clamped to the
  group min/max (part-time: hours x hourly minimum).
- base_cp = base_cc + horas extra, capped at the max base.
- Dietas are exempt: excluded from bases and from base_irpf.
- Horas extra carry the additional contribution at the "resto" rate (not fuerza mayor).
- Every deduction is rounded half-up to the cent, as payroll software prints them.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from doc2sheet_schemas import (
    Bases,
    ContractType,
    Deduccion,
    Devengo,
    DevengoKind,
    Header,
    Payslip,
)
from doc2sheet_schemas.rates import Rates

CENT = Decimal("0.01")
HUNDRED = Decimal(100)
PAGAS_EXTRA_MONTHS = (6, 12)


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def pct(base: Decimal, rate: Decimal) -> Decimal:
    return money(base * rate / HUNDRED)


@dataclass(frozen=True)
class Employer:
    name: str
    cif: str
    ccc: str
    address: str


@dataclass(frozen=True)
class Worker:
    name: str
    nif: str
    naf: str
    categoria: str
    grupo: int
    antiguedad: date


@dataclass(frozen=True)
class Scenario:
    employer: Employer
    worker: Worker
    year: int
    month: int
    contract: ContractType
    salario_base: Decimal  # full-time monthly
    tipo_irpf: Decimal
    plus_convenio: Decimal = Decimal(0)
    antiguedad: Decimal = Decimal(0)
    complemento_puesto: Decimal = Decimal(0)
    plus_transporte: Decimal = Decimal(0)
    dietas: Decimal = Decimal(0)
    horas_extra_horas: Decimal = Decimal(0)
    horas_extra_precio: Decimal = Decimal(0)
    part_time_fraction: Decimal | None = None  # e.g. 0.5; None = full time
    labels: dict[str, str] = field(default_factory=dict)  # canonical concept -> printed label

    @property
    def is_part_time(self) -> bool:
        return self.part_time_fraction is not None


def _label(s: Scenario, concept: str) -> str:
    return s.labels[concept]


def part_time_hours(s: Scenario) -> Decimal | None:
    """Hours worked in the month: 40 h/week full time, 52/12 weeks per month, scaled."""
    if s.part_time_fraction is None:
        return None
    return money(Decimal(40) * Decimal(52) / Decimal(12) * s.part_time_fraction)


def build_payslip(s: Scenario, rates: Rates) -> Payslip:
    if rates.year != s.year:
        raise ValueError(f"rates for {rates.year} used for a {s.year} payslip")
    group = rates.groups[s.worker.grupo]
    if group.period != "month":
        raise ValueError("generator models monthly contribution groups (1-7) only")

    fraction = s.part_time_fraction or Decimal(1)
    fixed = {
        "salario_base": money(s.salario_base * fraction),
        "plus_convenio": money(s.plus_convenio * fraction),
        "antiguedad": money(s.antiguedad * fraction),
        "complemento_puesto": money(s.complemento_puesto * fraction),
    }
    devengos = [
        Devengo(concept=c, raw_label=_label(s, c), kind=DevengoKind.SALARIAL, amount=a)
        for c, a in fixed.items()
        if a > 0
    ]

    horas_extra = money(s.horas_extra_horas * s.horas_extra_precio)
    if horas_extra > 0:
        devengos.append(
            Devengo(
                concept="horas_extra",
                raw_label=_label(s, "horas_extra"),
                kind=DevengoKind.SALARIAL,
                amount=horas_extra,
                units=s.horas_extra_horas,
                price=s.horas_extra_precio,
            )
        )

    paga = fixed["salario_base"] + fixed["antiguedad"]
    if s.month in PAGAS_EXTRA_MONTHS:
        devengos.append(
            Devengo(
                concept="paga_extra",
                raw_label=_label(s, "paga_extra"),
                kind=DevengoKind.SALARIAL,
                amount=paga,
            )
        )

    for concept, amount in (("plus_transporte", s.plus_transporte), ("dietas", s.dietas)):
        if amount > 0:
            devengos.append(
                Devengo(
                    concept=concept,
                    raw_label=_label(s, concept),
                    kind=DevengoKind.NO_SALARIAL,
                    amount=money(amount),
                )
            )

    # Bases
    prorrata = money(paga * len(PAGAS_EXTRA_MONTHS) / 12)
    raw_cc = sum(fixed.values(), Decimal(0)) + prorrata + money(s.plus_transporte)
    hours = part_time_hours(s)
    minimum = money(hours * rates.part_time_min_per_hour[s.worker.grupo]) if hours else group.min
    base_cc = min(max(raw_cc, minimum), group.max)
    base_cp = min(base_cc + horas_extra, rates.max_base_monthly)
    total_devengado = sum((d.amount for d in devengos), Decimal(0))
    base_irpf = total_devengado - money(s.dietas)

    cc, mei, fp = rates.contingencias_comunes.worker, rates.mei.worker, rates.formacion_profesional.worker
    desempleo = rates.desempleo[s.contract].worker
    deducciones = [
        Deduccion(
            concept="contingencias_comunes",
            raw_label=_label(s, "contingencias_comunes"),
            base=base_cc,
            rate=cc,
            amount=pct(base_cc, cc),
        ),
        Deduccion(
            concept="mei", raw_label=_label(s, "mei"), base=base_cc, rate=mei, amount=pct(base_cc, mei)
        ),
        Deduccion(
            concept="desempleo",
            raw_label=_label(s, "desempleo"),
            base=base_cp,
            rate=desempleo,
            amount=pct(base_cp, desempleo),
        ),
        Deduccion(
            concept="formacion_profesional",
            raw_label=_label(s, "formacion_profesional"),
            base=base_cp,
            rate=fp,
            amount=pct(base_cp, fp),
        ),
    ]
    if horas_extra > 0:
        he = rates.horas_extra_resto.worker
        deducciones.append(
            Deduccion(
                concept="horas_extra_cotizacion",
                raw_label=_label(s, "horas_extra_cotizacion"),
                base=horas_extra,
                rate=he,
                amount=pct(horas_extra, he),
            )
        )
    deducciones.append(
        Deduccion(
            concept="irpf",
            raw_label=_label(s, "irpf"),
            base=base_irpf,
            rate=s.tipo_irpf,
            amount=pct(base_irpf, s.tipo_irpf),
        )
    )
    total_deducir = sum((d.amount for d in deducciones), Decimal(0))

    last_day = calendar.monthrange(s.year, s.month)[1]
    header = Header(
        empresa=s.employer.name,
        cif=s.employer.cif,
        ccc=s.employer.ccc,
        trabajador=s.worker.name,
        nif=s.worker.nif,
        naf=s.worker.naf,
        categoria=s.worker.categoria,
        grupo_cotizacion=s.worker.grupo,
        antiguedad=s.worker.antiguedad,
        periodo_desde=date(s.year, s.month, 1),
        periodo_hasta=date(s.year, s.month, last_day),
        dias=30,  # commercial month: payroll convention for monthly pay
    )
    return Payslip(
        header=header,
        devengos=tuple(devengos),
        total_devengado=total_devengado,
        deducciones=tuple(deducciones),
        total_deducir=total_deducir,
        liquido=total_devengado - total_deducir,
        bases=Bases(
            base_cc=base_cc,
            base_cp=base_cp,
            base_irpf=base_irpf,
            base_horas_extra=horas_extra,
            tipo_irpf=s.tipo_irpf,
        ),
        contract_type=s.contract,
        part_time_hours=hours,
    )
