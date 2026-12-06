"""SumoOCR tiny over the benchmark pages. Writes out/bench/engines/sumoocr.json (see benchmark_ocr).

Usage (from this folder): uv run python run.py --bench ../../../out/bench [--threads N]
"""

from __future__ import annotations

import argparse
import json
import os
import time
from importlib.metadata import version
from pathlib import Path

from PIL import Image
from sumoocr import SumoOCR


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=None, help="default: library default")
    args = parser.parse_args()

    ocr = SumoOCR(threads=args.threads) if args.threads else SumoOCR()
    pages = sorted((args.bench / "pages").glob("*.png"))
    ocr(Image.open(pages[0]).convert("RGB"))  # warm-up: model load is not per-page cost
    out = []
    for path in pages:
        image = Image.open(path).convert("RGB")
        start = time.perf_counter()
        lines = list(ocr(image))
        seconds = time.perf_counter() - start
        boxes = []
        for line in lines:
            xs = [p[0] for p in line.box]
            ys = [p[1] for p in line.box]
            boxes.append({"text": line.text, "x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys)})
        out.append(
            {
                "id": path.stem,
                "seconds": seconds,
                "width": image.width,
                "height": image.height,
                "boxes": boxes,
                "text": None,
            }
        )
        print(f"{path.stem}: {seconds:.2f}s, {len(boxes)} lines", flush=True)
    result = {
        "engine": "SumoOCR tiny",
        "version": version("sumoocr"),
        "threads": args.threads,
        "notes": f"onnxruntime CPU; default text_score; {os.cpu_count()} logical CPUs available",
        "pages": out,
    }
    (args.bench / "engines" / "sumoocr.json").write_text(
        json.dumps(result, ensure_ascii=False, default=float)
    )


if __name__ == "__main__":
    main()
