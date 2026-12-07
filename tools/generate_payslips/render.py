"""Render a Payslip to a native-text PDF in one of four employer layouts (reportlab).

Layouts differ in structure, not just styling, so the extractor cannot overfit one shape:
- classic: the official "recibo de salarios" model — devengos table, deducciones with base and
  rate, A/B totals, bases block at the bottom.
- columns: one table with concept | devengos | deducciones side by side; bases as labelled boxes.
- compact: dense monospaced uppercase listing, no thousands separator.
- coded:   concept codes, "€" suffix, header as a label/value grid, bases in a right sidebar.
- footbases: deductions print only their amount; base, employer rate and employer contribution live
  in a table at the foot that repeats the deduction labels. base_cc / base_cp have no label of their
  own: they are the base column of that table.
- abbrev:  truncated uppercase labels ("T. DEVENGADO", "T. A DEDUCIR"); quantity or base printed left
  of the concept, rate without "%" in the price column; totals and bases as label/value runs on one row.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

from doc2sheet_schemas import ContractType, Payslip
from doc2sheet_schemas.rates import Rates, load_rates
from reportlab.lib.colors import Color, black
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
_FONTS = {
    "Sans": "DejaVuSans.ttf",
    "Sans-Bold": "DejaVuSans-Bold.ttf",
    "Mono": "DejaVuSansMono.ttf",
    "Serif": "DejaVuSerif.ttf",
    "Serif-Bold": "DejaVuSerif-Bold.ttf",
}
GREY = Color(0.93, 0.93, 0.93)
MONTHS = [
    "ENERO",
    "FEBRERO",
    "MARZO",
    "ABRIL",
    "MAYO",
    "JUNIO",
    "JULIO",
    "AGOSTO",
    "SEPTIEMBRE",
    "OCTUBRE",
    "NOVIEMBRE",
    "DICIEMBRE",
]
W, H = A4


def _register_fonts() -> None:
    for name, file in _FONTS.items():
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / file)))


def es(value: Decimal, thousands: bool = True) -> str:
    """Spanish number format: 1.234,56 (or 1234,56)."""
    text = f"{value:,.2f}" if thousands else f"{value:.2f}"
    return text.replace(",", "_").replace(".", ",").replace("_", "." if thousands else "")


def rate(value: Decimal) -> str:
    return f"{value:.2f}".replace(".", ",")


def d(day: date) -> str:
    return day.strftime("%d/%m/%Y")


def jornada(p: Payslip, label: str = "Jornada parcial") -> str:
    """Part-time hours line; empty for full time (nothing printed)."""
    return "" if p.part_time_hours is None else f"{label}: {rate(p.part_time_hours)} h/mes"


class Page:
    def __init__(self, path: Path) -> None:
        _register_fonts()
        self.c = Canvas(str(path), pagesize=A4, pageCompression=1)
        self.c.setTitle("Recibo de salarios")
        self.c.setAuthor("doc2sheet synthetic generator")

    def text(
        self, x: float, y: float, s: str, font: str = "Sans", size: float = 8, right: bool = False
    ) -> None:
        self.c.setFont(font, size)
        (self.c.drawRightString if right else self.c.drawString)(x, y, s)

    def box(self, x: float, y: float, w: float, h: float, fill: bool = False) -> None:
        self.c.setStrokeColor(black)
        self.c.setLineWidth(0.5)
        if fill:
            self.c.setFillColor(GREY)
            self.c.rect(x, y, w, h, stroke=1, fill=1)
            self.c.setFillColor(black)
        else:
            self.c.rect(x, y, w, h, stroke=1, fill=0)

    def hline(self, x1: float, x2: float, y: float) -> None:
        self.c.setLineWidth(0.4)
        self.c.line(x1, y, x2, y)

    def save(self) -> None:
        self.c.showPage()
        self.c.save()


# --------------------------------------------------------------------------------------------- classic
def classic(p: Payslip, path: Path, labels: dict[str, str], address: str) -> None:
    pg, h = Page(path), p.header
    pg.box(40, 730, 255, 75)
    pg.text(46, 792, "EMPRESA", "Sans-Bold", 7)
    pg.text(46, 780, h.empresa, "Sans-Bold", 9)
    pg.text(46, 768, address, size=7.5)
    pg.text(46, 754, f"CIF: {h.cif}")
    pg.text(46, 742, f"C.C.C.: {h.ccc}")
    pg.box(300, 730, 255, 75)
    pg.text(306, 792, "TRABAJADOR/A", "Sans-Bold", 7)
    pg.text(306, 780, h.trabajador, "Sans-Bold", 9)
    pg.text(306, 768, f"NIF: {h.nif}     Nº afiliación S.S.: {h.naf}", size=7.5)
    pg.text(306, 756, f"Categoría: {h.categoria}     Grupo de cotización: {h.grupo_cotizacion}", size=7.5)
    pg.text(306, 744, f"Antigüedad: {d(h.antiguedad)}     {jornada(p)}", size=7.5)
    pg.text(
        40, 712, f"Periodo de liquidación: del {d(h.periodo_desde)} al {d(h.periodo_hasta)}", "Sans-Bold", 8.5
    )
    pg.text(555, 712, f"Total días: {h.dias}", "Sans-Bold", 8.5, right=True)

    y = 690
    pg.box(40, y - 4, 515, 16, fill=True)
    pg.text(46, y, "I. DEVENGOS", "Sans-Bold", 8)
    pg.text(380, y, "CUANTÍA", "Sans-Bold", 7, right=True)
    pg.text(450, y, "PRECIO", "Sans-Bold", 7, right=True)
    pg.text(550, y, "TOTALES", "Sans-Bold", 7, right=True)
    y -= 18
    for kind_title, kind in (
        ("1. Percepciones salariales", "salarial"),
        ("2. Percepciones no salariales", "no_salarial"),
    ):
        rows = [dv for dv in p.devengos if dv.kind == kind]
        if not rows:
            continue
        pg.text(46, y, kind_title, "Sans-Bold", 7.5)
        y -= 13
        for dv in rows:
            pg.text(60, y, dv.raw_label)
            if dv.units is not None and dv.price is not None:
                pg.text(380, y, rate(dv.units), right=True)
                pg.text(450, y, es(dv.price), right=True)
            pg.text(550, y, es(dv.amount), right=True)
            y -= 12
    pg.hline(40, 555, y + 6)
    pg.text(46, y - 6, labels["total_devengado"].upper(), "Sans-Bold", 8)
    pg.text(550, y - 6, es(p.total_devengado), "Sans-Bold", 8, right=True)

    y -= 32
    pg.box(40, y - 4, 515, 16, fill=True)
    pg.text(46, y, "II. DEDUCCIONES", "Sans-Bold", 8)
    pg.text(360, y, "BASE", "Sans-Bold", 7, right=True)
    pg.text(430, y, "TIPO %", "Sans-Bold", 7, right=True)
    pg.text(550, y, "IMPORTE", "Sans-Bold", 7, right=True)
    y -= 18
    for dd in p.deducciones:
        pg.text(60, y, dd.raw_label)
        if dd.base is not None and dd.rate is not None:
            pg.text(360, y, es(dd.base), right=True)
            pg.text(430, y, rate(dd.rate), right=True)
        pg.text(550, y, es(dd.amount), right=True)
        y -= 12
    pg.hline(40, 555, y + 6)
    pg.text(46, y - 6, labels["total_deducir"].upper(), "Sans-Bold", 8)
    pg.text(550, y - 6, es(p.total_deducir), "Sans-Bold", 8, right=True)
    y -= 30
    pg.box(330, y - 6, 225, 20)
    pg.text(336, y, labels["liquido"].upper() + " (A - B)", "Sans-Bold", 8.5)
    pg.text(550, y, es(p.liquido), "Sans-Bold", 9, right=True)

    y -= 40
    pg.box(40, y - 4, 515, 16, fill=True)
    pg.text(46, y, "DETERMINACIÓN DE LAS BASES DE COTIZACIÓN Y RETENCIÓN", "Sans-Bold", 8)
    y -= 18
    b = p.bases
    for key, value in (
        ("base_cc", es(b.base_cc)),
        ("base_cp", es(b.base_cp)),
        ("base_irpf", es(b.base_irpf)),
        ("tipo_irpf", rate(b.tipo_irpf)),
    ):
        pg.text(60, y, labels[key])
        pg.text(550, y, value, right=True)
        y -= 12
    pg.text(40, 60, "Recibí,", size=7.5)
    pg.text(300, 60, "Firma y sello de la empresa", size=7.5)
    pg.save()


# --------------------------------------------------------------------------------------------- columns
def columns(p: Payslip, path: Path, labels: dict[str, str], address: str) -> None:
    pg, h = Page(path), p.header
    pg.text(40, 800, h.empresa, "Serif-Bold", 13)
    pg.text(40, 786, f"{address} · CIF {h.cif} · CCC {h.ccc}", "Serif", 7.5)
    pg.text(555, 800, "NÓMINA", "Serif-Bold", 13, right=True)
    pg.text(555, 786, f"{MONTHS[h.periodo_desde.month - 1]} {h.periodo_desde.year}", "Serif", 9, right=True)
    pg.hline(40, 555, 778)
    rows = [
        ("Trabajador", h.trabajador),
        ("NIF", h.nif),
        ("Nº Seg. Social", h.naf),
        ("Categoría", h.categoria),
        ("Grupo cotización", str(h.grupo_cotizacion)),
        ("Fecha antigüedad", d(h.antiguedad)),
        ("Periodo", f"{d(h.periodo_desde)} - {d(h.periodo_hasta)}"),
        ("Días", str(h.dias)),
    ]
    if p.part_time_hours is not None:
        rows.append(("Jornada parcial", f"{rate(p.part_time_hours)} h/mes"))
    for i, (k, v) in enumerate(rows):
        x, y = (40, 762 - (i // 2) * 13) if i % 2 == 0 else (300, 762 - (i // 2) * 13)
        pg.text(x, y, k, "Serif", 7.5)
        pg.text(x + 85, y, v, "Serif-Bold", 7.5)

    y = 690
    pg.box(40, y - 5, 515, 17, fill=True)
    pg.text(46, y, "Concepto", "Serif-Bold", 8)
    pg.text(440, y, "Devengos", "Serif-Bold", 8, right=True)
    pg.text(550, y, "Deducciones", "Serif-Bold", 8, right=True)
    y -= 17
    for dv in p.devengos:
        label = dv.raw_label
        if dv.units is not None and dv.price is not None:
            label = f"{label} ({rate(dv.units)} h x {es(dv.price)})"
        pg.text(46, y, label, "Serif", 8)
        pg.text(440, y, es(dv.amount), "Serif", 8, right=True)
        y -= 13
    for dd in p.deducciones:
        label = dd.raw_label if dd.rate is None else f"{dd.raw_label} {rate(dd.rate)}%"
        pg.text(46, y, label, "Serif", 8)
        pg.text(550, y, es(dd.amount), "Serif", 8, right=True)
        y -= 13
    pg.hline(40, 555, y + 8)
    y -= 6
    pg.text(46, y, "Totales", "Serif-Bold", 8)
    pg.text(440, y, es(p.total_devengado), "Serif-Bold", 8, right=True)
    pg.text(550, y, es(p.total_deducir), "Serif-Bold", 8, right=True)
    y -= 14
    pg.text(250, y, labels["total_devengado"], "Serif", 7)
    pg.text(470, y, labels["total_deducir"], "Serif", 7)
    y -= 28
    pg.box(300, y - 8, 255, 24, fill=True)  # wide enough for "Líquido total a percibir" + amount
    pg.text(307, y, labels["liquido"], "Serif-Bold", 9)
    pg.text(550, y, es(p.liquido) + " EUR", "Serif-Bold", 10, right=True)

    # Bases as labelled boxes: label above value.
    y -= 60
    b = p.bases
    cells = [
        ("base_cc", es(b.base_cc)),
        ("base_cp", es(b.base_cp)),
        ("base_irpf", es(b.base_irpf)),
        ("tipo_irpf", rate(b.tipo_irpf) + " %"),
    ]
    width = 515 / len(cells)
    for i, (key, value) in enumerate(cells):
        bx = 40 + i * width
        pg.box(bx, y - 10, width, 32)
        pg.text(bx + 5, y + 12, labels[key], "Serif", 6.5)
        pg.text(bx + width - 6, y - 4, value, "Serif-Bold", 9, right=True)
    pg.save()


# --------------------------------------------------------------------------------------------- compact
def compact(p: Payslip, path: Path, labels: dict[str, str], address: str) -> None:
    pg, h = Page(path), p.header
    f, s = "Mono", 7.2
    lines = [
        f"{h.empresa.upper()}",
        f"{address.upper()}",
        f"CIF {h.cif}   CCC {h.ccc}",
        "",
        f"TRABAJADOR: {h.trabajador.upper()}",
        f"NIF: {h.nif}   NAF: {h.naf}   GRUPO: {h.grupo_cotizacion}   CAT: {h.categoria.upper()}",
        f"ANTIGUEDAD: {d(h.antiguedad)}   "
        f"PERIODO: {d(h.periodo_desde)} A {d(h.periodo_hasta)}   DIAS: {h.dias}",
        *([jornada(p, "HORAS CONTRATO").upper()] if p.part_time_hours is not None else []),
        "-" * 96,
        f"{'CONCEPTO':<44}{'UNID':>10}{'PRECIO':>12}{'DEVENGOS':>14}{'DEDUCCIONES':>16}",
        "-" * 96,
    ]
    for dv in p.devengos:
        units = rate(dv.units) if dv.units is not None else ""
        price = es(dv.price, thousands=False) if dv.price is not None else ""
        lines.append(f"{dv.raw_label.upper():<44}{units:>10}{price:>12}{es(dv.amount, False):>14}{'':>16}")
    for dd in p.deducciones:
        label = dd.raw_label.upper() + (f" {rate(dd.rate)}%" if dd.rate is not None else "")
        lines.append(f"{label:<44}{'':>10}{'':>12}{'':>14}{es(dd.amount, False):>16}")
    lines += [
        "-" * 96,
        f"{labels['total_devengado'].upper():<66}{es(p.total_devengado, False):>14}",
        f"{labels['total_deducir'].upper():<80}{es(p.total_deducir, False):>16}",
        f"{labels['liquido'].upper():<80}{es(p.liquido, False):>16}",
        "-" * 96,
        f"{labels['base_cc'].upper():<40}{es(p.bases.base_cc, False):>14}",
        f"{labels['base_cp'].upper():<40}{es(p.bases.base_cp, False):>14}",
        f"{labels['base_irpf'].upper():<40}{es(p.bases.base_irpf, False):>14}",
        f"{labels['tipo_irpf'].upper():<40}{rate(p.bases.tipo_irpf):>14}",
    ]
    y = 805.0
    for line in lines:
        pg.text(30, y, line, f, s)
        y -= 10.5
    pg.save()


# --------------------------------------------------------------------------------------------- coded
CODES = {
    "salario_base": "001",
    "plus_convenio": "010",
    "antiguedad": "015",
    "complemento_puesto": "020",
    "horas_extra": "030",
    "paga_extra": "050",
    "plus_transporte": "120",
    "dietas": "130",
    "contingencias_comunes": "900",
    "mei": "905",
    "desempleo": "910",
    "formacion_profesional": "915",
    "horas_extra_cotizacion": "920",
    "irpf": "990",
}


def coded(p: Payslip, path: Path, labels: dict[str, str], address: str) -> None:
    pg, h = Page(path), p.header
    pg.box(30, 770, 535, 45, fill=True)
    pg.text(38, 800, h.empresa, "Sans-Bold", 11)
    pg.text(38, 786, address, size=7.5)
    pg.text(38, 776, f"CIF {h.cif}", size=7.5)
    pg.text(557, 800, "RECIBO INDIVIDUAL DE SALARIOS", "Sans-Bold", 8, right=True)
    pg.text(557, 786, f"CCC {h.ccc}", size=7.5, right=True)
    pg.text(557, 776, jornada(p), size=7.5, right=True)
    grid = [
        ("Nombre", h.trabajador),
        ("D.N.I.", h.nif),
        ("Afiliación", h.naf),
        ("Categoría", h.categoria),
        ("Grupo", str(h.grupo_cotizacion)),
        ("Antigüedad", d(h.antiguedad)),
        ("Desde", d(h.periodo_desde)),
        ("Hasta", d(h.periodo_hasta)),
        ("Días", str(h.dias)),
    ]
    for i, (k, v) in enumerate(grid):
        x, y = 30 + (i % 3) * 180, 752 - (i // 3) * 24
        pg.box(x, y - 6, 175, 20)
        pg.text(x + 4, y + 7, k.upper(), size=5.5)
        pg.text(x + 4, y - 2, v, "Sans-Bold", 8)

    y = 668
    pg.text(30, y, "COD", "Sans-Bold", 7)
    pg.text(60, y, "CONCEPTO", "Sans-Bold", 7)
    pg.text(330, y, "IMPORTE", "Sans-Bold", 7, right=True)
    pg.hline(30, 340, y - 4)
    y -= 16
    for dv in p.devengos:
        pg.text(30, y, CODES[dv.concept])
        pg.text(60, y, dv.raw_label)
        pg.text(330, y, es(dv.amount) + " €", right=True)
        y -= 12
    y -= 4
    for dd in p.deducciones:
        pg.text(30, y, CODES[dd.concept])
        pg.text(60, y, dd.raw_label if dd.rate is None else f"{dd.raw_label} ({rate(dd.rate)}%)")
        pg.text(330, y, "-" + es(dd.amount) + " €", right=True)
        y -= 12
    pg.hline(30, 340, y + 6)
    y -= 8
    for key, total in (("total_devengado", p.total_devengado), ("total_deducir", p.total_deducir)):
        pg.text(60, y, labels[key], "Sans-Bold", 8)
        pg.text(330, y, es(total) + " €", "Sans-Bold", 8, right=True)
        y -= 13
    pg.box(30, y - 10, 310, 20, fill=True)
    pg.text(36, y - 3, labels["liquido"].upper(), "Sans-Bold", 9)
    pg.text(334, y - 3, es(p.liquido) + " €", "Sans-Bold", 10, right=True)

    # Right sidebar with bases.
    pg.box(360, 420, 205, 260)
    pg.text(368, 666, "BASES", "Sans-Bold", 8)
    b = p.bases
    sy = 645.0
    for key, value in (
        ("base_cc", es(b.base_cc) + " €"),
        ("base_cp", es(b.base_cp) + " €"),
        ("base_irpf", es(b.base_irpf) + " €"),
        ("tipo_irpf", rate(b.tipo_irpf) + " %"),
    ):
        pg.text(368, sy, labels[key], size=7)
        pg.text(557, sy - 11, value, "Sans-Bold", 8.5, right=True)
        sy -= 30
    pg.save()


# --------------------------------------------------------------------------------------------- footbases
def _employer_rate(r: Rates, concept: str, contract: ContractType) -> Decimal:
    by_concept = {
        "contingencias_comunes": r.contingencias_comunes.employer,
        "mei": r.mei.employer,
        "desempleo": r.desempleo[contract].employer,
        "formacion_profesional": r.formacion_profesional.employer,
        "horas_extra_cotizacion": r.horas_extra_resto.employer,
    }
    return by_concept[concept]


def footbases(p: Payslip, path: Path, labels: dict[str, str], address: str) -> None:
    from generate_payslips.payroll import pct  # payroll imports render's helpers indirectly

    pg, h = Page(path), p.header
    r = load_rates(h.periodo_desde.year)
    contract = p.contract_type or ContractType.INDEFINIDO
    pg.text(40, 805, h.empresa.upper(), "Sans-Bold", 10)
    pg.text(40, 793, address, size=7)
    pg.text(40, 783, f"C.I.F. {h.cif}    Cód. Cta. Cotización {h.ccc}", size=7)
    pg.text(555, 805, "HOJA DE SALARIO", "Sans-Bold", 10, right=True)
    pg.box(40, 718, 515, 56)
    pg.text(46, 762, f"Trabajador: {h.trabajador}", "Sans-Bold", 8)
    pg.text(46, 750, f"N.I.F. {h.nif}    Nº Afiliación {h.naf}", size=7.5)
    pg.text(46, 738, f"Categoría {h.categoria}    Grupo cotiz. {h.grupo_cotizacion}", size=7.5)
    pg.text(46, 726, f"Antigüedad {d(h.antiguedad)}", size=7.5)
    pg.text(549, 750, f"Periodo {d(h.periodo_desde)} a {d(h.periodo_hasta)}", size=7.5, right=True)
    pg.text(549, 738, f"Días {h.dias}", size=7.5, right=True)
    pg.text(549, 726, jornada(p, "Horas contrato"), size=7.5, right=True)

    y = 700
    pg.box(40, y - 4, 515, 15, fill=True)
    for x, title, right in (
        (46, "CONCEPTO", False),
        (300, "CUANTÍA", True),
        (370, "PRECIO", True),
        (460, "DEVENGOS", True),
        (550, "DEDUCCIONES", True),
    ):
        pg.text(x, y, title, "Sans-Bold", 7, right=right)
    y -= 17
    for dv in p.devengos:
        pg.text(46, y, dv.raw_label)
        if dv.units is not None and dv.price is not None:
            pg.text(300, y, rate(dv.units), right=True)
            pg.text(370, y, es(dv.price), right=True)
        pg.text(460, y, es(dv.amount), right=True)
        y -= 12
    for dd in p.deducciones:
        pg.text(46, y, dd.raw_label)
        pg.text(550, y, es(dd.amount), right=True)
        y -= 12
    pg.hline(40, 555, y + 7)
    y -= 6
    pg.text(46, y, labels["total_devengado"], "Sans-Bold", 8)
    pg.text(460, y, es(p.total_devengado), "Sans-Bold", 8, right=True)
    y -= 13
    pg.text(46, y, labels["total_deducir"], "Sans-Bold", 8)
    pg.text(550, y, es(p.total_deducir), "Sans-Bold", 8, right=True)
    y -= 22
    pg.box(330, y - 6, 225, 19, fill=True)
    pg.text(336, y, labels["liquido"], "Sans-Bold", 8.5)
    pg.text(550, y, es(p.liquido), "Sans-Bold", 9, right=True)

    # Employer contributions table: same labels as the deductions above, base and employer share.
    y -= 40
    pg.box(40, y - 4, 515, 15, fill=True)
    pg.text(46, y, labels["bases_table_header"].upper(), "Sans-Bold", 7)
    y -= 15
    for x, title, right in ((46, "CONCEPTO", False), (330, "BASE", True), (420, "TIPO %", True)):
        pg.text(x, y, title, "Sans-Bold", 6.5, right=right)
    pg.text(550, y, "APORTACIÓN EMPRESA", "Sans-Bold", 6.5, right=True)
    y -= 13
    by_concept = {dd.concept: dd for dd in p.deducciones}
    table: list[tuple[str, Decimal, Decimal | None]] = []
    for concept in ("contingencias_comunes", "at_ep", "desempleo", "formacion_profesional", "fogasa", "mei"):
        if concept == "at_ep":  # the AT/EP premium (tarifa de primas) is not in the rates file
            table.append((labels["at_ep"], p.bases.base_cp, None))
        elif concept == "fogasa":
            table.append((labels["fogasa"], p.bases.base_cp, r.fogasa.employer))
        elif concept in by_concept and by_concept[concept].base is not None:
            dd = by_concept[concept]
            assert dd.base is not None
            table.append((dd.raw_label, dd.base, _employer_rate(r, concept, contract)))
    extra = by_concept.get("horas_extra_cotizacion")
    if extra is not None and extra.base is not None:
        table.append((extra.raw_label, extra.base, _employer_rate(r, extra.concept, contract)))
    total = Decimal(0)
    for label, base, employer_rate in table:
        pg.text(46, y, label)
        pg.text(330, y, es(base), right=True)
        if employer_rate is not None:
            share = pct(base, employer_rate)
            total += share
            pg.text(420, y, rate(employer_rate), right=True)
            pg.text(550, y, es(share), right=True)
        y -= 12
    pg.hline(40, 555, y + 7)
    y -= 4
    pg.text(46, y, labels["total_empresa"], "Sans-Bold", 7.5)
    pg.text(550, y, es(total), "Sans-Bold", 7.5, right=True)
    y -= 22
    pg.text(46, y, labels["base_irpf"], size=7.5)
    pg.text(260, y, es(p.bases.base_irpf), right=True)
    pg.text(330, y, labels["tipo_irpf"], size=7.5)
    pg.text(550, y, rate(p.bases.tipo_irpf) + " %", right=True)
    pg.text(40, 60, "Recibí", size=7.5)
    pg.save()


# --------------------------------------------------------------------------------------------- abbrev
def abbrev(p: Payslip, path: Path, labels: dict[str, str], address: str) -> None:
    pg, h = Page(path), p.header
    pg.text(30, 808, f"{h.empresa.upper()}   CIF {h.cif}   CCC {h.ccc}", "Sans-Bold", 8)
    pg.text(30, 797, address.upper(), size=7)
    pg.text(30, 782, f"TRABAJADOR {h.trabajador.upper()}   DNI {h.nif}   N.A.F. {h.naf}", size=7.5)
    pg.text(
        30,
        771,
        f"GRUPO {h.grupo_cotizacion}   CATEGORÍA {h.categoria.upper()}   ANTIGÜEDAD {d(h.antiguedad)}",
        size=7.5,
    )
    period = f"PERIODO {d(h.periodo_desde)} - {d(h.periodo_hasta)}   DÍAS {h.dias}"
    pg.text(30, 760, f"{period}   {jornada(p, 'Jorn. parcial').upper()}", size=7.5)

    y = 738
    pg.box(30, y - 4, 535, 14, fill=True)
    for x, title, right in (
        (95, "CUANT.", True),
        (105, "CONCEPTO", False),
        (330, "PRECIO", True),
        (440, "DEVENGOS", True),
        (555, "DEDUCCIONES", True),
    ):
        pg.text(x, y, title, "Sans-Bold", 6.5, right=right)
    y -= 15
    for dv in p.devengos:
        if dv.units is not None and dv.price is not None:
            pg.text(95, y, rate(dv.units), right=True)
            pg.text(330, y, es(dv.price), right=True)
        pg.text(105, y, dv.raw_label.upper(), size=7.5)
        pg.text(440, y, es(dv.amount), size=7.5, right=True)
        y -= 11
    for dd in p.deducciones:
        if dd.base is not None and dd.rate is not None:
            pg.text(95, y, es(dd.base), size=7.5, right=True)
            pg.text(330, y, rate(dd.rate), size=7.5, right=True)
        pg.text(105, y, dd.raw_label.upper(), size=7.5)
        pg.text(555, y, es(dd.amount), size=7.5, right=True)
        y -= 11
    pg.hline(30, 565, y + 6)
    y -= 12
    pg.box(30, y - 5, 535, 16)
    runs = (
        (36, labels["total_devengado"].upper(), 200, es(p.total_devengado)),
        (215, labels["total_deducir"].upper(), 370, es(p.total_deducir)),
        (385, labels["liquido"].upper(), 559, es(p.liquido)),
    )
    for lx, label, vx, value in runs:
        pg.text(lx, y, label, "Sans-Bold", 7.5)
        pg.text(vx, y, value, "Sans-Bold", 8, right=True)
    y -= 22
    b = p.bases
    bases = (
        (36, labels["base_cc"].upper(), 160, es(b.base_cc)),
        (175, labels["base_cp"].upper(), 300, es(b.base_cp)),
        (315, labels["base_irpf"].upper(), 440, es(b.base_irpf)),
        (455, labels["tipo_irpf"].upper(), 559, rate(b.tipo_irpf)),
    )
    for lx, label, vx, value in bases:
        pg.text(lx, y, label, size=7)
        pg.text(vx, y, value, size=7.5, right=True)
    pg.save()


LAYOUT_RENDERERS: dict[str, Callable[[Payslip, Path, dict[str, str], str], None]] = {
    "classic": classic,
    "columns": columns,
    "compact": compact,
    "coded": coded,
    "footbases": footbases,
    "abbrev": abbrev,
}
