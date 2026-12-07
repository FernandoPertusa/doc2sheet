"""PaddleOCR PP-StructureV3 over the benchmark pages. Writes out/bench/engines/paddle.json.

Usage (from this folder): uv run python run.py --bench ../../../out/bench

Pipeline settings: table recognition on (the reason to test this engine); formula, seal and chart
recognition off (not in payslips); document orientation and unwarping off (pages arrive deskewed by
the shared layer-2 step). Scoring uses the pipeline's overall OCR lines (text + box), like every
other engine, so the shared extractor sees the same kind of input.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from importlib.metadata import version
from pathlib import Path
from typing import Any

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

from paddleocr import PaddleOCR, PPStructureV3  # imported after the env var on purpose
from PIL import Image

SETTINGS = {
    "use_doc_orientation_classify": False,
    "use_doc_unwarping": False,
    "use_table_recognition": True,
    "use_formula_recognition": False,
    "use_seal_recognition": False,
    "use_chart_recognition": False,
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench", type=Path, required=True)
    parser.add_argument(
        "--mode",
        choices=("structure", "ocr"),
        default="structure",
        help="structure: full PP-StructureV3; ocr: PP-OCRv6 medium text lines only (no layout/tables)",
    )
    args = parser.parse_args()

    if args.mode == "ocr":
        run_ocr_only(args.bench)
        return
    pipeline = PPStructureV3(**SETTINGS)
    pages = sorted((args.bench / "pages").glob("*.png"))
    list(pipeline.predict(str(pages[0])))  # warm-up: model load is not per-page cost
    out = []
    for path in pages:
        start = time.perf_counter()
        results = list(pipeline.predict(str(path)))
        seconds = time.perf_counter() - start
        res = results[0].json["res"]
        ocr = res["overall_ocr_res"]
        boxes = [
            {"text": t, "x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3]}
            for t, b in zip(ocr["rec_texts"], ocr["rec_boxes"], strict=True)
        ]
        width, height = Image.open(path).size
        out.append(
            {
                "id": path.stem,
                "seconds": seconds,
                "width": width,
                "height": height,
                "boxes": boxes,
                "text": None,
                "tables": len(res.get("table_res_list", [])),
            }
        )
        print(f"{path.stem}: {seconds:.2f}s, {len(boxes)} lines, {out[-1]['tables']} tables", flush=True)
    result = {
        "engine": "PaddleOCR PP-StructureV3",
        "version": f"paddleocr {version('paddleocr')}, paddlepaddle {version('paddlepaddle')}",
        "threads": None,
        "notes": f"CPU, library default threads; settings {SETTINGS}",
        "pages": out,
    }
    (args.bench / "engines" / "paddle.json").write_text(json.dumps(result, ensure_ascii=False, default=float))


# Detection + recognition only. The layer-2 engine chosen by the benchmark; worker.py (used by the
# app) imports these so production and benchmark run the same configuration. Model names pinned:
# paddleocr 3.8's default is PP-OCRv6 medium, and a library upgrade must not swap it silently.
OCR_MODELS = {
    "text_detection_model_name": "PP-OCRv6_medium_det",
    "text_recognition_model_name": "PP-OCRv6_medium_rec",
}
OCR_SETTINGS = {
    **OCR_MODELS,
    "use_doc_orientation_classify": False,
    "use_doc_unwarping": False,
    "use_textline_orientation": False,
}


def ocr_boxes(res: dict[str, Any]) -> list[dict[str, Any]]:
    scores = res.get("rec_scores") or [1.0] * len(res["rec_texts"])
    return [
        {
            "text": t,
            "x0": float(b[0]),
            "y0": float(b[1]),
            "x1": float(b[2]),
            "y1": float(b[3]),
            "score": float(sc),
        }
        for t, b, sc in zip(res["rec_texts"], res["rec_boxes"], scores, strict=True)
    ]


def run_ocr_only(bench: Path) -> None:
    """PP-OCRv6 medium detection + recognition only: Paddle's OCR without the layout/table cost."""
    settings = OCR_SETTINGS
    ocr = PaddleOCR(**settings)
    pages = sorted((bench / "pages").glob("*.png"))
    list(ocr.predict(str(pages[0])))  # warm-up
    out = []
    for path in pages:
        start = time.perf_counter()
        results = list(ocr.predict(str(path)))  # consume the generator inside the timed block
        seconds = time.perf_counter() - start
        boxes = ocr_boxes(results[0].json["res"])
        width, height = Image.open(path).size
        out.append(
            {
                "id": path.stem,
                "seconds": seconds,
                "width": width,
                "height": height,
                "boxes": boxes,
                "text": None,
            }
        )
        print(f"{path.stem}: {seconds:.2f}s, {len(boxes)} lines", flush=True)
    result = {
        "engine": "PaddleOCR PP-OCRv6 medium (OCR only)",
        "version": f"paddleocr {version('paddleocr')}, paddlepaddle {version('paddlepaddle')}",
        "threads": None,
        "notes": f"CPU, library default threads; settings {settings}",
        "pages": out,
    }
    (bench / "engines" / "paddle-ocr.json").write_text(json.dumps(result, ensure_ascii=False, default=float))


if __name__ == "__main__":
    main()
