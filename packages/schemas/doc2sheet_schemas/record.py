"""What the pipeline knows about one payslip: every field as read, with where and how sure.

A `PayslipRecord` is the unit passed from extraction to validation, export and (Phase 3) the review UI
and database. Values are typed by their key (`field_type`): dates for the period, integers for días and
grupo, strings for identifiers, Decimal for every amount, base and rate. A human correction is stored
next to the value read, never over it.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Value = Decimal | int | date | str
BBox = tuple[float, float, float, float]  # x0, y0, x1, y1 in 1/1000 of page width / height

DATE_FIELDS = frozenset({"periodo_desde", "periodo_hasta"})
INT_FIELDS = frozenset({"dias", "grupo"})
TEXT_FIELDS = frozenset({"cif", "ccc", "nif", "naf"})


def field_type(key: str) -> type:
    if key in DATE_FIELDS:
        return date
    if key in INT_FIELDS:
        return int
    if key in TEXT_FIELDS:
        return str
    return Decimal


def coerce(key: str, raw: object) -> Value | None:
    """Parse a value for `key` from Python or JSON form ("2026-10-01", "1234.56", 30)."""
    if raw is None or raw == "":
        return None
    kind = field_type(key)
    if kind is date:
        return raw if isinstance(raw, date) else date.fromisoformat(str(raw))
    if kind is int:
        if isinstance(raw, bool):
            raise ValueError(f"{key}: not an integer")
        return int(str(raw))
    if kind is str:
        return str(raw).strip().upper()
    amount = Decimal(str(raw).replace(",", ".")) if not isinstance(raw, Decimal) else raw
    if not amount.is_finite():
        raise ValueError(f"{key}: not a number")
    return amount.quantize(Decimal("0.01"))


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FieldValue(_Model):
    key: str = Field(description="canonical field key, e.g. 'liquido', 'devengos.salario_base'")
    value: Value | None = Field(description="as read from the document")
    raw_label: str | None = Field(default=None, description="the label it was read under, as printed")
    bbox: BBox | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    corrected: Value | None = Field(default=None, description="set by a reviewer; the value read is kept")

    @model_validator(mode="before")
    @classmethod
    def _typed(cls, data: object) -> object:
        if isinstance(data, dict) and "key" in data:
            data = dict(data)
            for name in ("value", "corrected"):
                if name in data:
                    data[name] = coerce(str(data["key"]), data[name])
        return data

    @property
    def effective(self) -> Value | None:
        return self.corrected if self.corrected is not None else self.value


class PayslipRecord(_Model):
    source_file: str
    file_sha256: str = Field(min_length=64, max_length=64)
    page: int = Field(default=1, ge=1)
    route: Literal["native", "ocr"]
    engine: str
    engine_version: str
    seconds: float = Field(ge=0.0)
    deskew_degrees: float = 0.0
    fields: dict[str, FieldValue]

    @field_validator("fields")
    @classmethod
    def _keys_match(cls, fields: dict[str, FieldValue]) -> dict[str, FieldValue]:
        for key, f in fields.items():
            if f.key != key:
                raise ValueError(f"field stored under {key!r} has key {f.key!r}")
        return fields

    def values(self) -> dict[str, Value]:
        """Effective values (corrections applied), missing fields omitted."""
        return {k: v for k, f in self.fields.items() if (v := f.effective) is not None}

    def confidence(self) -> dict[str, float]:
        """Per-field confidence; a corrected field is certain."""
        return {k: 1.0 if f.corrected is not None else f.confidence for k, f in self.fields.items()}
