"""Load config/rates/<year>.yaml into Decimals. The YAML is the only source of figures."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from doc2sheet_schemas.payslip import ContractType

REPO_ROOT = Path(__file__).resolve().parents[3]
RATES_DIR = REPO_ROOT / "config" / "rates"


@dataclass(frozen=True)
class Split:
    total: Decimal
    employer: Decimal
    worker: Decimal


@dataclass(frozen=True)
class Group:
    label: str
    period: str  # "month" | "day"
    min: Decimal
    max: Decimal


@dataclass(frozen=True)
class Rates:
    year: int
    source_url: str
    max_base_monthly: Decimal
    groups: dict[int, Group]
    part_time_min_per_hour: dict[int, Decimal]
    contingencias_comunes: Split
    mei: Split
    desempleo: dict[ContractType, Split]
    fogasa: Split
    formacion_profesional: Split
    horas_extra_fuerza_mayor: Split
    horas_extra_resto: Split


def _split(node: dict[str, Any]) -> Split:
    return Split(Decimal(node["total"]), Decimal(node["employer"]), Decimal(node["worker"]))


def load_rates(year: int, rates_dir: Path = RATES_DIR) -> Rates:
    path = rates_dir / f"{year}.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data["year"] != year:
        raise ValueError(f"{path} declares year {data['year']}")
    r = data["rates"]
    return Rates(
        year=year,
        source_url=data["source"]["url"],
        max_base_monthly=Decimal(data["max_base_monthly"]),
        groups={
            int(k): Group(v["label"], v["period"], Decimal(v["min"]), Decimal(v["max"]))
            for k, v in data["contribution_groups"].items()
        },
        part_time_min_per_hour={int(k): Decimal(v) for k, v in data["part_time_min_base_per_hour"].items()},
        contingencias_comunes=_split(r["contingencias_comunes"]),
        mei=_split(r["mei"]),
        desempleo={ContractType(k): _split(v) for k, v in r["desempleo"].items()},
        fogasa=_split(r["fogasa"]),
        formacion_profesional=_split(r["formacion_profesional"]),
        horas_extra_fuerza_mayor=_split(r["horas_extra"]["fuerza_mayor"]),
        horas_extra_resto=_split(r["horas_extra"]["resto"]),
    )
