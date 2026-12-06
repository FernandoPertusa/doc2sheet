"""Layer 2 preprocessing shared by every OCR engine: deskew.

Scans arrive rotated by a degree or two. A small angle is enough to shift the right-hand amounts
of a row by a full line height relative to their labels, so any row-based parser fails. The angle
is estimated with the projection-profile method: rotate a downscaled, binarised copy over a range
of candidate angles and keep the one whose horizontal ink profile is sharpest (text lines line up).
"""

from __future__ import annotations

import numpy as np
from PIL import Image

SEARCH_DEGREES = 4.0
COARSE_STEP = 0.25
FINE_STEP = 0.05
WORK_WIDTH = 900


def _sharpness(ink: Image.Image, angle: float) -> float:
    rotated = np.asarray(ink.rotate(angle, resample=Image.Resampling.NEAREST, fillcolor=0), dtype=np.float32)
    profile = rotated.sum(axis=1)
    return float(np.square(np.diff(profile)).sum())


def estimate_skew(image: Image.Image) -> float:
    """Angle in degrees to pass to Image.rotate to straighten the page."""
    grey = image.convert("L")
    scale = WORK_WIDTH / grey.width
    small = grey.resize((WORK_WIDTH, round(grey.height * scale)), Image.Resampling.BILINEAR)
    ink = small.point(lambda v: 255 if v < 160 else 0)  # text as foreground
    best = max(
        np.arange(-SEARCH_DEGREES, SEARCH_DEGREES + 1e-9, COARSE_STEP), key=lambda a: _sharpness(ink, a)
    )
    fine = np.arange(best - COARSE_STEP, best + COARSE_STEP + 1e-9, FINE_STEP)
    return round(float(max(fine, key=lambda a: _sharpness(ink, a))), 2)


def deskew(image: Image.Image) -> tuple[Image.Image, float]:
    angle = estimate_skew(image)
    if abs(angle) <= FINE_STEP:  # ±0.05° is half a pixel across the page: not worth resampling
        return image, 0.0
    fill = 255 if image.mode == "L" else (255, 255, 255)
    return image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=fill), angle
