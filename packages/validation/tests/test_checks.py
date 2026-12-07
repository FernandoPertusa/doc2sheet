"""Every §6 check: passes on a correct payslip, fails on a broken one, n/a when an input is missing."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from doc2sheet_schemas import ContractType
from doc2sheet_schemas.rates import load_rates
from doc2sheet_validation import Status, validate
from doc2sheet_validation.checks import NAMES, TOLERANCE, CheckResult, pct
from tests_support import values_of_generated

RATES = load_rates(2026)
D = Decimal


def _generated(situation: str, contract: ContractType | None = None) -> dict[str, object]:
    return values_of_generated(situation, contract)


@pytest.fixture
def good() -> dict[str, object]:
    return _generated("horas_extra")


def _status(values: dict[str, object]) -> dict[int, Status]:
    return {c.id: c.status for c in validate(values)}


def _one(values: dict[str, object], check: int) -> CheckResult:
    return next(c for c in validate(values) if c.id == check)


@pytest.mark.parametrize("situation", ["indefinido", "temporal", "part_time", "horas_extra", "paga_extra"])
def test_every_check_passes_on_generated_payslips(situation: str) -> None:
    assert _status(_generated(situation)) == dict.fromkeys(NAMES, Status.PASS)


def test_ten_checks_in_order(good: dict[str, object]) -> None:
    assert [c.id for c in validate(good)] == list(range(1, 11))


# ------------------------------------------------------------------------- 1-3: sums and líquido
def test_1_sum_of_devengos(good: dict[str, object]) -> None:
    good["devengos.salario_base"] = good["devengos.salario_base"] + D("10.00")  # type: ignore[operator]
    c = _one(good, 1)
    assert c.status is Status.FAIL and c.delta == D("-10.00")
    assert "devengos.salario_base" in c.fields and "total_devengado" in c.fields


def test_2_sum_of_deducciones(good: dict[str, object]) -> None:
    good["total_deducir"] = good["total_deducir"] + D("0.03")  # type: ignore[operator]
    assert _status(good)[2] is Status.FAIL


def test_3_liquido(good: dict[str, object]) -> None:
    good["liquido"] = good["liquido"] - D("1.00")  # type: ignore[operator]
    c = _one(good, 3)
    assert c.status is Status.FAIL and c.delta == D("-1.00")


def test_tolerance_is_two_cents_inclusive(good: dict[str, object]) -> None:
    good["liquido"] = good["liquido"] + TOLERANCE  # type: ignore[operator]
    assert _status(good)[3] is Status.PASS
    good["liquido"] = good["liquido"] + D("0.01")  # type: ignore[operator]
    assert _status(good)[3] is Status.FAIL


@pytest.mark.parametrize(("check", "missing"), [(1, "total_devengado"), (2, "total_deducir"), (3, "liquido")])
def test_sums_are_na_without_totals(good: dict[str, object], check: int, missing: str) -> None:
    del good[missing]
    c = _one(good, check)
    assert c.status is Status.NA and missing in c.detail


def test_1_na_without_any_devengo(good: dict[str, object]) -> None:
    for k in [k for k in good if k.startswith("devengos.")]:
        del good[k]
    assert _status(good)[1] is Status.NA


# ------------------------------------------------------------------------- 4-8: deduction = base x rate
@pytest.mark.parametrize(
    ("check", "key"),
    [
        (4, "deducciones.contingencias_comunes"),
        (5, "deducciones.desempleo"),
        (6, "deducciones.formacion_profesional"),
        (7, "deducciones.mei"),
        (8, "deducciones.irpf"),
    ],
)
def test_deduction_off_by_three_cents_fails(good: dict[str, object], check: int, key: str) -> None:
    good[key] = good[key] + D("0.03")  # type: ignore[operator]
    assert _status(good)[check] is Status.FAIL


@pytest.mark.parametrize(
    ("check", "missing"),
    [
        (4, "base_cc"),
        (4, "deducciones.contingencias_comunes"),
        (5, "base_cp"),
        (6, "deducciones.formacion_profesional"),
        (7, "deducciones.mei"),
        (8, "tipo_irpf"),
        (8, "base_irpf"),
    ],
)
def test_rate_checks_na_when_an_input_is_missing(good: dict[str, object], check: int, missing: str) -> None:
    del good[missing]
    assert _status(good)[check] is Status.NA


def test_4_uses_the_worker_rate_from_config(good: dict[str, object]) -> None:
    c = _one(good, 4)
    assert c.rate == RATES.contingencias_comunes.worker
    assert c.computed == pct(good["base_cc"], RATES.contingencias_comunes.worker)  # type: ignore[arg-type]


@pytest.mark.parametrize("contract", list(ContractType))
def test_5_reports_which_contract_rate_matched(contract: ContractType) -> None:
    c = _one(_generated("indefinido" if contract == ContractType.INDEFINIDO else "temporal", contract), 5)
    assert c.status is Status.PASS and c.detail == f"matched {contract}"
    assert c.rate == RATES.desempleo[contract].worker


def test_5_failure_lists_both_rates_tried(good: dict[str, object]) -> None:
    good["deducciones.desempleo"] = D("1.00")
    c = _one(good, 5)
    assert c.status is Status.FAIL and "indefinido" in c.detail and "temporal" in c.detail


def test_rate_checks_na_without_rates_for_the_year(good: dict[str, object]) -> None:
    statuses = {c.id: c.status for c in validate(good, rates_for=lambda year: None)}
    assert all(statuses[i] is Status.NA for i in (4, 5, 6, 7, 9))
    assert statuses[8] is Status.PASS  # IRPF needs no rates file


def test_rates_follow_the_period_year(good: dict[str, object]) -> None:
    years: list[int] = []
    validate(good, rates_for=lambda year: years.append(year) or RATES)  # type: ignore[func-returns-value]
    assert years == [2026]


# ------------------------------------------------------------------------- 9: base within group bounds
def test_9_above_maximum(good: dict[str, object]) -> None:
    good["base_cc"] = RATES.max_base_monthly + D("100.00")
    c = _one(good, 9)
    assert c.status is Status.FAIL and "above maximum" in c.detail


def test_9_below_group_minimum_full_time(good: dict[str, object]) -> None:
    good["grupo"] = 1
    good["base_cc"] = RATES.groups[1].min - D("1.00")
    c = _one(good, 9)
    assert c.status is Status.FAIL and "below minimum" in c.detail


def test_9_part_time_minimum_is_per_hour() -> None:
    values = _generated("part_time")
    grupo, hours = 7, D("86.67")
    floor = (hours * RATES.part_time_min_per_hour[grupo]).quantize(D("0.01"))
    assert floor < RATES.groups[grupo].min
    values |= {"grupo": grupo, "horas_jornada": hours, "base_cc": floor}
    assert _status(values)[9] is Status.PASS
    values["base_cc"] = floor - D("1.00")
    assert _status(values)[9] is Status.FAIL
    del values["horas_jornada"]  # same base, no part time printed: below the full-time minimum
    values["base_cc"] = floor
    assert _status(values)[9] is Status.FAIL


def test_9_daily_group_scales_by_days(good: dict[str, object]) -> None:
    group = RATES.groups[9]
    assert group.period == "day"
    good |= {"grupo": 9, "dias": 30, "base_cc": group.min * 30}
    assert _status(good)[9] is Status.PASS
    good["base_cc"] = group.min * 30 - D("0.50")
    assert _status(good)[9] is Status.FAIL
    del good["dias"]
    assert _status(good)[9] is Status.NA


def test_9_unknown_group_fails(good: dict[str, object]) -> None:
    good["grupo"] = 12
    assert _status(good)[9] is Status.FAIL


def test_9_na_without_group(good: dict[str, object]) -> None:
    del good["grupo"]
    assert _status(good)[9] is Status.NA


# ------------------------------------------------------------------------- 10: días vs period
@pytest.mark.parametrize(
    ("start", "end", "dias", "status"),
    [
        (date(2026, 2, 1), date(2026, 2, 28), 30, Status.PASS),  # full month: commercial 30
        (date(2026, 2, 1), date(2026, 2, 28), 28, Status.PASS),  # full month: calendar days
        (date(2026, 3, 1), date(2026, 3, 31), 31, Status.PASS),
        (date(2026, 3, 1), date(2026, 3, 31), 29, Status.FAIL),
        (date(2026, 3, 10), date(2026, 3, 31), 22, Status.PASS),  # partial month: calendar days only
        (date(2026, 3, 10), date(2026, 3, 31), 30, Status.FAIL),
        (date(2026, 3, 31), date(2026, 3, 1), 30, Status.FAIL),  # end before start
    ],
)
def test_10_days(good: dict[str, object], start: date, end: date, dias: int, status: Status) -> None:
    good |= {"periodo_desde": start, "periodo_hasta": end, "dias": dias}
    assert _status(good)[10] is status


def test_10_na_without_days(good: dict[str, object]) -> None:
    del good["dias"]
    assert _status(good)[10] is Status.NA


def test_check_result_delta_is_declared_minus_computed(good: dict[str, object]) -> None:
    c = replace(_one(good, 3), declared=D("10.00"), computed=D("7.50"))
    assert c.delta == D("2.50")
