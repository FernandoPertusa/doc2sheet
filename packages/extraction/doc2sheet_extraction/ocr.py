"""Client for the PP-OCRv6 medium worker (tools/ocr_engines/paddle/worker.py), which runs in its own uv
environment: paddleocr 3.8 needs numpy < 2.4, the root project does not (see DECISIONS.md).

One long-lived subprocess, model loaded once, JSON lines over stdin/stdout. Calls are serialised
with a lock; a dead worker is restarted on the next call.

The worker's stderr is discarded and its error replies are reduced to an exception type: Paddle can
print recognised text, and nothing read from a document may reach a log.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

from doc2sheet_extraction.extract import Box

REPO = Path(__file__).resolve().parents[3]
DEFAULT_ENGINE_DIR = REPO / "tools" / "ocr_engines" / "paddle"


class OcrError(RuntimeError):
    pass


class PaddleWorker:
    def __init__(self, command: list[str], cwd: Path) -> None:
        self._command = command
        self._cwd = cwd
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self.engine = "PaddleOCR (OCR only)"
        self.version = "unknown"

    @classmethod
    def default(cls) -> PaddleWorker:
        engine_dir = Path(os.environ.get("DOC2SHEET_PADDLE_DIR", DEFAULT_ENGINE_DIR))
        return cls(["uv", "run", "--frozen", "python", "worker.py"], engine_dir)

    def start(self) -> None:
        with self._lock:
            self._ensure_started()

    def __call__(self, image: Path) -> list[Box]:
        with self._lock:
            proc = self._ensure_started()
            assert proc.stdin is not None and proc.stdout is not None
            try:
                proc.stdin.write(json.dumps({"image": str(image)}) + "\n")
                proc.stdin.flush()
                line = proc.stdout.readline()
            except (BrokenPipeError, OSError) as exc:
                raise OcrError(f"OCR worker died: {exc}") from exc
            if not line:
                raise OcrError(f"OCR worker exited (code {proc.poll()})")
            reply = json.loads(line)
        if "error" in reply:
            raise OcrError(f"OCR failed on this page ({str(reply['error']).split(':', 1)[0]})")
        return [
            Box(b["text"], b["x0"], b["y0"], b["x1"], b["y1"], float(b.get("score", 1.0)))
            for b in reply["boxes"]
        ]

    def close(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
            self._proc = None

    def _ensure_started(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        proc = subprocess.Popen(  # noqa: S603 (fixed command, no user input)
            self._command,
            cwd=self._cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )
        assert proc.stdout is not None
        line = proc.stdout.readline()
        ready = json.loads(line) if line else {}
        if not ready.get("ready"):
            proc.kill()
            raise OcrError(f"OCR worker failed to start (code {proc.poll()})")
        self.engine = str(ready.get("engine", self.engine))
        self.version = str(ready.get("version", self.version))
        self._proc = proc
        return proc


class LazyOcr:
    """Starts the OCR worker only if a scan shows up; native-only batches never load the model."""

    def __init__(self, factory: Callable[[], PaddleWorker]) -> None:
        self._factory = factory
        self.worker: PaddleWorker | None = None

    def __call__(self, image: Path) -> list[Box]:
        if self.worker is None:
            self.worker = self._factory()
        return self.worker(image)

    def close(self) -> None:
        if self.worker is not None:
            self.worker.close()
