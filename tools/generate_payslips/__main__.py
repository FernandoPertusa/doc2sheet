"""Generate synthetic payslips: native PDF, degraded scan PDF and ground-truth JSON for each.

Usage: uv run python -m generate_payslips --out out/synthetic --count 20 --seed 42 [--year 2026]
       [--layouts classic,columns,compact,coded | footbases,abbrev | all]

Layout of the output folder:
  native/<id>.pdf   text-layer PDF straight from the "payroll system"
  scan/<id>.pdf     image-only PDF, rotated/noisy/blurred at 150 dpi
  truth/<id>.json   the Payslip (packages/schemas) plus layout, situation and degradation
  manifest.json     one entry per payslip, and the generator parameters
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from doc2sheet_schemas.rates import load_rates

from generate_payslips.checks import arithmetic_errors
from generate_payslips.degrade import draw, scan_pdf
from generate_payslips.payroll import build_payslip
from generate_payslips.plant import CHECKS, plant
from generate_payslips.render import LAYOUT_RENDERERS
from generate_payslips.scenarios import ALL_LAYOUTS, LAYOUTS, plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic Spanish payslips")
    parser.add_argument("--out", type=Path, default=Path("out/synthetic"))
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--year", type=int, default=2026)
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument(
        "--layouts",
        default=",".join(LAYOUTS),
        help="comma-separated layouts, or 'all' (default: the four Phase 1 layouts)",
    )
    parser.add_argument(
        "--plant-errors",
        action="store_true",
        help="break check N of §6 in payslip N (N = 1..10), for validation tests; marked in truth",
    )
    args = parser.parse_args(argv)
    layouts = ALL_LAYOUTS if args.layouts == "all" else tuple(args.layouts.split(","))
    unknown = set(layouts) - set(ALL_LAYOUTS)
    if unknown:
        parser.error(f"unknown layouts: {', '.join(sorted(unknown))}")

    rates = load_rates(args.year)
    for sub in ("native", "scan", "truth"):
        (args.out / sub).mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed + 1)  # separate stream for degradation
    manifest: list[dict[str, str]] = []
    for item in plan(args.count, args.seed, args.year, layouts):
        payslip = build_payslip(item.scenario, rates)
        errors = arithmetic_errors(payslip, rates)
        if errors:  # never write a payslip whose own arithmetic is wrong
            print(f"{item.id}: generator bug, arithmetic does not hold: {errors}", file=sys.stderr)
            return 1
        planted = None
        if args.plant_errors and len(manifest) < len(CHECKS):
            planted = CHECKS[len(manifest)]
            payslip = plant(payslip, planted, rates)
        native = args.out / "native" / f"{item.id}.pdf"
        scan = args.out / "scan" / f"{item.id}.pdf"
        LAYOUT_RENDERERS[item.layout](payslip, native, item.scenario.labels, item.scenario.employer.address)
        degradation = draw(rng, args.dpi)
        scan_pdf(native, scan, degradation, rng)
        truth = {
            "id": item.id,
            "layout": item.layout,
            "situation": item.situation,
            "planted_check": planted,
            "labels": item.scenario.labels,
            "degradation": degradation.as_dict(),
            "payslip": payslip.model_dump(mode="json"),
        }
        (args.out / "truth" / f"{item.id}.json").write_text(json.dumps(truth, indent=2, ensure_ascii=False))
        manifest.append(
            {
                "id": item.id,
                "layout": item.layout,
                "situation": item.situation,
                "native": str(native.relative_to(args.out)),
                "scan": str(scan.relative_to(args.out)),
            }
        )
    params = {
        "count": args.count,
        "seed": args.seed,
        "year": args.year,
        "dpi": args.dpi,
        "layouts": list(layouts),
        "plant_errors": args.plant_errors,
        "rates_source": rates.source_url,
    }
    (args.out / "manifest.json").write_text(json.dumps({"params": params, "payslips": manifest}, indent=2))
    print(f"{len(manifest)} payslips -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
