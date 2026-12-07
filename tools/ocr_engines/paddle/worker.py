"""Long-lived PP-OCRv6 medium worker for the app: JSON lines on stdin/stdout.

Runs in this folder's environment because paddleocr 3.8 needs numpy < 2.4 and the root project
does not (see DECISIONS.md). The model loads once; each request is one image path.

  request:  {"image": "/abs/path/page.png"}
  response: {"boxes": [{"text", "x0", "y0", "x1", "y1"}], "seconds": float}  |  {"error": "<ExcType>"}

The first line written is {"ready": true, "engine": str, "version": str}. Logs from Paddle go to
stderr, never stdout; the app discards that stderr. Errors carry only the exception type, never its
message (it may quote content).
"""

from __future__ import annotations

import json
import os
import sys
import time
from importlib.metadata import version

from run import OCR_MODELS, OCR_SETTINGS, PaddleOCR, ocr_boxes


def main() -> None:
    # Paddle prints from Python and from C++ (straight to fd 1): keep a private copy of stdout for the
    # protocol and point fd 1 at stderr, so nothing else can interleave with the replies.
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    ocr = PaddleOCR(**OCR_SETTINGS)
    models = ", ".join(str(v) for v in OCR_MODELS.values())
    ready = {
        "ready": True,
        "engine": "PaddleOCR (OCR only)",
        "version": f"paddleocr {version('paddleocr')}; {models}",
    }
    out.write(json.dumps(ready) + "\n")
    out.flush()
    for line in sys.stdin:
        try:
            request = json.loads(line)
            start = time.perf_counter()
            results = list(ocr.predict(request["image"]))
            reply = {"boxes": ocr_boxes(results[0].json["res"]), "seconds": time.perf_counter() - start}
        except Exception as exc:  # report and keep serving: one bad page must not kill the worker
            reply = {"error": type(exc).__name__}
        out.write(json.dumps(reply, ensure_ascii=False) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
