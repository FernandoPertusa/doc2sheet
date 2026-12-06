"""Check that every figure in config/rates/<year>.yaml appears verbatim in its official source.

Usage: python tools/rates/verify_rates.py config/rates/2026.yaml [--source-file saved.html]

Downloads `source.url` from the YAML (or reads --source-file), strips the HTML, and looks for
each decimal figure in Spanish notation (5101.20 -> "5.101,20"). Exit code 1 if any is missing.
This guards against typos and against figures that were derived or remembered instead of read.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

import yaml

FIGURE = re.compile(r"\d+\.\d+")


def collect_figures(node: Any) -> set[str]:
    """All decimal-string values in the YAML tree (rates and amounts are stored as strings)."""
    if isinstance(node, dict):
        return set().union(*(collect_figures(v) for v in node.values())) if node else set()
    if isinstance(node, list):
        return set().union(*(collect_figures(v) for v in node)) if node else set()
    if isinstance(node, str) and FIGURE.fullmatch(node):
        return {node}
    return set()


def spanish_forms(figure: str) -> list[str]:
    """5101.20 -> ["5.101,20"]; 5.50 -> ["5,50", "5,5"]; 8.00 -> ["8,00", "8"]."""
    integer, decimals = figure.split(".")
    grouped = f"{int(integer):,}".replace(",", ".")
    forms = [f"{grouped},{decimals}"]
    trimmed = decimals.rstrip("0")
    forms.append(f"{grouped},{trimmed}" if trimmed else grouped)
    return forms


def html_to_text(raw: str) -> str:
    raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", raw, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return re.sub(r"\s+", " ", text)


def missing_figures(config: dict[str, Any], source_text: str) -> list[str]:
    figures = sorted(collect_figures(config), key=float)
    return [f for f in figures if not any(form in source_text for form in spanish_forms(f))]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("rates_file", type=Path)
    parser.add_argument("--source-file", type=Path, help="use a saved copy instead of downloading")
    args = parser.parse_args()

    config = yaml.safe_load(args.rates_file.read_text(encoding="utf-8"))
    if args.source_file:
        raw = args.source_file.read_text(encoding="utf-8", errors="replace")
    else:
        url = config["source"]["url"]
        if not url.startswith("https://"):
            print(f"refusing non-https source URL: {url}")
            return 2
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})  # noqa: S310 (https checked)
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (https checked)
            raw = response.read().decode("utf-8", errors="replace")

    missing = missing_figures(config, html_to_text(raw))
    total = len(collect_figures(config))
    if missing:
        print(f"{args.rates_file}: {len(missing)}/{total} figures not found in source: {', '.join(missing)}")
        return 1
    print(f"{args.rates_file}: all {total} figures found in {config['source']['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
