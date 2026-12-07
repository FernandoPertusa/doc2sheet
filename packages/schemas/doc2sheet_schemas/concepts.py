"""Canonical concepts and their printed synonyms, from config/concepts.yaml."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from doc2sheet_schemas.payslip import DevengoKind

CONCEPTS_FILE = Path(__file__).resolve().parents[3] / "config" / "concepts.yaml"


def normalize_label(label: str) -> str:
    """Case-, accent- and punctuation-insensitive form used for matching."""
    stripped = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    no_dots = stripped.lower().replace(".", "")  # "I.R.P.F." -> "irpf", "Sal. base" -> "sal base"
    return re.sub(r"[^a-z0-9%]+", " ", no_dots).strip()


@dataclass(frozen=True)
class BasesTable:
    """The employer contributions table: headers that open it, and which base each row's base holds."""

    headers: tuple[str, ...]
    carries: dict[str, str | None]  # deduction concept -> base key
    employer_rows: dict[str, tuple[str | None, tuple[str, ...]]]  # row key -> (base key, synonyms)


@dataclass(frozen=True)
class Concepts:
    devengos: dict[str, tuple[DevengoKind, tuple[str, ...]]]
    deducciones: dict[str, tuple[str, ...]]
    totals: dict[str, tuple[str, ...]]
    bases: dict[str, tuple[str, ...]]
    short: dict[str, tuple[str, ...]]  # concept/total/base key -> abbreviated labels
    bases_table: BasesTable
    header: dict[str, tuple[str, ...]]  # dias, grupo, horas_jornada -> labels

    def labels_for(self, key: str, full: tuple[str, ...]) -> tuple[str, ...]:
        """Every label the extractor accepts for a key: full synonyms, then abbreviations."""
        return full + self.short.get(key, ())


@cache
def load_concepts(path: Path = CONCEPTS_FILE) -> Concepts:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    table = data["bases_table"]
    return Concepts(
        devengos={k: (DevengoKind(v["kind"]), tuple(v["synonyms"])) for k, v in data["devengos"].items()},
        deducciones={k: tuple(v["synonyms"]) for k, v in data["deducciones"].items()},
        totals={k: tuple(v) for k, v in data["totals"].items()},
        bases={k: tuple(v) for k, v in data["bases"].items()},
        short={k: tuple(v) for k, v in data["short"].items()},
        header={k: tuple(v) for k, v in data["header"].items()},
        bases_table=BasesTable(
            headers=tuple(table["headers"]),
            carries=dict(table["carries"]),
            employer_rows={
                k: (v["carries"], tuple(v["synonyms"])) for k, v in table["employer_rows"].items()
            },
        ),
    )
