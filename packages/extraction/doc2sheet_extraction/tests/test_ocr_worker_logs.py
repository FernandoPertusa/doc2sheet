"""The OCR worker client must not let the worker's stderr or error text reach the service logs."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from doc2sheet_extraction.ocr import OcrError, PaddleWorker

CANARY = "CANARY-87654321X"

FAKE_WORKER = f"""
import json, sys
sys.stderr.write("recognised: {CANARY}\\n"); sys.stderr.flush()
print(json.dumps({{"ready": True}}), flush=True)
for line in sys.stdin:
    sys.stderr.write("page text: {CANARY}\\n"); sys.stderr.flush()
    print(json.dumps({{"error": "ValueError: {CANARY}"}}), flush=True)
"""


def test_worker_stderr_and_error_text_are_dropped(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    worker = PaddleWorker([sys.executable, "-c", FAKE_WORKER], tmp_path)
    try:
        with pytest.raises(OcrError) as caught:
            worker(tmp_path / "page.png")
    finally:
        worker.close()
    assert CANARY not in str(caught.value) and "ValueError" in str(caught.value)
    out, err = capfd.readouterr()
    assert CANARY not in out + err
