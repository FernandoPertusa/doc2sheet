from __future__ import annotations

import json
import random
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pdfplumber
import pytest
from doc2sheet_schemas import ContractType, Payslip
from doc2sheet_schemas.concepts import load_concepts
from doc2sheet_schemas.identifiers import cif_control, mod97_is_valid, nif_is_valid
from doc2sheet_schemas.rates import load_rates
from generate_payslips import identities
from generate_payslips.__main__ import main
from generate_payslips.checks import arithmetic_errors
from generate_payslips.payroll import build_payslip, pct
from generate_payslips.render import es, rate
from generate_payslips.scenarios import ALL_LAYOUTS, LAYOUTS, plan

RATES = load_rates(2026)


@pytest.mark.parametrize("seed", range(10))
def test_identifiers_have_valid_check_digits(seed: int) -> None:
    rng = random.Random(seed)
    assert nif_is_valid(identities.nif(rng))
    assert mod97_is_valid(identities.naf(rng))
    assert mod97_is_valid(identities.ccc(rng))
    cif = identities.cif(rng)
    assert cif[-1] == cif_control(cif[0], cif[1:8])


def test_known_identifier_examples() -> None:
    assert nif_is_valid("12345678Z")
    assert not nif_is_valid("12345678A")
    assert cif_control("B", "1234567") == "4"  # textbook example B12345674


@pytest.mark.parametrize("seed", range(25))
def test_every_generated_payslip_satisfies_the_arithmetic(seed: int) -> None:
    for item in plan(20, seed, 2026):
        payslip = build_payslip(item.scenario, RATES)
        assert arithmetic_errors(payslip, RATES) == [], item.id


def test_matrix_covers_every_case_in_the_brief() -> None:
    items = plan(20, 42, 2026)
    payslips = {i.id: build_payslip(i.scenario, RATES) for i in items}
    assert Counter(i.layout for i in items) == dict.fromkeys(LAYOUTS, 5)
    assert {p.contract_type for p in payslips.values()} == {ContractType.INDEFINIDO, ContractType.TEMPORAL}
    assert any(p.part_time_hours for p in payslips.values())
    assert any(p.devengo("horas_extra") for p in payslips.values())
    assert any(p.deduccion("horas_extra_cotizacion") for p in payslips.values())
    assert any(p.devengo("paga_extra") for p in payslips.values())
    concept_sets = {frozenset(d.concept for d in p.devengos) for p in payslips.values()}
    assert len(concept_sets) >= 6, "concept sets should vary"


def test_desempleo_rate_follows_contract_type() -> None:
    for item in plan(20, 42, 2026):
        payslip = build_payslip(item.scenario, RATES)
        desempleo = payslip.deduccion("desempleo")
        assert desempleo is not None and payslip.contract_type is not None
        assert desempleo.rate == RATES.desempleo[payslip.contract_type].worker


def test_part_time_base_uses_hourly_minimum() -> None:
    for item in plan(20, 42, 2026):
        payslip = build_payslip(item.scenario, RATES)
        if payslip.part_time_hours:
            hourly = RATES.part_time_min_per_hour[payslip.header.grupo_cotizacion]
            assert payslip.bases.base_cc >= (payslip.part_time_hours * hourly).quantize(Decimal("0.01"))


def test_bases_never_exceed_max_base() -> None:
    for seed in range(25):
        for item in plan(20, seed, 2026):
            b = build_payslip(item.scenario, RATES).bases
            assert b.base_cc <= RATES.max_base_monthly and b.base_cp <= RATES.max_base_monthly


def test_rates_year_mismatch_is_rejected() -> None:
    item = plan(1, 1, 2027)[0]
    with pytest.raises(ValueError, match="rates for 2026"):
        build_payslip(item.scenario, RATES)


def test_spanish_number_format() -> None:
    assert es(Decimal("1234.5")) == "1.234,50"
    assert es(Decimal("1234.5"), thousands=False) == "1234,50"
    assert es(Decimal("0.07")) == "0,07"


@pytest.fixture(scope="module")
def batch(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("synthetic")
    assert main(["--out", str(out), "--count", "12", "--seed", "7", "--layouts", "all"]) == 0
    return out


def test_cli_writes_native_scan_and_truth(batch: Path) -> None:
    manifest = json.loads((batch / "manifest.json").read_text())
    assert len(manifest["payslips"]) == 12
    assert Counter(e["layout"] for e in manifest["payslips"]) == dict.fromkeys(ALL_LAYOUTS, 2)
    for entry in manifest["payslips"]:
        truth = json.loads((batch / "truth" / f"{entry['id']}.json").read_text())
        Payslip.model_validate(truth["payslip"])  # ground truth round-trips through the schema
        assert (batch / entry["native"]).stat().st_size > 0
        assert (batch / entry["scan"]).stat().st_size > 0


def test_native_pdf_text_layer_holds_the_key_values(batch: Path) -> None:
    for truth_file in sorted((batch / "truth").glob("*.json")):
        truth = json.loads(truth_file.read_text())
        p = Payslip.model_validate(truth["payslip"])
        with pdfplumber.open(batch / "native" / f"{truth['id']}.pdf") as pdf:
            text = pdf.pages[0].extract_text()
        thousands = truth["layout"] != "compact"
        for value in (p.total_devengado, p.total_deducir, p.liquido, p.bases.base_cc):
            assert es(value, thousands) in text, (truth["id"], value)
        assert p.header.nif in text and p.header.cif in text


def test_scan_pdf_has_no_text_layer(batch: Path) -> None:
    for scan in sorted((batch / "scan").glob("*.pdf")):
        with pdfplumber.open(scan) as pdf:
            assert not (pdf.pages[0].extract_text() or "").strip(), scan.name
            assert pdf.pages[0].images, scan.name


def _text(batch: Path, pid: str) -> str:
    with pdfplumber.open(batch / "native" / f"{pid}.pdf") as pdf:
        return str(pdf.pages[0].extract_text())


def _truths(batch: Path, layout: str) -> list[dict[str, object]]:
    truths = [json.loads(f.read_text()) for f in sorted((batch / "truth").glob("*.json"))]
    return [t for t in truths if t["layout"] == layout]


def test_default_layouts_are_the_phase_1_four() -> None:
    assert {i.layout for i in plan(20, 42, 2026)} == set(LAYOUTS)
    assert [i.scenario for i in plan(20, 42, 2026)] == [i.scenario for i in plan(20, 42, 2026, LAYOUTS)]


def test_unknown_layout_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        main(["--out", str(tmp_path), "--count", "1", "--layouts", "classic,nope"])


def test_footbases_repeats_deduction_labels_with_base_and_employer_share(batch: Path) -> None:
    for truth in _truths(batch, "footbases"):
        p = Payslip.model_validate(truth["payslip"])
        lines = _text(batch, str(truth["id"])).splitlines()
        contract = p.contract_type or ContractType.INDEFINIDO
        employer = {
            "contingencias_comunes": RATES.contingencias_comunes.employer,
            "mei": RATES.mei.employer,
            "desempleo": RATES.desempleo[contract].employer,
            "formacion_profesional": RATES.formacion_profesional.employer,
        }
        for concept, employer_rate in employer.items():
            dd = p.deduccion(concept)
            assert dd is not None and dd.base is not None
            with_label = [line for line in lines if line.startswith(dd.raw_label)]
            assert len(with_label) == 2, (truth["id"], dd.raw_label)  # deduction row + table row
            share = es(pct(dd.base, employer_rate))
            table_row = f"{dd.raw_label} {es(dd.base)} {rate(employer_rate)} {share}"
            assert table_row in lines, (truth["id"], table_row)
        assert not any(line.startswith(tuple(load_concepts().bases["base_cc"])) for line in lines)


def test_abbrev_prints_only_short_labels(batch: Path) -> None:
    short = load_concepts().short
    for truth in _truths(batch, "abbrev"):
        labels = truth["labels"]
        assert isinstance(labels, dict)
        text = _text(batch, str(truth["id"]))
        for key in ("total_devengado", "total_deducir", "liquido", "base_cc", "irpf"):
            assert labels[key] in short[key] and labels[key].upper() in text


@pytest.mark.parametrize("seed", [1, 5, 9, 42])
def test_no_printed_amount_runs_into_a_label(tmp_path: Path, seed: int) -> None:
    """Every total and base must be a word of its own in the text layer (an overflowing label merges)."""
    assert main(["--out", str(tmp_path), "--count", "12", "--seed", str(seed), "--layouts", "all"]) == 0
    for truth_file in sorted((tmp_path / "truth").glob("*.json")):
        truth = json.loads(truth_file.read_text())
        p = Payslip.model_validate(truth["payslip"])
        with pdfplumber.open(tmp_path / "native" / f"{truth['id']}.pdf") as pdf:
            words = {w["text"] for w in pdf.pages[0].extract_words()}
        thousands = truth["layout"] != "compact"
        for value in (p.total_devengado, p.total_deducir, p.liquido, p.bases.base_cc, p.bases.base_irpf):
            assert es(value, thousands) in words, (truth["id"], truth["layout"], value)


@pytest.mark.parametrize("check", range(1, 11))
def test_each_plant_breaks_exactly_its_check(check: int) -> None:
    """Planted on every scenario of a batch: the validation engine fails that check and no other."""
    from doc2sheet_validation import Status, validate
    from generate_payslips.plant import plant

    for item in plan(20, 42, 2026, ALL_LAYOUTS):
        broken = plant(build_payslip(item.scenario, RATES), check, RATES)
        failed = {c.id for c in validate(_values(broken)) if c.status is Status.FAIL}
        assert failed == {check}, (item.id, item.situation, failed)


def test_plant_errors_flag_marks_truth(tmp_path: Path) -> None:
    assert main(["--out", str(tmp_path), "--count", "12", "--seed", "3", "--plant-errors"]) == 0
    planted = [
        json.loads(f.read_text())["planted_check"] for f in sorted((tmp_path / "truth").glob("*.json"))
    ]
    assert planted == [*range(1, 11), None, None]


def _values(p: Payslip) -> dict[str, object]:
    h, b = p.header, p.bases
    v: dict[str, object] = {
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
    return v | {f"deducciones.{d.concept}": d.amount for d in p.deducciones}
