"""The ten arithmetic checks of BUILD-BRIEF §6, on extracted values.

Each check returns pass / fail / n.a. with the numbers involved; n.a. when an input was not read (the
missing field is amber on its own, see `review`). Tolerance ±0.02 € for rounding. Rates and bases come
from config/rates/<year>.yaml for the year of the payslip's period, never from code.
"""

from __future__ import annotations

import calendar
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from doc2sheet_schemas import ContractType
from doc2sheet_schemas.rates import Rates, load_rates

TOLERANCE = Decimal("0.02")
CENT = Decimal("0.01")
FULL_MONTH_DAYS = 30  # commercial month: payroll convention for monthly pay


class Status(StrEnum):
    PASS = "pass"  # noqa: S105 (a check status, not a password)
    FAIL = "fail"
    NA = "n/a"


@dataclass(frozen=True)
class CheckResult:
    id: int
    name: str
    status: Status
    fields: tuple[str, ...]  # fields the check reads: all amber if it fails
    declared: Decimal | None = None  # the value printed on the payslip
    computed: Decimal | None = None  # what it should be from the other values
    base: Decimal | None = None
    rate: Decimal | None = None
    detail: str = ""

    @property
    def delta(self) -> Decimal | None:
        if self.declared is None or self.computed is None:
            return None
        return self.declared - self.computed


NAMES = {
    1: "sum(devengos) = total_devengado",
    2: "sum(deducciones) = total_deducir",
    3: "total_devengado - total_deducir = líquido",
    4: "contingencias comunes = base_cc x rate",
    5: "desempleo = base_cp x rate (indefinido or temporal)",
    6: "formación profesional = base_cp x rate",
    7: "MEI = base_cc x rate",
    8: "retención IRPF = base_irpf x tipo",
    9: "base_cc within the group's minimum and maximum",
    10: "días consistent with the periodo de liquidación",
}

RatesFor = Callable[[int], Rates | None]


def rates_from_config(year: int) -> Rates | None:
    try:
        return load_rates(year)
    except FileNotFoundError:
        return None


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def pct(base: Decimal, rate: Decimal) -> Decimal:
    return money(base * rate / Decimal(100))


def _close(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= TOLERANCE


def _dec(values: Mapping[str, object], key: str) -> Decimal | None:
    v = values.get(key)
    return v if isinstance(v, Decimal) else None


def _na(check: int, fields: tuple[str, ...], missing: list[str]) -> CheckResult:
    return CheckResult(check, NAMES[check], Status.NA, fields, detail="not read: " + ", ".join(missing))


def _equal(
    check: int,
    fields: tuple[str, ...],
    declared: Decimal,
    computed: Decimal,
    base: Decimal | None = None,
    rate: Decimal | None = None,
    detail: str = "",
) -> CheckResult:
    status = Status.PASS if _close(declared, computed) else Status.FAIL
    return CheckResult(check, NAMES[check], status, fields, declared, computed, base, rate, detail)


def _sum_check(check: int, values: Mapping[str, object], prefix: str, total_key: str) -> CheckResult:
    items = sorted(k for k in values if k.startswith(prefix) and isinstance(values[k], Decimal))
    fields = (*items, total_key)
    total = _dec(values, total_key)
    missing = [k for k, v in ((total_key, total), (prefix + "*", items or None)) if v is None]
    if missing:
        return _na(check, fields, missing)
    assert total is not None
    computed = sum((_dec(values, k) or Decimal(0) for k in items), Decimal(0))
    return _equal(check, fields, total, computed, detail=f"{len(items)} lines")


def _rate_check(
    check: int, values: Mapping[str, object], deduction: str, base_key: str, rates: Rates | None, rate: str
) -> CheckResult:
    key = f"deducciones.{deduction}"
    fields = (key, base_key)
    amount, base = _dec(values, key), _dec(values, base_key)
    missing = [k for k, v in ((key, amount), (base_key, base)) if v is None]
    if rates is None:
        missing.append("rates for the period's year")
    if missing:
        return _na(check, fields, missing)
    assert amount is not None and base is not None and rates is not None
    worker_rate = getattr(rates, rate).worker
    return _equal(check, fields, amount, pct(base, worker_rate), base=base, rate=worker_rate)


def _desempleo(values: Mapping[str, object], rates: Rates | None) -> CheckResult:
    key, base_key = "deducciones.desempleo", "base_cp"
    fields = (key, base_key)
    amount, base = _dec(values, key), _dec(values, base_key)
    missing = [k for k, v in ((key, amount), (base_key, base)) if v is None]
    if rates is None:
        missing.append("rates for the period's year")
    if missing:
        return _na(5, fields, missing)
    assert amount is not None and base is not None and rates is not None
    tried = {c: (rates.desempleo[c].worker, pct(base, rates.desempleo[c].worker)) for c in ContractType}
    for contract, (rate, computed) in tried.items():
        if _close(amount, computed):
            return CheckResult(
                5, NAMES[5], Status.PASS, fields, amount, computed, base, rate, f"matched {contract}"
            )
    contract, (rate, computed) = min(tried.items(), key=lambda kv: abs(amount - kv[1][1]))
    tried_text = ", ".join(f"{c} {r}% -> {v}" for c, (r, v) in tried.items())
    return CheckResult(5, NAMES[5], Status.FAIL, fields, amount, computed, base, rate, f"tried {tried_text}")


def _irpf(values: Mapping[str, object]) -> CheckResult:
    fields = ("deducciones.irpf", "base_irpf", "tipo_irpf")
    amount, base, tipo = (_dec(values, k) for k in fields)
    missing = [k for k, v in zip(fields, (amount, base, tipo), strict=True) if v is None]
    if missing:
        return _na(8, fields, missing)
    assert amount is not None and base is not None and tipo is not None
    return _equal(8, fields, amount, pct(base, tipo), base=base, rate=tipo)


def _base_range(values: Mapping[str, object], rates: Rates | None) -> CheckResult:
    fields: tuple[str, ...] = ("base_cc", "grupo")
    base, grupo, hours = _dec(values, "base_cc"), values.get("grupo"), _dec(values, "horas_jornada")
    missing = [k for k, v in (("base_cc", base), ("grupo", grupo)) if v is None]
    if rates is None:
        missing.append("rates for the period's year")
    if missing:
        return _na(9, fields, missing)
    assert base is not None and rates is not None
    if not isinstance(grupo, int) or grupo not in rates.groups:
        return CheckResult(
            9, NAMES[9], Status.FAIL, fields, base, detail=f"unknown grupo de cotización {grupo}"
        )
    group = rates.groups[grupo]
    low, high, how = group.min, group.max, f"grupo {grupo}"
    if group.period == "day":
        dias = values.get("dias")
        if not isinstance(dias, int):
            return _na(9, (*fields, "dias"), ["dias (daily group)"])
        low, high, how = group.min * dias, group.max * dias, f"grupo {grupo}, {dias} días x daily base"
        fields = (*fields, "dias")
    if hours is not None:  # part time: the minimum is per hour worked
        low = money(hours * rates.part_time_min_per_hour[grupo])
        how += f", part time {hours} h x {rates.part_time_min_per_hour[grupo]}"
        fields = (*fields, "horas_jornada")
    high = min(high, rates.max_base_monthly)
    if base < low - TOLERANCE:
        return CheckResult(9, NAMES[9], Status.FAIL, fields, base, low, detail=f"below minimum {low} ({how})")
    if base > high + TOLERANCE:
        return CheckResult(
            9, NAMES[9], Status.FAIL, fields, base, high, detail=f"above maximum {high} ({how})"
        )
    return CheckResult(9, NAMES[9], Status.PASS, fields, base, detail=f"within [{low}, {high}] ({how})")


def _days(values: Mapping[str, object]) -> CheckResult:
    fields = ("dias", "periodo_desde", "periodo_hasta")
    dias, start, end = (values.get(k) for k in fields)
    missing = [k for k, v in zip(fields, (dias, start, end), strict=True) if v is None]
    if missing:
        return _na(10, fields, missing)
    if not (isinstance(dias, int) and isinstance(start, date) and isinstance(end, date)) or end < start:
        return CheckResult(10, NAMES[10], Status.FAIL, fields, detail="period end before start")
    calendar_days = (end - start).days + 1
    full_month = start.day == 1 and end == date(
        end.year, end.month, calendar.monthrange(end.year, end.month)[1]
    )
    full_month = full_month and (start.year, start.month) == (end.year, end.month)
    expected = {calendar_days} | ({FULL_MONTH_DAYS} if full_month else set())
    computed = FULL_MONTH_DAYS if full_month and dias == FULL_MONTH_DAYS else calendar_days
    status = Status.PASS if dias in expected else Status.FAIL
    detail = f"{calendar_days} calendar days" + (", full month (30 accepted)" if full_month else "")
    return CheckResult(10, NAMES[10], status, fields, Decimal(dias), Decimal(computed), detail=detail)


def validate(values: Mapping[str, object], rates_for: RatesFor = rates_from_config) -> list[CheckResult]:
    """Run the ten checks on a payslip's values (keys as produced by the extractor)."""
    start = values.get("periodo_desde")
    rates = rates_for(start.year) if isinstance(start, date) else None
    return [
        _sum_check(1, values, "devengos.", "total_devengado"),
        _sum_check(2, values, "deducciones.", "total_deducir"),
        _liquido(values),
        _rate_check(4, values, "contingencias_comunes", "base_cc", rates, "contingencias_comunes"),
        _desempleo(values, rates),
        _rate_check(6, values, "formacion_profesional", "base_cp", rates, "formacion_profesional"),
        _rate_check(7, values, "mei", "base_cc", rates, "mei"),
        _irpf(values),
        _base_range(values, rates),
        _days(values),
    ]


def _liquido(values: Mapping[str, object]) -> CheckResult:
    fields = ("total_devengado", "total_deducir", "liquido")
    dev, ded, liq = (_dec(values, k) for k in fields)
    missing = [k for k, v in zip(fields, (dev, ded, liq), strict=True) if v is None]
    if missing:
        return _na(3, fields, missing)
    assert dev is not None and ded is not None and liq is not None
    return _equal(3, fields, liq, dev - ded)
