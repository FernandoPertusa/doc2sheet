from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from doc2sheet_schemas import FieldValue, PayslipRecord
from pydantic import ValidationError

SHA = "a" * 64


def _record(**fields: FieldValue) -> PayslipRecord:
    return PayslipRecord(
        source_file="x.pdf",
        file_sha256=SHA,
        route="native",
        engine="e",
        engine_version="1",
        seconds=0.1,
        fields=fields,
    )


def test_values_are_typed_by_key_from_json_form() -> None:
    f = {
        "periodo_desde": FieldValue(key="periodo_desde", value="2026-10-01", confidence=1),
        "dias": FieldValue(key="dias", value="30", confidence=1),
        "nif": FieldValue(key="nif", value="94214382b", confidence=1),
        "liquido": FieldValue(key="liquido", value="1234.5", confidence=1),
    }
    r = _record(**f)
    assert r.values() == {
        "periodo_desde": date(2026, 10, 1),
        "dias": 30,
        "nif": "94214382B",
        "liquido": Decimal("1234.50"),
    }


def test_correction_wins_but_the_value_read_is_kept() -> None:
    f = FieldValue(key="liquido", value=Decimal("1.00"), confidence=0.5, corrected="2,00")
    r = _record(liquido=f)
    assert r.values()["liquido"] == Decimal("2.00") and r.fields["liquido"].value == Decimal("1.00")
    assert r.confidence()["liquido"] == 1.0


def test_json_round_trip() -> None:
    r = _record(liquido=FieldValue(key="liquido", value=Decimal("1.00"), bbox=(1, 2, 3, 4), confidence=0.9))
    assert PayslipRecord.model_validate_json(r.model_dump_json()) == r


def test_key_mismatch_and_bad_amount_are_rejected() -> None:
    with pytest.raises(ValidationError):
        _record(liquido=FieldValue(key="total_devengado", value=Decimal(1), confidence=1))
    with pytest.raises(ValidationError):
        FieldValue(key="liquido", value="NaN", confidence=1)
    with pytest.raises(ValidationError):
        FieldValue(key="liquido", value=Decimal(1), confidence=1.5)
