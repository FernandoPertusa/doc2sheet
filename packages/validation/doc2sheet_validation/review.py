"""Green or amber per field, and the payslip's status, from confidence and the §6 checks.

A field is amber when any of these holds; each reason is kept so a reviewer sees why:
- required (config/review.yaml) and not read;
- confidence below the threshold (config/review.yaml);
- an identifier whose check digit does not hold;
- it takes part in a check that failed (every input of that check: we cannot tell which one is wrong).
A payslip is `valid` only with every field green and no failed check; otherwise `review`. Nothing amber
is ever presented as validated.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Literal

import yaml
from doc2sheet_schemas.identifiers import cif_is_valid, mod97_is_valid, nif_is_valid

from doc2sheet_validation.checks import CheckResult, RatesFor, Status, rates_from_config, validate

REVIEW_FILE = Path(__file__).resolve().parents[3] / "config" / "review.yaml"
IDENTIFIERS = {"nif": nif_is_valid, "cif": cif_is_valid, "naf": mod97_is_valid, "ccc": mod97_is_valid}

Colour = Literal["green", "amber"]


@dataclass(frozen=True)
class Policy:
    threshold: float
    required: tuple[str, ...]


@cache
def load_policy(path: Path = REVIEW_FILE) -> Policy:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Policy(float(Decimal(str(data["confidence_threshold"]))), tuple(data["required"]))


@dataclass(frozen=True)
class FieldReview:
    key: str
    status: Colour
    reasons: tuple[str, ...] = ()
    failed_checks: tuple[int, ...] = ()


@dataclass(frozen=True)
class Review:
    fields: dict[str, FieldReview]
    checks: list[CheckResult]
    status: Literal["valid", "review"]
    confidence: float  # lowest confidence of any field read (1.0 if none)
    amber: list[str] = field(default_factory=list)


def review(
    values: Mapping[str, object],
    confidence: Mapping[str, float],
    policy: Policy | None = None,
    rates_for: RatesFor = rates_from_config,
) -> Review:
    policy = policy or load_policy()
    checks = validate(values, rates_for)
    reasons: dict[str, list[str]] = {k: [] for k in (*values, *policy.required)}
    failed: dict[str, list[int]] = {k: [] for k in reasons}

    for key in policy.required:
        if values.get(key) is None:
            reasons[key].append("not found")
    for key, value in values.items():
        score = confidence.get(key, 1.0)
        if score < policy.threshold:
            reasons[key].append(f"confidence {score:.2f} < {policy.threshold:.2f}")
        check_digit = IDENTIFIERS.get(key)
        if check_digit is not None and not check_digit(str(value)):
            reasons[key].append("check digit does not hold")
    for check in checks:
        if check.status is Status.FAIL:
            for key in check.fields:
                if key in reasons:
                    reasons[key].append(f"check {check.id} failed")
                    failed[key].append(check.id)

    fields = {
        k: FieldReview(k, "amber" if why else "green", tuple(why), tuple(failed[k]))
        for k, why in reasons.items()
    }
    amber = sorted(k for k, f in fields.items() if f.status == "amber")
    any_failed = any(c.status is Status.FAIL for c in checks)
    return Review(
        fields=fields,
        checks=checks,
        status="review" if amber or any_failed else "valid",
        confidence=min((confidence.get(k, 1.0) for k in values), default=1.0),
        amber=amber,
    )
