"""Faceless webcam subject for the marketing Reel: chin-down framing, hoodie, coffee mug.

Painted procedurally (no photo of a real person) and given a "laptop webcam" look: shallow
depth of field, window key light, sensor noise and JPEG compression. Returns ground-truth
mattes so the real POOF! effect engine can run on it.
"""
from __future__ import annotations

import cv2
import numpy as np


def _soft(mask: np.ndarray, sigma: float = 1.2) -> np.ndarray:
    return cv2.GaussianBlur(mask.astype(np.float32), (0, 0), sigma)


def _fill(h, w, draw) -> np.ndarray:
    m = np.zeros((h, w), np.uint8)
    draw(m)
    return m.astype(np.float32) / 255.0


def paint_room(w: int, h: int, rng: np.random.Generator) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # warm greige wall, brighter towards the window on the left
    wall = np.array((168, 182, 196), np.float32)
    light = np.clip(1.25 - xx / w * 0.55 - yy / h * 0.15, 0.6, 1.3)[..., None]
    img = wall * light
    # window (blown-out, like a real webcam facing daylight)
    win = _fill(h, w, lambda m: cv2.rectangle(m, (int(w * 0.02), int(h * 0.05)), (int(w * 0.24), int(h * 0.62)), 255, -1))
    img = img * (1 - win[..., None]) + np.array((250, 248, 245), np.float32) * win[..., None]
    frame = _fill(h, w, lambda m: cv2.rectangle(m, (int(w * 0.02), int(h * 0.05)), (int(w * 0.24), int(h * 0.62)), 255, 10))
    img = img * (1 - frame[..., None] * 0.6) + np.array((200, 205, 210), np.float32) * frame[..., None] * 0.6
    # bookshelf right
    sx0, sx1 = int(w * 0.76), int(w * 0.99)
    for k, sy in enumerate((int(h * 0.22), int(h * 0.45))):
        img[sy:sy + 10, sx0:sx1] = (55, 75, 105)
        x = sx0 + 6
        while x < sx1 - 20:
            bw = int(rng.uniform(12, 26))
            bh = int(rng.uniform(0.09, 0.15) * h)
            col = np.array(rng.choice([(60, 60, 140), (120, 90, 50), (50, 110, 70), (150, 150, 160), (40, 40, 45), (90, 140, 190)]), np.float32)
            img[sy - bh:sy, x:x + bw] = col * rng.uniform(0.8, 1.1)
            x += bw + int(rng.uniform(1, 4))
    # plant + framed print
    leaf = _fill(h, w, lambda m: [cv2.ellipse(m, (int(w * 0.82) + int(30 * np.cos(a)), int(h * 0.68) + int(25 * np.sin(a))),
                                              (38, 16), np.degrees(a), 0, 360, 255, -1) for a in np.linspace(0, 6.28, 9)])
    img = img * (1 - leaf[..., None]) + np.array((55, 120, 70), np.float32) * leaf[..., None]
    pic = _fill(h, w, lambda m: cv2.rectangle(m, (int(w * 0.33), int(h * 0.08)), (int(w * 0.43), int(h * 0.26)), 255, -1))
    img = img * (1 - pic[..., None]) + np.array((95, 130, 160), np.float32) * pic[..., None]
    # lamp glow
    glow = np.exp(-(((xx - w * 0.68) / (w * 0.08)) ** 2 + ((yy - h * 0.12) / (h * 0.12)) ** 2))
    img += glow[..., None] * np.array((60, 120, 160), np.float32)
    img = cv2.GaussianBlur(img, (0, 0), 5.5)  # shallow depth of field
    return np.clip(img, 0, 255)


def paint_person(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx = w * 0.5
    col = np.zeros((h, w, 3), np.float32)
    alpha = np.zeros((h, w), np.float32)

    def layer(mask, color, soft=1.4):
        nonlocal col, alpha
        mask = _soft(mask, soft)
        c = np.asarray(color, np.float32)
        if c.ndim == 1:
            c = c[None, None, :]
        col = col * (1 - mask[..., None]) + c * mask[..., None]
        alpha = np.maximum(alpha, mask)

    skin = np.array((112, 146, 190), np.float32)
    key = np.clip(1.3 - xx / w * 0.6, 0.75, 1.25)  # window key light from the left

    # neck: tapered cylinder running out of the top edge (faceless framing), shadowed under the jaw
    def neck_draw(m):
        pts = np.array([(cx - w * 0.07, 0), (cx + w * 0.07, 0), (cx + w * 0.085, h * 0.34), (cx - w * 0.085, h * 0.34)], np.int32)
        cv2.fillPoly(m, [pts], 255)
    cyl = 1.0 - 0.45 * np.clip(np.abs(xx - cx) / (w * 0.08), 0, 1) ** 2
    jaw = np.clip(0.55 + yy / (h * 0.18), 0.55, 1.0)
    layer(_fill(h, w, neck_draw), skin * (cyl * jaw * key)[..., None])

    # one smooth torso silhouette: neck base → sloping shoulders → upper arms
    ys = np.linspace(h * 0.2, h * 1.02, 80)
    def half_width(y):
        t = np.clip((y - h * 0.2) / (h * 0.3), 0, 1)
        sh = w * 0.09 + (w * 0.31) * (1 - (1 - t) ** 2.4)
        return sh + np.clip((y - h * 0.5) / h, 0, 1) * w * 0.06
    right = [(cx + half_width(y), y) for y in ys]
    left = [(cx - half_width(y), y) for y in ys[::-1]]
    outline = np.array([(cx - w * 0.09, h * 0.2)] + right + left, np.int32)
    torso = _fill(h, w, lambda m: cv2.fillPoly(m, [outline], 255, cv2.LINE_AA))
    hood = np.array((66, 62, 60), np.float32)
    folds = cv2.GaussianBlur(rng.normal(0, 1, (h // 10, w // 40)).astype(np.float32), (0, 0), 1.0)
    folds = cv2.resize(folds, (w, h), interpolation=cv2.INTER_CUBIC)  # vertical drape folds
    grain = cv2.resize(rng.normal(0, 1, (h // 3, w // 3)).astype(np.float32), (w, h))
    body_cyl = 1.0 - 0.38 * np.clip(np.abs(xx - cx) / (w * 0.46), 0, 1) ** 2.2
    shade = key * body_cyl * (1 + 0.1 * folds + 0.03 * grain)
    layer(torso, hood * shade[..., None])
    # hood bunched around the neck (darker inner shadow + lit rim)
    layer(_fill(h, w, lambda m: cv2.ellipse(m, (int(cx), int(h * 0.24)), (int(w * 0.14), int(h * 0.11)), 0, 0, 180, 255, 30)),
          hood * 0.62 * key[..., None], soft=3)
    layer(_fill(h, w, lambda m: cv2.ellipse(m, (int(cx), int(h * 0.24)), (int(w * 0.16), int(h * 0.13)), 0, 10, 170, 255, 6)),
          hood * 1.25 * key[..., None], soft=2.5)
    # drawstrings
    for sx in (-1, 1):
        x0 = cx + sx * w * 0.045
        pts = np.array([(x0 + sx * 3 * np.sin(k / 3), h * 0.34 + k * h * 0.03) for k in range(10)], np.int32)
        layer(_fill(h, w, lambda m, pts=pts: cv2.polylines(m, [pts], False, 255, 6, cv2.LINE_AA)), (200, 200, 204), soft=1)
        layer(_fill(h, w, lambda m, x0=x0: cv2.line(m, (int(x0), int(h * 0.6)), (int(x0), int(h * 0.66)), 255, 8, cv2.LINE_AA)),
              (120, 120, 125), soft=1)
    # forearms (sleeves) coming forward to hold the mug, with ribbed cuffs
    for sx in (-1, 1):
        arm = np.array([(cx + sx * w * 0.35, h * 0.6), (cx + sx * w * 0.4, h * 0.84), (cx + sx * w * 0.15, h * 1.04),
                        (cx + sx * w * 0.12, h * 0.86)], np.int32)
        sleeve_shade = key * (1 - 0.25 * np.clip((yy - h * 0.7) / (h * 0.35), 0, 1))
        layer(_fill(h, w, lambda m, arm=arm: cv2.fillPoly(m, [arm], 255, cv2.LINE_AA)), hood * 0.95 * sleeve_shade[..., None], soft=2)
        cuff = np.array([(cx + sx * w * 0.15, h * 0.84), (cx + sx * w * 0.2, h * 0.82), (cx + sx * w * 0.21, h * 0.97),
                         (cx + sx * w * 0.155, h * 1.0)], np.int32)
        layer(_fill(h, w, lambda m, c=cuff: cv2.fillPoly(m, [c], 255, cv2.LINE_AA)), hood * 0.75 * key[..., None], soft=2)
    # mug (cylindrical shading, rim, handle)
    mx0, mx1, my0, my1 = int(cx - w * 0.072), int(cx + w * 0.072), int(h * 0.68), int(h * 1.03)
    mug_shade = np.clip(1.12 - ((xx - (cx - w * 0.02)) / (w * 0.072)) ** 2 * 0.3, 0.62, 1.12)
    layer(_fill(h, w, lambda m: cv2.rectangle(m, (mx0, my0), (mx1, my1), 255, -1)),
          np.array((228, 230, 234), np.float32) * mug_shade[..., None], soft=1.2)
    layer(_fill(h, w, lambda m: cv2.ellipse(m, (int(cx), my0), (int(w * 0.072), 13), 0, 0, 360, 255, -1)), (40, 55, 75), soft=1)
    layer(_fill(h, w, lambda m: cv2.ellipse(m, (int(cx), my0), (int(w * 0.072), 13), 0, 0, 360, 255, 4)), (235, 236, 240), soft=1)
    # hands wrapping the mug: palm on the side + four stacked fingers across the front
    for sx in (-1, 1):
        palm = _fill(h, w, lambda m, sx=sx: cv2.ellipse(m, (int(cx + sx * w * 0.085), int(h * 0.86)),
                                                       (int(w * 0.035), int(h * 0.09)), 0, 0, 360, 255, -1))
        layer(palm, skin * 0.82 * key[..., None])
        for k in range(4):
            fy = int(h * (0.79 + k * 0.045))
            fx0, fx1 = int(cx + sx * w * 0.09), int(cx + sx * w * (0.028 + 0.004 * k))
            finger = _fill(h, w, lambda m, a=fx0, b=fx1, y=fy: cv2.line(m, (a, y), (b, y), 255, int(h * 0.04), cv2.LINE_AA))
            fshade = skin * (0.95 - 0.06 * k)
            layer(finger, fshade * key[..., None], soft=1.2)
            crease = _fill(h, w, lambda m, a=fx0, b=fx1, y=fy: cv2.line(m, (a, y + int(h * 0.02)), (b, y + int(h * 0.02)), 255, 2, cv2.LINE_AA))
            layer(crease * 0.5, skin * 0.6, soft=1)
    layer(_fill(h, w, lambda m: cv2.ellipse(m, (mx1 + 4, int(h * 0.8)), (22, 32), 0, -80, 80, 255, 11)), (214, 216, 220), soft=1)
    col = cv2.GaussianBlur(col, (0, 0), 0.9)  # lens softness on the subject too
    return col, alpha


class ReelSubject:
    """Animated faceless webcam feed (breathing, small sway) with ground-truth matte."""

    def __init__(self, w: int, h: int, seed: int = 11) -> None:
        self.w, self.h = w, h
        rng = np.random.default_rng(seed)
        self.room = paint_room(w, h, rng)
        self.person, self.alpha = paint_person(w, h, rng)
        self.rng = np.random.default_rng(seed + 1)

    @property
    def room_u8(self) -> np.ndarray:
        return self.webcam_look(self.room, 0)

    def webcam_look(self, img: np.ndarray, i: int) -> np.ndarray:
        img = cv2.GaussianBlur(img, (0, 0), 0.7)
        img = img + self.rng.normal(0, 3.2, img.shape).astype(np.float32)
        img = np.clip(img * (1 + 0.006 * np.sin(i * 0.31)), 0, 255).astype(np.uint8)  # auto-exposure hunt
        ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 62])
        return cv2.imdecode(enc, cv2.IMREAD_COLOR)

    def frame(self, t: float, i: int) -> tuple[np.ndarray, np.ndarray]:
        sc = 1.0 + 0.007 * np.sin(t * 1.6)
        m = cv2.getRotationMatrix2D((self.w / 2, self.h), 0.6 * np.sin(t * 0.8), sc)
        m[:, 2] += (5 * np.sin(t * 0.9), 2 * np.sin(t * 1.6))
        person = cv2.warpAffine(self.person, m, (self.w, self.h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        alpha = cv2.warpAffine(self.alpha, m, (self.w, self.h), flags=cv2.INTER_LINEAR)
        a = alpha[..., None]
        img = self.room * (1 - a) + person * a
        return self.webcam_look(img, i), np.clip(alpha, 0, 1).astype(np.float32)
