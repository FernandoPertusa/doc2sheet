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
