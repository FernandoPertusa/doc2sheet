from __future__ import annotations

from decimal import Decimal

import pytest
from doc2sheet_validation import Status, review
from doc2sheet_validation.review import Policy, load_policy
from tests_support import values_of_generated

POLICY = Policy(threshold=0.90, required=load_policy().required)


@pytest.fixture
def values() -> dict[str, object]:
    return values_of_generated()


def test_correct_native_payslip_is_valid_and_all_green(values: dict[str, object]) -> None:
    r = review(values, dict.fromkeys(values, 1.0), POLICY)
    assert r.status == "valid" and r.amber == [] and r.confidence == 1.0
    assert all(f.status == "green" for f in r.fields.values())


def test_low_confidence_field_is_amber_and_sends_to_review(values: dict[str, object]) -> None:
    confidence = dict.fromkeys(values, 0.99) | {"liquido": 0.62}
    r = review(values, confidence, POLICY)
    assert r.status == "review" and r.amber == ["liquido"]
    assert r.fields["liquido"].reasons == ("confidence 0.62 < 0.90",)
    assert r.confidence == 0.62


def test_missing_required_field_is_amber(values: dict[str, object]) -> None:
    del values["base_irpf"]
    r = review(values, dict.fromkeys(values, 1.0), POLICY)
    assert r.fields["base_irpf"].status == "amber" and "not found" in r.fields["base_irpf"].reasons
    assert r.status == "review"


def test_failed_check_makes_every_input_amber(values: dict[str, object]) -> None:
    values["liquido"] = values["liquido"] + Decimal("5.00")  # type: ignore[operator]
    r = review(values, dict.fromkeys(values, 1.0), POLICY)
    assert set(r.amber) == {"total_devengado", "total_deducir", "liquido"}
    assert r.fields["liquido"].failed_checks == (3,)
    assert next(c for c in r.checks if c.id == 3).status is Status.FAIL


def test_identifier_with_bad_check_digit_is_amber(values: dict[str, object]) -> None:
    nif = str(values["nif"])
    values["nif"] = nif[:-1] + ("A" if nif[-1] != "A" else "B")
    r = review(values, dict.fromkeys(values, 1.0), POLICY)
    assert r.fields["nif"].reasons == ("check digit does not hold",)


def test_optional_field_missing_is_not_reported(values: dict[str, object]) -> None:
    values.pop("horas_jornada", None)
    r = review(values, dict.fromkeys(values, 1.0), POLICY)
    assert "horas_jornada" not in r.fields


def test_policy_comes_from_config() -> None:
    policy = load_policy()
    assert 0 < policy.threshold < 1 and "liquido" in policy.required
