"""Procedurally painted stand-in "presenter" used for the README demo and screenshots.

It is NOT used by the app: POOF! always processes your real webcam with MediaPipe. The
figure exists so the repository can ship a demo recording without a photo of a real person.
A cartoon is not segmented reliably by a model trained on real people, so the demo renderer
uses the figure's exact ground-truth matte instead (and says so on screen). Everything after
segmentation — effects, particles, compositing, clean plate — is the real engine.
"""
from __future__ import annotations

import cv2
import numpy as np


def _room(w: int, h: int, rng: np.random.Generator) -> np.ndarray:
    img = np.zeros((h, w, 3), np.uint8)
    # wall gradient + window + shelf + plant: a plausible home-office backdrop
    yy = np.linspace(0, 1, h)[:, None]
    wall = (np.array((178, 196, 214)) * (1 - 0.25 * yy[..., None])).astype(np.uint8)
    img[:] = wall
    cv2.rectangle(img, (int(w * 0.06), int(h * 0.1)), (int(w * 0.3), int(h * 0.55)), (235, 225, 205), -1)
    cv2.rectangle(img, (int(w * 0.06), int(h * 0.1)), (int(w * 0.3), int(h * 0.55)), (120, 120, 120), 6)
    cv2.line(img, (int(w * 0.18), int(h * 0.1)), (int(w * 0.18), int(h * 0.55)), (120, 120, 120), 4)
    sx0, sx1, sy = int(w * 0.7), int(w * 0.95), int(h * 0.38)
    cv2.rectangle(img, (sx0, sy), (sx1, sy + 14), (60, 90, 130), -1)
    for i in range(9):
        bx = sx0 + 12 + i * int((sx1 - sx0 - 20) / 9)
        bh = int(rng.uniform(0.07, 0.12) * h)
        col = tuple(int(c) for c in rng.integers(40, 200, 3))
        cv2.rectangle(img, (bx, sy - bh), (bx + int((sx1 - sx0) / 11), sy), col, -1)
    cv2.ellipse(img, (int(w * 0.88), int(h * 0.8)), (60, 90), 0, 0, 360, (60, 140, 70), -1)
    cv2.rectangle(img, (int(w * 0.85), int(h * 0.86)), (int(w * 0.91), h), (50, 70, 110), -1)
    return cv2.GaussianBlur(img, (0, 0), 2.2)


def make_subject(w: int = 1280, h: int = 720, seed: int = 4) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (room BGR, presenter BGR, presenter alpha 0..1)."""
    rng = np.random.default_rng(seed)
    img = _room(w, h, rng).astype(np.float32)
    cx = w // 2
    layer = np.zeros((h, w, 3), np.float32)
    alpha = np.zeros((h, w), np.float32)

    def blob(draw, color, a=1.0):
        m = np.zeros((h, w), np.uint8)
        draw(m)
        mf = cv2.GaussianBlur(m.astype(np.float32) / 255, (0, 0), 1.2)
        layer[:] = layer * (1 - mf[..., None] * a) + np.array(color, np.float32) * mf[..., None] * a
        alpha[:] = np.maximum(alpha, mf * a)

    shirt = (150, 70, 40)
    # torso with natural shoulders (trapezoid + rounded deltoids) and arms
    sh_y = int(h * 0.74)
    torso = np.array([(cx - int(w * 0.17), sh_y), (cx + int(w * 0.17), sh_y),
                      (cx + int(w * 0.25), h), (cx - int(w * 0.25), h)], np.int32)
    blob(lambda m: cv2.fillPoly(m, [torso], 255), shirt)
    for sx in (-1, 1):
        blob(lambda m, sx=sx: cv2.ellipse(m, (cx + sx * int(w * 0.17), sh_y + 40), (85, 60), sx * 20, 0, 360, 255, -1), shirt)
        arm = np.array([(cx + sx * int(w * 0.17), sh_y + 10), (cx + sx * int(w * 0.25), sh_y + 30),
                        (cx + sx * int(w * 0.27), h), (cx + sx * int(w * 0.19), h)], np.int32)
        blob(lambda m, arm=arm: cv2.fillPoly(m, [arm], 255), (135, 62, 36))
    blob(lambda m: cv2.ellipse(m, (cx, sh_y + 4), (int(w * 0.11), 30), 0, 180, 360, 255, -1), shirt)
    # neck
    skin = (120, 160, 205)
    blob(lambda m: cv2.rectangle(m, (cx - 42, int(h * 0.5)), (cx + 42, int(h * 0.72)), 255, -1), (105, 140, 185))
    # collar
    blob(lambda m: cv2.fillPoly(m, [np.array([(cx - 70, int(h * 0.67)), (cx, int(h * 0.78)), (cx + 70, int(h * 0.67)),
                                                (cx + 60, int(h * 0.71)), (cx, int(h * 0.82)), (cx - 60, int(h * 0.71))])], 255), (235, 235, 240))
    # head
    hx, hy = cx, int(h * 0.38)
    blob(lambda m: cv2.ellipse(m, (hx, hy), (92, 118), 0, 0, 360, 255, -1), skin)
    # ears
    for sx in (-1, 1):
        blob(lambda m, sx=sx: cv2.ellipse(m, (hx + sx * 90, hy + 8), (16, 26), 0, 0, 360, 255, -1), (110, 148, 195))
    # hair
    hair = (35, 45, 60)
    blob(lambda m: cv2.ellipse(m, (hx, hy - 40), (102, 92), 0, 180, 360, 255, -1), hair)
    blob(lambda m: cv2.ellipse(m, (hx - 70, hy - 20), (34, 60), 15, 0, 360, 255, -1), hair)
    blob(lambda m: cv2.ellipse(m, (hx + 72, hy - 22), (30, 56), -15, 0, 360, 255, -1), hair)
    # face features
    for sx in (-1, 1):
        blob(lambda m, sx=sx: cv2.ellipse(m, (hx + sx * 34, hy - 5), (15, 9), 0, 0, 360, 255, -1), (245, 245, 245))
        blob(lambda m, sx=sx: cv2.circle(m, (hx + sx * 34, hy - 5), 7, 255, -1), (60, 50, 40))
        blob(lambda m, sx=sx: cv2.ellipse(m, (hx + sx * 34, hy - 28), (22, 5), 0, 0, 360, 255, -1), hair)
    blob(lambda m: cv2.ellipse(m, (hx, hy + 22), (10, 18), 0, 0, 360, 255, -1), (100, 135, 180), 0.6)
    blob(lambda m: cv2.ellipse(m, (hx, hy + 55), (30, 12), 0, 0, 180, 255, -1), (90, 90, 170))

    # soft shading for depth
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    shade = 1.0 - 0.25 * np.clip(np.abs(xx - cx) / (w * 0.3), 0, 1) ** 2
    layer *= shade[..., None]
    # fabric folds / texture so the body reads as cloth rather than a flat shape
    folds = cv2.GaussianBlur(rng.normal(0, 1, (h // 8, w // 8)).astype(np.float32), (0, 0), 1.5)
    folds = cv2.resize(folds, (w, h), interpolation=cv2.INTER_CUBIC)
    body = (yy > h * 0.7).astype(np.float32)
    layer *= (1 + 0.18 * folds * body)[..., None]
    return img.astype(np.uint8), np.clip(layer, 0, 255).astype(np.uint8), alpha


class DemoSubject:
    """Animated frames (gentle sway, breathing) + matching ground-truth masks."""

    def __init__(self, w: int = 1280, h: int = 720) -> None:
        self.w, self.h = w, h
        self.room, self.person, self.alpha = make_subject(w, h)
        self.rng = np.random.default_rng(1)

    def frame(self, t: float) -> tuple[np.ndarray, np.ndarray]:
        dx = 14 * np.sin(t * 0.9) + 4 * np.sin(t * 2.3)
        dy = 3 * np.sin(t * 1.7)
        sc = 1.0 + 0.006 * np.sin(t * 1.4)
        m = cv2.getRotationMatrix2D((self.w / 2, self.h), 1.2 * np.sin(t * 0.7), sc)
        m[:, 2] += (dx, dy)
        person = cv2.warpAffine(self.person, m, (self.w, self.h), flags=cv2.INTER_LINEAR)
        alpha = cv2.warpAffine(self.alpha, m, (self.w, self.h), flags=cv2.INTER_LINEAR)
        a = alpha[..., None]
        noise = self.rng.normal(0, 2.5, (self.h, self.w, 3)).astype(np.float32)  # sensor noise
        img = self.room.astype(np.float32) * (1 - a) + person.astype(np.float32) * a + noise
        return np.clip(img, 0, 255).astype(np.uint8), alpha.astype(np.float32)


if __name__ == "__main__":
    import sys

    img, _ = DemoSubject().frame(0.0)
    cv2.imwrite(sys.argv[1] if len(sys.argv) > 1 else "demo_subject.png", img)
