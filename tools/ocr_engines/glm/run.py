"""GLM-OCR 0.9B ("Text Recognition:" prompt) over the benchmark pages. Writes out/bench/engines/glm.json.

Usage (from this folder):
  HF_HUB_OFFLINE=1 uv run python run.py --bench ../../../out/bench [--limit N]

Runs fully offline (weights pinned to REVISION and downloaded beforehand). Each page's output is saved
to out/bench/engines/glm.partial/<id>.json as soon as it finishes, so a long CPU run can resume; the
final glm.json is assembled when all pages are done. fp32 on CPU: Zen 3 has no native bf16.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from importlib.metadata import version
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import torch  # imported after the env vars on purpose
from PIL import Image
from transformers import AutoModelForImageTextToText, AutoProcessor

MODEL = "zai-org/GLM-OCR"
REVISION = "2e85a62840ccac27daa451df36c736c4636b8628"  # weights sha256 a16eb0de…9498815, verified 2026-12-06
PROMPT = "Text Recognition:"
MAX_NEW_TOKENS = 4096


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=None, help="only the first N pages (timing probe)")
    args = parser.parse_args()

    partial = args.bench / "engines" / "glm.partial"
    partial.mkdir(parents=True, exist_ok=True)
    processor = AutoProcessor.from_pretrained(MODEL, revision=REVISION)
    model = AutoModelForImageTextToText.from_pretrained(MODEL, revision=REVISION, dtype=torch.float32)
    model.eval()

    pages = sorted((args.bench / "pages").glob("*.png"))[: args.limit]
    for path in pages:
        done = partial / f"{path.stem}.json"
        if done.exists():
            continue
        image = Image.open(path).convert("RGB")
        messages = [
            {"role": "user", "content": [{"type": "image", "image": image}, {"type": "text", "text": PROMPT}]}
        ]
        inputs = processor.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt"
        )
        start = time.perf_counter()
        with torch.inference_mode():
            output = model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False)
        seconds = time.perf_counter() - start
        new_tokens = output[0][inputs["input_ids"].shape[1] :]
        text = processor.decode(new_tokens, skip_special_tokens=True)
        page = {
            "id": path.stem,
            "seconds": seconds,
            "width": image.width,
            "height": image.height,
            "boxes": None,
            "text": text,
            "tokens_out": int(new_tokens.shape[0]),
            "tokens_in": int(inputs["input_ids"].shape[1]),
        }
        done.write_text(json.dumps(page, ensure_ascii=False))
        print(
            f"{path.stem}: {seconds:.1f}s, {page['tokens_in']} in / {page['tokens_out']} out tokens",
            flush=True,
        )

    all_pages = sorted((args.bench / "pages").glob("*.png"))
    if all((partial / f"{p.stem}.json").exists() for p in all_pages):
        result = {
            "engine": "GLM-OCR 0.9B",
            "version": f"{MODEL}@{REVISION[:7]}, transformers {version('transformers')}, "
            f"torch {version('torch')}",
            "threads": torch.get_num_threads(),
            "notes": f"CPU fp32, greedy, prompt {PROMPT!r}, max_new_tokens {MAX_NEW_TOKENS}, offline",
            "pages": [json.loads((partial / f"{p.stem}.json").read_text()) for p in all_pages],
        }
        (args.bench / "engines" / "glm.json").write_text(json.dumps(result, ensure_ascii=False))
        print("all pages done -> glm.json")


if __name__ == "__main__":
    main()
