"""Spanish payslip (nómina) schema: header, devengos, deducciones, bases.

Amounts are Decimal with 2 decimals; rates are Decimal percentages (4.70 means 4.70 %).
Concept identity is the canonical concept from config/concepts.yaml, never the printed label.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

Money = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]
Percent = Annotated[Decimal, Field(ge=0, le=100, max_digits=6, decimal_places=3)]


class ContractType(StrEnum):
    INDEFINIDO = "indefinido"
    TEMPORAL = "temporal"


class DevengoKind(StrEnum):
    SALARIAL = "salarial"
    NO_SALARIAL = "no_salarial"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Header(_Model):
    empresa: str
    cif: str
    ccc: str = Field(description="Código cuenta de cotización")
    trabajador: str
    nif: str
    naf: str = Field(description="Nº de afiliación a la Seguridad Social")
    categoria: str
    grupo_cotizacion: int = Field(ge=1, le=11)
    antiguedad: date
    periodo_desde: date
    periodo_hasta: date
    dias: int = Field(ge=1, le=31)

    @model_validator(mode="after")
    def _period_order(self) -> Header:
        if self.periodo_hasta < self.periodo_desde:
            raise ValueError("periodo_hasta before periodo_desde")
        return self


class Devengo(_Model):
    concept: str = Field(description="canonical concept id")
    raw_label: str
    kind: DevengoKind
    amount: Money
    units: Decimal | None = Field(default=None, description="e.g. hours for horas extra")
    price: Money | None = None


class Deduccion(_Model):
    concept: str = Field(description="canonical concept id")
    raw_label: str
    amount: Money
    base: Money | None = Field(default=None, description="base the rate applies to, when printed")
    rate: Percent | None = None


class Bases(_Model):
    base_cc: Money = Field(description="base de contingencias comunes")
    base_cp: Money = Field(description="base de contingencias profesionales (desempleo/FOGASA/FP)")
    base_irpf: Money
    base_horas_extra: Money = Decimal("0.00")
    tipo_irpf: Percent


class Payslip(_Model):
    header: Header
    devengos: tuple[Devengo, ...]
    total_devengado: Money
    deducciones: tuple[Deduccion, ...]
    total_deducir: Money
    liquido: Money
    bases: Bases
    contract_type: ContractType | None = Field(
        default=None, description="known for generated payslips; often not printed on real ones"
    )
    part_time_hours: Decimal | None = Field(default=None, description="hours worked in the month, part-time")

    def deduccion(self, concept: str) -> Deduccion | None:
        return next((d for d in self.deducciones if d.concept == concept), None)

    def devengo(self, concept: str) -> Devengo | None:
        return next((d for d in self.devengos if d.concept == concept), None)
