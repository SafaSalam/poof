"""Background layers.

``CleanPlate`` learns what the room looks like *behind* the person, so that when they vanish
the original background shows through instead of a hole. It continuously absorbs pixels the
segmenter is confident are background, fills never-seen regions by inpainting, and can be
captured explicitly ("step out of frame for 3 seconds").
"""
from __future__ import annotations

import time

import cv2
import numpy as np

from ..fx.imgops import push_pull_fill
from ..fx.noise import fbm
from .camera import cover_resize

GREEN = (64, 177, 0)  # BGR broadcast green (#00B140)


class CleanPlate:
    def __init__(self, learn_rate: float = 0.12, fill_interval: float = 0.5) -> None:
        self.learn_rate = learn_rate
        self.fill_interval = fill_interval
        self._acc: np.ndarray | None = None  # float32 running average
        self._seen: np.ndarray | None = None  # uint8 0/255
        self._filled: np.ndarray | None = None  # uint8 plate with holes inpainted
        self._fill_time = 0.0
        self._dirty = True
        self._capture_until = 0.0

    @property
    def ready(self) -> bool:
        return self._acc is not None

    @property
    def coverage(self) -> float:
        return 0.0 if self._seen is None else float(np.count_nonzero(self._seen)) / self._seen.size

    def reset(self) -> None:
        self._acc = self._seen = self._filled = None

    def start_capture(self, seconds: float = 2.0) -> None:
        """Re-learn the plate quickly (call while the user steps out of frame)."""
        self.reset()
        self._capture_until = time.perf_counter() + seconds

    @property
    def capturing(self) -> bool:
        return time.perf_counter() < self._capture_until

    def update(self, frame: np.ndarray, mask: np.ndarray) -> None:
        h, w = frame.shape[:2]
        if self._acc is None or self._acc.shape[:2] != (h, w):
            self._acc = frame.astype(np.float32)
            self._seen = np.zeros((h, w), np.uint8)
            self._dirty = True
        # only absorb pixels that are confidently background, with a safety margin
        bg = (cv2.dilate(mask, np.ones((15, 15), np.uint8)) < 0.08).astype(np.uint8) * 255
        unseen = cv2.bitwise_and(bg, cv2.bitwise_not(self._seen))
        if unseen.any():  # first sighting of a pixel: take it as-is
            cv2.copyTo(frame.astype(np.float32), unseen, self._acc)
            self._dirty = True
        rate = 0.5 if self.capturing else self.learn_rate
        cv2.accumulateWeighted(frame, self._acc, rate, mask=bg)
        before = self._seen
        self._seen = cv2.bitwise_or(self._seen, bg)
        if not self._dirty and np.count_nonzero(self._seen) != np.count_nonzero(before):
            self._dirty = True

    def plate(self) -> np.ndarray | None:
        if self._acc is None:
            return None
        plate = cv2.convertScaleAbs(self._acc)
        holes = cv2.bitwise_not(self._seen)
        if not holes.any():
            return plate
        now = time.perf_counter()
        if self._filled is None or (self._dirty and now - self._fill_time > self.fill_interval):
            self._filled = self._inpaint(plate, holes)
            self._fill_time, self._dirty = now, False
        out = plate.copy()
        cv2.copyTo(self._filled, holes, out)
        return out

    @staticmethod
    def _inpaint(plate: np.ndarray, holes: np.ndarray) -> np.ndarray:
        h, w = plate.shape[:2]
        sw, sh = max(8, w // 4), max(8, h // 4)
        small = cv2.resize(plate, (sw, sh), interpolation=cv2.INTER_AREA)
        valid = 1.0 - cv2.resize(holes, (sw, sh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        valid = np.where(valid > 0.99, 1.0, 0.0).astype(np.float32)
        filled = np.clip(push_pull_fill(small, valid), 0, 255).astype(np.uint8)
        return cv2.resize(filled, (w, h), interpolation=cv2.INTER_LINEAR)


class CinematicBackground:
    """Animated deep-purple nebula with drifting stars — rendered at low res and upscaled."""

    def __init__(self, seed: int = 7) -> None:
        self._rng = np.random.default_rng(seed)
        self._size: tuple[int, int] | None = None

    def _build(self, w: int, h: int) -> None:
        self._size = (w, h)
        sw, sh = 320, max(2, int(320 * h / w))
        self._sw, self._sh = sw, sh
        self._n1 = fbm(sh, sw * 2, self._rng, octaves=5, base_cells=5, tileable=True)
        self._n2 = fbm(sh, sw * 2, self._rng, octaves=4, base_cells=3, tileable=True)
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        r = np.sqrt(((xx - sw / 2) / sw) ** 2 + ((yy - sh * 0.45) / sh) ** 2)
        self._vignette = np.clip(1.25 - r * 1.6, 0.15, 1.0)[..., None]
        k = 140
        self._stars = np.stack([self._rng.random(k) * w, self._rng.random(k) * h, self._rng.random(k)], 1)

    def render(self, w: int, h: int, t: float) -> np.ndarray:
        if self._size != (w, h):
            self._build(w, h)
        sw = self._sw
        o1, o2 = int(t * 6) % (sw * 2), int(t * 11) % (sw * 2)
        a = np.roll(self._n1, -o1, axis=1)[:, :sw]
        b = np.roll(self._n2, o2, axis=1)[:, :sw]
        deep = np.array((0.10, 0.02, 0.05), np.float32)  # BGR near-black purple
        violet = np.array((0.55, 0.12, 0.35), np.float32)
        magenta = np.array((0.45, 0.10, 0.65), np.float32)
        cyan = np.array((0.55, 0.35, 0.05), np.float32)
        img = deep + violet * (a[..., None] ** 2.2) + magenta * (b[..., None] ** 3.0) * 0.8 + cyan * ((a * b)[..., None] ** 4) * 0.6
        img = np.clip(img * self._vignette, 0, 1)
        out = cv2.resize((img * 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)
        for x, y, ph in self._stars:
            tw = 0.5 + 0.5 * np.sin(t * (1.5 + ph * 3) + ph * 40)
            c = int(120 + 135 * tw * ph)
            cv2.circle(out, (int(x), int((y + t * 4 * ph) % h)), 1 if ph < 0.8 else 2, (c, c, c), -1, cv2.LINE_AA)
        return out


class BackgroundProvider:
    """Produces the background layer for the active background mode."""

    def __init__(self) -> None:
        self.plate = CleanPlate()
        self.cinematic = CinematicBackground()
        self._image_path = ""
        self._image: np.ndarray | None = None
        self._image_sized: np.ndarray | None = None

    def set_image(self, path: str) -> bool:
        if path == self._image_path and self._image is not None:
            return True
        img = cv2.imread(path) if path else None
        self._image_path, self._image, self._image_sized = path, img, None
        return img is not None

    def layer(self, mode: str, frame: np.ndarray, mask: np.ndarray, t: float) -> np.ndarray:
        """Return the full-res uint8 BGR background (without the person)."""
        h, w = frame.shape[:2]
        if mode == "green":
            return np.full((h, w, 3), GREEN, np.uint8)
        if mode == "cinematic":
            return self.cinematic.render(w, h, t)
        if mode == "image" and self._image is not None:
            if self._image_sized is None or self._image_sized.shape[:2] != (h, w):
                self._image_sized = cover_resize(self._image, w, h)
            return self._image_sized
        plate = self.plate.plate()
        if plate is None or plate.shape[:2] != (h, w):
            plate = frame
        if mode == "blur":
            small = cv2.resize(plate, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
            return cv2.resize(cv2.GaussianBlur(small, (0, 0), 6), (w, h), interpolation=cv2.INTER_LINEAR)
        # "original": live camera wherever the person isn't, clean plate where they are
        small = cv2.resize(mask, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(cv2.dilate(small, np.ones((7, 7), np.uint8)), (0, 0), 1.5)
        cover = np.clip(cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR) * 1.5, 0, 1)
        return cv2.blendLinear(plate, frame, cover, 1.0 - cover)
