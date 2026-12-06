"""Turn a native PDF into a realistic scan: image-only PDF, no text layer.

Pipeline per page: render at `dpi` in greyscale, small random rotation, paper tint, gaussian
sensor noise, slight blur, salt-and-pepper specks, JPEG compression. Parameters are drawn from the
seeded RNG and returned, so the benchmark can relate accuracy to degradation strength.
"""

from __future__ import annotations

import io
import random
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageFilter


@dataclass(frozen=True)
class Degradation:
    dpi: int
    rotation_deg: float
    noise_sigma: float
    blur_radius: float
    speck_fraction: float
    jpeg_quality: int

    def as_dict(self) -> dict[str, float | int]:
        return asdict(self)


def draw(rng: random.Random, dpi: int = 150) -> Degradation:
    return Degradation(
        dpi=dpi,
        rotation_deg=round(rng.uniform(-2.0, 2.0), 2),
        noise_sigma=round(rng.uniform(4, 14), 1),
        blur_radius=round(rng.uniform(0.3, 0.9), 2),
        speck_fraction=round(rng.uniform(0.0005, 0.003), 4),
        jpeg_quality=rng.randint(55, 80),
    )


def degrade_image(image: Image.Image, p: Degradation, rng: random.Random) -> Image.Image:
    img = image.convert("L").rotate(
        p.rotation_deg, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=255
    )
    img = img.filter(ImageFilter.GaussianBlur(p.blur_radius))
    np_rng = np.random.default_rng(rng.getrandbits(32))
    arr = np.asarray(img, dtype=np.float32) * 0.94 + 6  # paper is never pure white
    arr += np_rng.normal(0, p.noise_sigma, arr.shape)
    specks = np_rng.random(arr.shape)
    arr[specks < p.speck_fraction / 2] = 30
    arr[specks > 1 - p.speck_fraction / 2] = 250
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="L")
    buffer = io.BytesIO()
    out.save(buffer, format="JPEG", quality=p.jpeg_quality)
    buffer.seek(0)
    return Image.open(buffer).copy()


def scan_pdf(native: Path, out: Path, p: Degradation, rng: random.Random) -> None:
    pdf = pdfium.PdfDocument(str(native))
    pages = []
    try:
        for page in pdf:
            bitmap = page.render(scale=p.dpi / 72, grayscale=True)
            pages.append(degrade_image(bitmap.to_pil(), p, rng))
    finally:
        pdf.close()
    pages[0].save(out, format="PDF", resolution=p.dpi, save_all=True, append_images=pages[1:])
