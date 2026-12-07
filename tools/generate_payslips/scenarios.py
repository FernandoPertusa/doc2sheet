"""Deterministic scenario matrix: 4 synthetic employers x 5 situations per batch of 20.

Situations, per employer: indefinido full time, temporal full time, part time, a month with
horas extra, a month with paga extra. Concept sets, groups, salaries and IRPF vary by seed.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from doc2sheet_schemas import ContractType
from doc2sheet_schemas.concepts import load_concepts

from generate_payslips import identities
from generate_payslips.payroll import Employer, Scenario, Worker

# Default batch: the four layouts of the Phase 1 benchmark, so `--seed 42` keeps producing the same 20.
LAYOUTS = ("classic", "columns", "compact", "coded")
EXTRA_LAYOUTS = ("footbases", "abbrev")
ALL_LAYOUTS = LAYOUTS + EXTRA_LAYOUTS
SITUATIONS = ("indefinido", "temporal", "part_time", "horas_extra", "paga_extra")

# Fictitious company names (no real business): adjective + noun + legal form.
COMPANY_WORDS = (
    ["Nórdica", "Atlántica", "Brisa", "Cumbre", "Horizonte", "Vértice", "Aurora", "Delta"],
    ["Logística", "Ingeniería", "Servicios", "Alimentación", "Software", "Montajes", "Retail", "Consultores"],
)
STREETS = ["C/ Mayor", "Av. de la Constitución", "C/ del Río", "Paseo de la Estación", "C/ Industria"]
CITIES = ["Valencia", "Zaragoza", "Málaga", "Valladolid", "Murcia", "Bilbao"]

# Salary bands per grupo de cotización (full-time monthly salario base).
SALARY_BANDS = {
    1: (2600, 4700),
    2: (2000, 3200),
    3: (1700, 2500),
    4: (1350, 1900),
    5: (1350, 1900),
    6: (1250, 1700),
    7: (1250, 1700),
}
CATEGORIES = {
    1: "Titulado superior",
    2: "Titulado medio",
    3: "Jefe de equipo",
    4: "Ayudante",
    5: "Oficial administrativo",
    6: "Subalterno",
    7: "Auxiliar administrativo",
}


@dataclass(frozen=True)
class Planned:
    id: str
    layout: str
    situation: str
    scenario: Scenario


def _money(rng: random.Random, low: float, high: float) -> Decimal:
    return Decimal(f"{rng.uniform(low, high):.2f}")


def _employer(rng: random.Random) -> Employer:
    name = f"{rng.choice(COMPANY_WORDS[0])} {rng.choice(COMPANY_WORDS[1])} S.L."
    address = f"{rng.choice(STREETS)}, {rng.randint(1, 180)}, {rng.choice(CITIES)}"
    return Employer(name=name, cif=identities.cif(rng), ccc=identities.ccc(rng), address=address)


def _labels(rng: random.Random, layout: str) -> dict[str, str]:
    """One printed label per concept, fixed per employer (real payroll systems are consistent)."""
    concepts = load_concepts()
    labels = {c: rng.choice(syn) for c, (_, syn) in concepts.devengos.items()}
    labels |= {c: rng.choice(syn) for c, syn in concepts.deducciones.items()}
    labels |= {c: rng.choice(syn) for c, syn in concepts.totals.items()}
    labels |= {c: rng.choice(syn) for c, syn in concepts.bases.items()}
    if layout == "abbrev":
        labels |= {c: rng.choice(syn) for c, syn in concepts.short.items()}
    if layout == "footbases":
        table = concepts.bases_table
        labels["bases_table_header"] = rng.choice(table.headers)
        labels |= {row: rng.choice(syn) for row, (_, syn) in table.employer_rows.items()}
    return labels


def plan(count: int, seed: int, year: int, layouts: tuple[str, ...] = LAYOUTS) -> list[Planned]:
    rng = random.Random(seed)
    employers = [(_employer(rng), layout, _labels(rng, layout)) for layout in layouts]
    planned: list[Planned] = []
    for n in range(count):
        employer, layout, labels = employers[n % len(employers)]
        situation = SITUATIONS[(n // len(employers)) % len(SITUATIONS)]
        grupo = rng.randint(1, 7)
        low, high = SALARY_BANDS[grupo]
        hired = date(rng.randint(2008, year - 1), rng.randint(1, 12), rng.randint(1, 28))
        trienios = (year - hired.year) // 3
        worker = Worker(
            name=identities.person_name(rng),
            nif=identities.nif(rng),
            naf=identities.naf(rng),
            categoria=CATEGORIES[grupo],
            grupo=grupo,
            antiguedad=hired,
        )

        month = (
            rng.choice((6, 12)) if situation == "paga_extra" else rng.choice((1, 2, 3, 4, 5, 7, 8, 9, 10, 11))
        )
        horas = Decimal(rng.randint(4, 18)) if situation == "horas_extra" else Decimal(0)
        scenario = Scenario(
            employer=employer,
            worker=worker,
            year=year,
            month=month,
            contract=ContractType.TEMPORAL if situation == "temporal" else ContractType.INDEFINIDO,
            salario_base=_money(rng, low, high),
            tipo_irpf=Decimal(f"{rng.uniform(2, 24):.2f}"),
            plus_convenio=_money(rng, 40, 220) if rng.random() < 0.7 else Decimal(0),
            antiguedad=Decimal(trienios * rng.choice((18, 25, 32))),
            complemento_puesto=_money(rng, 60, 450) if rng.random() < 0.4 else Decimal(0),
            plus_transporte=_money(rng, 30, 120) if rng.random() < 0.5 else Decimal(0),
            dietas=_money(rng, 20, 260) if rng.random() < 0.3 else Decimal(0),
            horas_extra_horas=horas,
            horas_extra_precio=_money(rng, 14, 32) if horas else Decimal(0),
            part_time_fraction=Decimal(rng.choice(("0.5", "0.625", "0.75")))
            if situation == "part_time"
            else None,
            labels=labels,
        )
        planned.append(Planned(id=f"ps-{n + 1:03d}", layout=layout, situation=situation, scenario=scenario))
    return planned
