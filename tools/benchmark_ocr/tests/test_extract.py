from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from benchmark_ocr.score import score
from doc2sheet_extraction.extract import (
    AMOUNT_TOKEN,
    Box,
    Token,
    extract,
    tokens_from_boxes,
    tokens_from_text,
)
from doc2sheet_extraction.native import read_native
from doc2sheet_schemas import Payslip
from generate_payslips.__main__ import main as generate


def _rows(*lines: tuple[float, list[tuple[float, str]]]) -> list[list[Token]]:
    """Labels start at x; amounts end at x (right-aligned, as payroll software prints them)."""
    boxes = []
    for y, words in lines:
        for x, text in words:
            width = 8 * len(text)
            x0 = x - width if AMOUNT_TOKEN.fullmatch(text) or text == "%" else x
            boxes.append(Box(text, x0, y, x0 + width, y + 10))
    return tokens_from_boxes(boxes, 1000, 1000)


def test_concept_takes_amount_column_not_units_price_or_sidebar() -> None:
    rows = _rows(
        (100, [(50, "Salario base"), (700, "1.500,00"), (900, "Base CC")]),
        (120, [(50, "Horas extra"), (450, "10,00"), (550, "20,00"), (700, "200,00"), (980, "1.700,00")]),
        (140, [(50, "Plus convenio"), (700, "90,00")]),
    )
    f = extract(rows).fields
    assert f["devengos.salario_base"] == Decimal("1500.00")
    assert f["devengos.horas_extra"] == Decimal("200.00")
    assert f["base_cc"] == Decimal("1700.00")  # sidebar value one row below its label


def test_section_switch_keeps_shared_label_as_devengo_until_deductions_start() -> None:
    rows = _rows(
        (100, [(50, "Horas extraordinarias"), (700, "120,00")]),
        (120, [(50, "Contingencias comunes"), (500, "4,70%"), (700, "80,00")]),
        (140, [(50, "Horas extraordinarias"), (700, "5,64")]),
    )
    f = extract(rows).fields
    assert f["devengos.horas_extra"] == Decimal("120.00")
    assert f["deducciones.contingencias_comunes"] == Decimal("80.00")
    assert f["deducciones.horas_extra_cotizacion"] == Decimal("5.64")


def test_labels_above_values_in_boxes_map_by_position() -> None:
    rows = _rows(
        (100, [(50, "B. C. comunes"), (300, "Base AT y EP"), (550, "Base IRPF"), (800, "Tipo IRPF")]),
        (115, [(180, "2.175,48"), (430, "2.175,48"), (680, "1.895,61"), (900, "21,27"), (950, "%")]),
    )
    f = extract(rows).fields
    assert (f["base_cc"], f["base_cp"], f["base_irpf"]) == (Decimal("2175.48"),) * 2 + (Decimal("1895.61"),)
    assert f["tipo_irpf"] == Decimal("21.27")


def test_bases_table_label_is_a_base_not_a_deduction() -> None:
    """The same label as a worker deduction above and as a row of the employer table below."""
    rows = _rows(
        (100, [(50, "Contingencias comunes"), (950, "83,86")]),
        (115, [(50, "Desempleo"), (950, "27,66")]),
        (130, [(50, "Total devengado"), (800, "1.793,75")]),
        (160, [(50, "Contingencias comunes"), (500, "1.784,26"), (700, "23,60"), (950, "421,09")]),
        (175, [(50, "Desempleo"), (500, "1.784,26"), (700, "5,50"), (950, "98,13")]),
    )
    f = extract(rows).fields
    assert f["deducciones.contingencias_comunes"] == Decimal("83.86")
    assert f["deducciones.desempleo"] == Decimal("27.66")
    assert f["base_cc"] == Decimal("1784.26") and f["base_cp"] == Decimal("1784.26")
    assert Decimal("421.09") not in f.values() and Decimal("98.13") not in f.values()


def test_bases_table_header_opens_the_table_even_without_a_repeat() -> None:
    rows = _rows(
        (100, [(50, "Accidentes de trabajo"), (500, "1.700,00")]),  # before the header: not a base
        (130, [(50, "Determinación de las bases de cotización")]),
        (145, [(50, "FOGASA"), (500, "1.650,00"), (700, "0,20"), (950, "3,30")]),
    )
    f = extract(rows).fields
    assert f["base_cp"] == Decimal("1650.00")


def test_abbreviated_labels() -> None:
    rows = _rows(
        (100, [(50, "S. BASE"), (700, "1.585,25")]),
        (115, [(50, "CONT. COM."), (950, "92,00")]),
        (130, [(50, "T. DEVENGOS"), (300, "1.684,99"), (350, "TOT. A DEDUCIR"), (600, "360,78")]),
    )
    f = extract(rows).fields
    assert f["devengos.salario_base"] == Decimal("1585.25")
    assert f["deducciones.contingencias_comunes"] == Decimal("92.00")
    assert (f["total_devengado"], f["total_deducir"]) == (Decimal("1684.99"), Decimal("360.78"))


def test_percent_sign_of_the_next_label_does_not_make_a_rate() -> None:
    rows = _rows((100, [(50, "Base retención"), (300, "1.547,45"), (400, "%"), (420, "IRPF"), (900, "9,13")]))
    f = extract(rows).fields
    assert f["base_irpf"] == Decimal("1547.45") and f["tipo_irpf"] == Decimal("9.13")


def test_rate_column_without_percent_does_not_outvote_deductions() -> None:
    """Deduction rates in a price column, plus an hours price: still the deductions column wins."""
    rows = _rows(
        (100, [(50, "H. EXTRA"), (500, "28,41"), (700, "255,69")]),
        (115, [(50, "C. COMUNES"), (500, "4,70"), (950, "139,29")]),
        (130, [(50, "DESEMPL."), (500, "1,55"), (950, "49,90")]),
    )
    f = extract(rows).fields
    assert f["devengos.horas_extra"] == Decimal("255.69")
    assert f["deducciones.contingencias_comunes"] == Decimal("139.29")
    assert f["deducciones.desempleo"] == Decimal("49.90")


def test_markdown_text_without_boxes() -> None:
    text = (
        "| Concepto | Importe |\n|---|---|\n| Salario base | 1.234,56 |\n| Líquido a percibir | 1.000,00 € |"
    )
    f = extract(tokens_from_text(text)).fields
    assert f["devengos.salario_base"] == Decimal("1234.56")
    assert f["liquido"] == Decimal("1000.00")


def test_identifiers_period_and_days() -> None:
    text = (
        "CIF B23410574 CCC 48171958326\nNIF: 94214382B NAF: 119133264279\n"
        "Antigüedad 01/07/2013\nPeriodo 01/05/2026 a 31/05/2026 Días 30"
    )
    f = extract(tokens_from_text(text)).fields
    assert f["cif"] == "B23410574" and f["ccc"] == "48171958326"
    assert f["nif"] == "94214382B" and f["naf"] == "119133264279"
    assert (f["periodo_desde"], f["periodo_hasta"]) == (date(2026, 5, 1), date(2026, 5, 31))  # not antigüedad
    assert f["dias"] == 30


@pytest.fixture(scope="module")
def batch(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("bench")
    assert generate(["--out", str(out), "--count", "20", "--seed", "42"]) == 0
    return out


@pytest.fixture(scope="module")
def new_families(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("bench-new")
    args = ["--out", str(out), "--count", "20", "--seed", "42", "--layouts", "footbases,abbrev"]
    assert generate(args) == 0
    return out


def test_native_layer_reads_every_field_of_every_layout(batch: Path) -> None:
    """Regression guard: on native PDFs the extractor is the ceiling of the benchmark; keep it at 100%."""
    for truth_file in sorted((batch / "truth").glob("*.json")):
        truth = json.loads(truth_file.read_text())
        native = read_native(batch / "native" / f"{truth['id']}.pdf")
        fields = extract(tokens_from_boxes(native.boxes, native.width, native.height))
        wrong = [f for f in score(Payslip.model_validate(truth["payslip"]), fields) if not f.correct]
        assert wrong == [], (truth["id"], truth["layout"], wrong[:3])


def test_routing_keeps_native_and_sends_scans_to_ocr(batch: Path) -> None:
    for pdf in sorted((batch / "native").glob("*.pdf")):
        assert read_native(pdf).has_text_layer, pdf.name
        assert not read_native(batch / "scan" / pdf.name).has_text_layer, pdf.name


def test_nif_glued_to_cif_is_rejected_by_check_letter() -> None:
    text = "CIFB16945222CCC25466362317\nNIF: 10076758K"
    f = extract(tokens_from_text(text)).fields
    assert f["nif"] == "10076758K" and f["cif"] == "B16945222"


@pytest.mark.parametrize("layout", ["footbases", "abbrev"])
def test_native_layer_reads_every_field_of_the_new_families(new_families: Path, layout: str) -> None:
    for truth_file in sorted((new_families / "truth").glob("*.json")):
        truth = json.loads(truth_file.read_text())
        if truth["layout"] != layout:
            continue
        native = read_native(new_families / "native" / f"{truth['id']}.pdf")
        fields = extract(tokens_from_boxes(native.boxes, native.width, native.height))
        wrong = [f for f in score(Payslip.model_validate(truth["payslip"]), fields) if not f.correct]
        assert wrong == [], (truth["id"], wrong[:3])


def test_fields_carry_box_printed_label_and_confidence() -> None:
    boxes = [
        Box("Salario base", 50, 100, 150, 110, score=0.99),
        Box("1.500,00", 640, 100, 700, 110, score=0.80),
        Box("NIF: 94214382B", 50, 20, 200, 30, score=0.97),
    ]
    out = extract(tokens_from_boxes(boxes, 1000, 1000))
    assert out.fields["devengos.salario_base"] == Decimal("1500.00")
    assert out.labels["devengos.salario_base"] == "Salario base"
    assert out.confidence["devengos.salario_base"] == 0.80  # lowest of label and value
    assert out.boxes["devengos.salario_base"] == (640.0, 100.0, 700.0, 110.0)
    _, y0, x1, y1 = out.boxes["nif"]
    assert out.fields["nif"] == "94214382B" and y0 == 20.0 and y1 == 30.0 and x1 == 200.0


def test_grupo_and_part_time_hours() -> None:
    rows = _rows(
        (100, [(50, "Grupo de cotización:"), (300, "6"), (400, "Jornada parcial:"), (700, "86,67")]),
        (120, [(50, "GRUPO")]),
        (135, [(50, "7")]),
    )
    f = extract(rows).fields
    assert f["grupo"] == 6 and f["horas_jornada"] == Decimal("86.67")


def test_native_reads_group_and_hours_on_every_layout(new_families: Path, batch: Path) -> None:
    for folder in (batch, new_families):
        for truth_file in sorted((folder / "truth").glob("*.json")):
            truth = json.loads(truth_file.read_text())
            p = Payslip.model_validate(truth["payslip"])
            native = read_native(folder / "native" / f"{truth['id']}.pdf")
            out = extract(tokens_from_boxes(native.boxes, native.width, native.height))
            assert out.fields.get("grupo") == p.header.grupo_cotizacion, (truth["id"], truth["layout"])
            assert out.fields.get("horas_jornada") == p.part_time_hours, (truth["id"], truth["layout"])
            assert all(c == 1.0 for c in out.confidence.values())
            assert set(out.boxes) == set(out.fields)
