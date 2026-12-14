"""Procedural noise used for dissolve patterns, smoke detail and the cinematic background."""
from __future__ import annotations

import cv2
import numpy as np


def fbm(h: int, w: int, rng: np.random.Generator, octaves: int = 4, base_cells: int = 4, tileable: bool = False) -> np.ndarray:
    """Fractal value noise in [0, 1], shape (h, w), float32."""
    acc = np.zeros((h, w), np.float32)
    amp, total = 1.0, 0.0
    cells = base_cells
    for _ in range(octaves):
        gh = max(2, int(round(cells * h / max(h, w))))
        gw = max(2, int(round(cells * w / max(h, w))))
        grid = rng.random((gh, gw), dtype=np.float32)
        if tileable:
            pad = 2
            padded = np.pad(grid, pad, mode="wrap")
            cw, ch = w / gw, h / gh
            big = cv2.resize(padded, (int(round((gw + 2 * pad) * cw)), int(round((gh + 2 * pad) * ch))), interpolation=cv2.INTER_CUBIC)
            y0, x0 = int(round(pad * ch)), int(round(pad * cw))
            layer = big[y0 : y0 + h, x0 : x0 + w]
            if layer.shape != (h, w):
                layer = cv2.resize(layer, (w, h))
        else:
            layer = cv2.resize(grid, (w, h), interpolation=cv2.INTER_CUBIC)
        acc += amp * layer
        total += amp
        amp *= 0.5
        cells *= 2
    acc /= total
    lo, hi = np.percentile(acc, (1, 99))
    return np.clip((acc - lo) / max(hi - lo, 1e-6), 0, 1).astype(np.float32)


def smoothstep(e0: float, e1: float, x):
    t = np.clip((np.asarray(x, dtype=np.float32) - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def sstep(e0: float, e1: float, x: float) -> float:
    """Scalar smoothstep."""
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def ease_out_back(x: float, s: float = 1.6) -> float:
    x = min(1.0, max(0.0, x)) - 1.0
    return 1.0 + x * x * ((s + 1.0) * x + s)


def pulse(x: float, center: float, width: float) -> float:
    """Smooth bump: 1 at ``center``, 0 beyond +/- ``width``."""
    d = abs(x - center) / width
    return 0.0 if d >= 1 else float((1 - d * d) ** 2)
