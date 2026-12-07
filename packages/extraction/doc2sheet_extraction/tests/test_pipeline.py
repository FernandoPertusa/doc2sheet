from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from doc2sheet_extraction.extract import Box
from doc2sheet_extraction.native import read_native
from doc2sheet_extraction.ocr import OcrError, PaddleWorker
from doc2sheet_extraction.pipeline import OcrUnavailable, extract_pdf
from generate_payslips.__main__ import main as generate


@pytest.fixture(scope="module")
def batch(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("pipeline")
    assert generate(["--out", str(out), "--count", "4", "--seed", "7"]) == 0
    return out


def _truth(batch: Path, pid: str) -> dict[str, object]:
    truth: dict[str, object] = json.loads((batch / "truth" / f"{pid}.json").read_text())["payslip"]
    return truth


def test_native_pdf_stays_on_layer_1(batch: Path) -> None:
    pdf = sorted((batch / "native").glob("*.pdf"))[0]
    result = extract_pdf(pdf, ocr=None)
    header = _truth(batch, pdf.stem)["header"]
    assert result.route == "native" and result.deskew_degrees == 0.0
    assert isinstance(header, dict)
    assert result.fields["nif"] == header["nif"]
    assert result.image.width > 1000


def test_scan_without_ocr_is_refused(batch: Path) -> None:
    with pytest.raises(OcrUnavailable):
        extract_pdf(sorted((batch / "scan").glob("*.pdf"))[0], ocr=None)


def test_scan_goes_through_deskew_and_ocr(batch: Path) -> None:
    """A fake OCR that returns the native words scaled to the image: same fields as the native path."""
    native_pdf = sorted((batch / "native").glob("*.pdf"))[0]
    native = read_native(native_pdf)
    seen: list[Path] = []

    def fake_ocr(image: Path) -> list[Box]:
        seen.append(image)
        from PIL import Image

        width, height = Image.open(image).size
        sx, sy = width / native.width, height / native.height
        return [Box(b.text, b.x0 * sx, b.y0 * sy, b.x1 * sx, b.y1 * sy) for b in native.boxes]

    result = extract_pdf(batch / "scan" / native_pdf.name, ocr=fake_ocr)
    assert result.route == "ocr" and len(seen) == 1
    assert not seen[0].exists()  # temporary page image is cleaned up
    assert result.fields == extract_pdf(native_pdf, ocr=None).fields


FAKE_WORKER = """
import json, sys
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    image = json.loads(line)["image"]
    if image == "crash":
        sys.exit(3)
    if image == "bad":
        print(json.dumps({"error": "ValueError: bad page"}), flush=True)
        continue
    box = {"text": image, "x0": 1, "y0": 2, "x1": 3, "y1": 4}
    print(json.dumps({"boxes": [box], "seconds": 0.1}), flush=True)
"""


def test_worker_client_round_trip_errors_and_restart(tmp_path: Path) -> None:
    script = tmp_path / "worker.py"
    script.write_text(FAKE_WORKER)
    worker = PaddleWorker([sys.executable, str(script)], tmp_path)
    try:
        assert worker(Path("a.png")) == [Box("a.png", 1, 2, 3, 4)]
        with pytest.raises(OcrError, match="OCR failed on this page") as caught:
            worker(Path("bad"))
        assert "bad page" not in str(caught.value)  # error text may quote content: type only
        assert worker(Path("b.png"))[0].text == "b.png"  # still serving after an error reply
        with pytest.raises(OcrError, match="exited"):
            worker(Path("crash"))
        assert worker(Path("c.png"))[0].text == "c.png"  # restarted after a crash
    finally:
        worker.close()
