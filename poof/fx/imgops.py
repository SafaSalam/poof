"""Small, fast image helpers shared by the effects and the compositor."""
from __future__ import annotations

import cv2
import numpy as np


def fast_blur(img: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian blur whose cost doesn't explode with sigma.

    Large kernels are applied on a downscaled copy and upsampled back; for soft glows and
    smoke the result is visually indistinguishable from a full-resolution blur.
    """
    if sigma <= 0:
        return img
    if sigma < 3.0:
        return cv2.GaussianBlur(img, (0, 0), sigma)
    h, w = img.shape[:2]
    f = min(int(sigma / 1.5), 8, max(1, min(h, w) // 8))
    if f <= 1:
        return cv2.GaussianBlur(img, (0, 0), sigma)
    small = cv2.resize(img, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), sigma / f)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def push_pull_fill(img: np.ndarray, valid: np.ndarray, levels: int = 7) -> np.ndarray:
    """Fill invalid pixels with a smooth membrane interpolated from valid ones.

    ``valid`` is float32 0..1. Unlike Telea inpainting it gives soft, streak-free fills,
    which is what we want for regions of the room that were never seen behind the person.
    """
    img = img.astype(np.float32)
    w = valid.astype(np.float32)[..., None]
    pyr = [(img * w, w)]
    for _ in range(levels):
        c, ww = pyr[-1]
        if min(c.shape[:2]) < 4:
            break
        c2 = cv2.pyrDown(c)
        w2 = cv2.pyrDown(ww[..., 0] if ww.ndim == 3 else ww)
        pyr.append((c2 if c2.ndim == 3 else c2[..., None], w2[..., None] if w2.ndim == 2 else w2))
    c, ww = pyr[-1]
    est = c / np.maximum(ww, 1e-6)
    for c, ww in reversed(pyr[:-1]):
        up = cv2.resize(est, (c.shape[1], c.shape[0]), interpolation=cv2.INTER_LINEAR)
        if up.ndim == 2:
            up = up[..., None]
        k = np.clip(ww * 4.0, 0, 1)  # trust measured data where there is enough of it
        est = (c / np.maximum(ww, 1e-6)) * k + up * (1 - k)
    return est
