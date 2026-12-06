from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from doc2sheet_schemas import ContractType, Header
from doc2sheet_schemas.concepts import load_concepts, normalize_label
from doc2sheet_schemas.rates import load_rates
from pydantic import ValidationError


def _header(**overrides: object) -> Header:
    base: dict[str, object] = dict(
        empresa="E",
        cif="B12345674",
        ccc="01234567890",
        trabajador="T",
        nif="12345678Z",
        naf="011234567890",
        categoria="C",
        grupo_cotizacion=5,
        antiguedad=date(2020, 1, 1),
        periodo_desde=date(2026, 3, 1),
        periodo_hasta=date(2026, 3, 31),
        dias=30,
    )
    return Header.model_validate(base | overrides)


def test_header_rejects_reversed_period() -> None:
    with pytest.raises(ValidationError, match="periodo_hasta before periodo_desde"):
        _header(periodo_desde=date(2026, 3, 31), periodo_hasta=date(2026, 3, 1))


def test_header_rejects_unknown_group() -> None:
    with pytest.raises(ValidationError):
        _header(grupo_cotizacion=12)


def test_rates_2026_load_as_decimals() -> None:
    r = load_rates(2026)
    assert r.contingencias_comunes.worker == Decimal("4.70")
    assert r.desempleo[ContractType.TEMPORAL].worker == Decimal("1.60")
    assert r.groups[1].min == Decimal("1989.30")
    assert r.max_base_monthly == Decimal("5101.20")
    assert r.source_url.startswith("https://www.boe.es/")


def test_rates_splits_add_up() -> None:
    r = load_rates(2026)
    splits = [
        r.contingencias_comunes,
        r.mei,
        r.formacion_profesional,
        r.fogasa,
        r.horas_extra_fuerza_mayor,
        r.horas_extra_resto,
        *r.desempleo.values(),
    ]
    for s in splits:
        assert s.employer + s.worker == s.total


def test_missing_year_fails_loudly() -> None:
    with pytest.raises(FileNotFoundError):
        load_rates(1999)


def test_normalize_label_ignores_case_accents_punctuation() -> None:
    assert normalize_label("Retención I.R.P.F.") == normalize_label("retencion irpf")
    assert normalize_label("Líquido a percibir") == "liquido a percibir"


def test_synonyms_are_unambiguous_within_a_section() -> None:
    c = load_concepts()
    for section in (
        {k: syn for k, (_, syn) in c.devengos.items()},
        c.deducciones,
        c.totals,
        c.bases,
    ):
        seen: dict[str, str] = {}
        for concept, synonyms in section.items():
            for s in synonyms:
                key = normalize_label(s)
                assert seen.setdefault(key, concept) == concept, f"{s!r} maps to {seen[key]} and {concept}"


def test_identifier_check_digits() -> None:
    from doc2sheet_schemas.identifiers import cif_is_valid, mod97_is_valid, nif_is_valid

    assert nif_is_valid("10076758K") and not nif_is_valid("16945222C")
    assert cif_is_valid("B16945222") and not cif_is_valid("B16945223")
    assert cif_is_valid("Q1234567D") and not cif_is_valid("Q12345670")  # letter control for Q
    assert mod97_is_valid("25466362317") and not mod97_is_valid("25466362318")
    assert not mod97_is_valid("12a4567")
