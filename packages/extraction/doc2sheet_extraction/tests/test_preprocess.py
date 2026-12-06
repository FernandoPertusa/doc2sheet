from __future__ import annotations

import pypdfium2 as pdfium
import pytest
from doc2sheet_extraction.preprocess import deskew, estimate_skew
from generate_payslips.__main__ import main as generate
from PIL import Image


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> Image.Image:
    out = tmp_path_factory.mktemp("deskew")
    assert generate(["--out", str(out), "--count", "1", "--seed", "3"]) == 0
    pdf = pdfium.PdfDocument(str(next((out / "native").glob("*.pdf"))))
    try:
        image: Image.Image = pdf[0].render(scale=150 / 72, grayscale=True).to_pil()
        return image
    finally:
        pdf.close()


@pytest.mark.parametrize("applied", [-1.9, -0.8, 0.35, 1.25, 2.0])
def test_estimate_recovers_known_rotation(page: Image.Image, applied: float) -> None:
    rotated = page.rotate(applied, resample=Image.Resampling.BICUBIC, fillcolor=255)
    assert estimate_skew(rotated) == pytest.approx(-applied, abs=0.1)


def test_straight_page_is_left_alone(page: Image.Image) -> None:
    image, angle = deskew(page)
    assert angle == 0.0 and image is page
