"""Effect engine primitives: the per-frame context, render layers and the Effect base class.

An effect is an independent module with:
  * initialisation (``on_start``) that may inspect the person's silhouette,
  * a duration and an animation progress ``p`` in [0, 1],
  * its own particle state,
  * rendering logic (``person_alpha`` + ``render``),
  * a completion flag (``done``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from typing import ClassVar, Union

import cv2
import numpy as np

from .imgops import fast_blur
from .noise import fbm
from .particles import ParticleSystem, render_glow, render_smoke

Alpha = Union[float, np.ndarray]


class FrameContext:
    """Everything an effect may read about the current frame. Derived maps are lazy/cached."""

    LIGHT_SCALE = 0.5  # additive light buffer resolution
    SMOKE_SCALE = 0.25  # smoke buffer resolution
    SAMPLE_SCALE = 0.125  # silhouette sampling resolution

    def __init__(self, frame: np.ndarray, mask: np.ndarray | None, time: float) -> None:
        self.frame = frame
        self.h, self.w = frame.shape[:2]
        self.mask = mask if mask is not None else np.zeros((self.h, self.w), np.float32)
        self.time = time

    def _scaled(self, s: float) -> np.ndarray:
        return cv2.resize(self.mask, (max(1, int(self.w * s)), max(1, int(self.h * s))), interpolation=cv2.INTER_AREA)

    @cached_property
    def mask_half(self) -> np.ndarray:
        return self._scaled(self.LIGHT_SCALE)

    @cached_property
    def mask_quarter(self) -> np.ndarray:
        return self._scaled(self.SMOKE_SCALE)

    @cached_property
    def mask_small(self) -> np.ndarray:
        m = self._scaled(self.SAMPLE_SCALE)
        if float(m.mean()) < 0.01:  # nobody detected: fall back to a centred ghost silhouette
            m = np.zeros_like(m)
            h, w = m.shape
            cv2.ellipse(m, (w // 2, int(h * 0.62)), (int(w * 0.17), int(h * 0.45)), 0, 0, 360, 1.0, -1)
            cv2.circle(m, (w // 2, int(h * 0.3)), int(h * 0.13), 1.0, -1)
            m = cv2.GaussianBlur(m, (0, 0), 1.0)
        return m

    @cached_property
    def present(self) -> bool:
        return float(self.mask.mean()) > 0.01

    @cached_property
    def edge_small(self) -> np.ndarray:
        m = self.mask_small
        k = np.ones((3, 3), np.uint8)
        return np.clip(cv2.dilate(m, k) - cv2.erode(m, k), 0, 1)

    @cached_property
    def bbox(self) -> tuple[float, float, float, float]:
        """(x0, y0, x1, y1) of the silhouette in full-resolution pixels."""
        m = self.mask_small
        ys, xs = np.nonzero(m > 0.5)
        s = 1.0 / self.SAMPLE_SCALE
        if len(xs) == 0:
            return (self.w * 0.3, self.h * 0.2, self.w * 0.7, self.h * 1.0)
        return (float(xs.min() * s), float(ys.min() * s), float((xs.max() + 1) * s), float((ys.max() + 1) * s))

    @cached_property
    def centroid(self) -> tuple[float, float]:
        m = self.mask_small
        tot = float(m.sum())
        if tot < 1e-3:
            return (self.w / 2, self.h * 0.6)
        ys, xs = np.indices(m.shape)
        s = 1.0 / self.SAMPLE_SCALE
        return (float((xs * m).sum() / tot + 0.5) * s, float((ys * m).sum() / tot + 0.5) * s)

    @property
    def scale_ref(self) -> float:
        """Characteristic person size in pixels, used to scale velocities and sprite sizes."""
        x0, y0, x1, y1 = self.bbox
        return max(y1 - y0, x1 - x0, self.h * 0.35)

    def sample(self, rng: np.random.Generator, n: int, weights: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        """Sample ``n`` full-res points distributed according to a small-res weight map."""
        wmap = self.mask_small if weights is None else weights
        flat = np.clip(wmap, 0, None).ravel().astype(np.float64)
        tot = flat.sum()
        if n <= 0:
            return np.zeros(0, np.float32), np.zeros(0, np.float32)
        if tot <= 1e-9:
            flat = self.mask_small.ravel().astype(np.float64)
            tot = flat.sum()
        idx = rng.choice(flat.size, size=n, p=flat / tot)
        sh, sw = wmap.shape
        ys, xs = np.divmod(idx, sw)
        s = 1.0 / self.SAMPLE_SCALE
        x = (xs + rng.random(n)) * s
        y = (ys + rng.random(n)) * s
        return x.astype(np.float32), y.astype(np.float32)

    def colors_at(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        xi = np.clip(x.astype(np.int32), 0, self.w - 1)
        yi = np.clip(y.astype(np.int32), 0, self.h - 1)
        return self.frame[yi, xi].astype(np.float32) / 255.0


@dataclass
class FxLayers:
    """Render targets shared by all effects for one output frame."""

    light: np.ndarray  # (h/2, w/2, 3) float32 additive light, BGR, 1.0 == +255
    smoke_density: np.ndarray  # (h/4, w/4) float32
    smoke_color: np.ndarray  # (h/4, w/4, 3) float32 premultiplied by density
    dim: float = 0.0  # 0..1 darkening of the whole scene (cinematic lighting)
    shake: tuple[float, float] = (0.0, 0.0)
    smoke_detail: float = 0.0  # how strongly the compositor breaks smoke up with noise
    extra: dict = field(default_factory=dict)

    @classmethod
    def for_frame(cls, h: int, w: int) -> "FxLayers":
        lh, lw = max(1, int(h * FrameContext.LIGHT_SCALE)), max(1, int(w * FrameContext.LIGHT_SCALE))
        sh, sw = max(1, int(h * FrameContext.SMOKE_SCALE)), max(1, int(w * FrameContext.SMOKE_SCALE))
        return cls(np.zeros((lh, lw, 3), np.float32), np.zeros((sh, sw), np.float32), np.zeros((sh, sw, 3), np.float32))

    @property
    def empty(self) -> bool:
        return not (self.light.any() or self.smoke_density.any() or self.dim > 0 or self.shake != (0.0, 0.0))

    # convenience draw helpers -------------------------------------------------
    def glow(self, ps: ParticleSystem) -> None:
        render_glow(ps, self.light, FrameContext.LIGHT_SCALE)

    def smoke(self, ps: ParticleSystem) -> None:
        render_smoke(ps, self.smoke_density, self.smoke_color, FrameContext.SMOKE_SCALE)

    def add_light(self, field_half: np.ndarray, color, strength: float) -> None:
        if strength <= 0:
            return
        self.light += field_half[..., None] * (np.asarray(color, np.float32) * strength)

    def flash(self, color, strength: float) -> None:
        if strength > 0:
            self.light += np.asarray(color, np.float32) * strength


class Effect:
    """Base class for every visual effect.

    ``direction`` is ``"out"`` (disappear) or ``"in"`` (appear). Subclasses implement
    ``on_start``, ``on_update``, ``alpha`` (person visibility) and ``draw``.
    """

    id: ClassVar[str] = "base"
    name: ClassVar[str] = "Base"
    tagline: ClassVar[str] = ""
    natural_duration: ClassVar[float] = 2.0
    directions: ClassVar[tuple[str, ...]] = ("in", "out")
    accent: ClassVar[tuple[int, int, int]] = (255, 255, 255)  # RGB, used by the UI cards

    def __init__(self, direction: str = "out", duration_scale: float = 1.0, density: float = 1.0,
                 seed: int | None = None, shake: bool = True) -> None:
        if direction not in ("in", "out"):
            raise ValueError(direction)
        self.direction = direction
        self.duration = self.natural_duration * float(duration_scale)
        self.density = float(density)
        self.allow_shake = shake
        self.rng = np.random.default_rng(seed)
        self.t = 0.0
        self.started = False
        self.done = False
        self._dissolve_noise: np.ndarray | None = None

    # ---------------------------------------------------------------- lifecycle
    @property
    def p(self) -> float:
        return min(1.0, self.t / self.duration) if self.duration > 0 else 1.0

    @property
    def remaining(self) -> float:
        return max(0.0, self.duration - self.t)

    def update(self, dt: float, ctx: FrameContext) -> None:
        if self.done:
            return
        if not self.started:
            self.started = True
            self.on_start(ctx)
        self.t += dt
        self.on_update(dt, ctx)
        if self.t >= self.duration:
            self.done = True

    def person_alpha(self, ctx: FrameContext) -> Alpha:
        """Visibility multiplier for the person: a scalar or a full-res float map."""
        if not self.started:
            return 1.0 if self.direction == "out" else 0.0
        if self.done:
            return 0.0 if self.direction == "out" else 1.0
        a = self.alpha(ctx)
        if isinstance(a, np.ndarray):
            a = a.astype(np.float32, copy=False)
            if a.shape != (ctx.h, ctx.w):
                a = cv2.resize(a, (ctx.w, ctx.h), interpolation=cv2.INTER_LINEAR)
            return a
        return float(a)

    def render(self, ctx: FrameContext, fx: FxLayers) -> None:
        if self.started:
            self.draw(ctx, fx)

    # ------------------------------------------------------------ subclass API
    def on_start(self, ctx: FrameContext) -> None: ...

    def on_update(self, dt: float, ctx: FrameContext) -> None: ...

    def alpha(self, ctx: FrameContext) -> Alpha:
        return 1.0 - self.p if self.direction == "out" else self.p

    def draw(self, ctx: FrameContext, fx: FxLayers) -> None: ...

    # ---------------------------------------------------------------- utilities
    def n(self, base: float) -> int:
        """Particle count scaled by the user's density setting."""
        return max(0, int(round(base * self.density)))

    def rate_count(self, rate_per_s: float, dt: float) -> int:
        """Stochastic rounding so emission rates are frame-rate independent."""
        x = rate_per_s * self.density * dt
        return int(x) + int(self.rng.random() < (x - int(x)))

    def life(self, lo: float, hi: float, k: int) -> np.ndarray:
        """Random lifetimes, clamped so every particle has faded by the end of the effect."""
        return np.minimum(self.rng.uniform(lo, hi, k), max(self.remaining, 0.05)).astype(np.float32)

    def dissolve_noise(self, ctx: FrameContext, cells: int = 6) -> np.ndarray:
        """Quarter-res fBm noise in [0, 1], fixed for the lifetime of the effect."""
        mq = ctx.mask_quarter
        if self._dissolve_noise is None or self._dissolve_noise.shape != mq.shape:
            self._dissolve_noise = fbm(mq.shape[0], mq.shape[1], self.rng, octaves=4, base_cells=cells)
        return self._dissolve_noise

    @staticmethod
    def dissolve(field_: np.ndarray, threshold: float, width: float = 0.12) -> np.ndarray:
        """Visibility for a dissolve: 1 where field > threshold + width, 0 where below."""
        return np.clip((field_ - threshold) / width, 0.0, 1.0)

    @staticmethod
    def band(alpha_q: np.ndarray, mask_q: np.ndarray, out_shape: tuple[int, int]) -> np.ndarray:
        """Bright band along a dissolve front, resized to ``out_shape`` (h, w)."""
        b = 4.0 * alpha_q * (1.0 - alpha_q) * mask_q
        return cv2.resize(b, (out_shape[1], out_shape[0]), interpolation=cv2.INTER_LINEAR)

    def shake(self, fx: FxLayers, amplitude: float) -> None:
        if self.allow_shake and amplitude > 0.05:
            fx.shake = (fx.shake[0] + float(self.rng.normal(0, amplitude)), fx.shake[1] + float(self.rng.normal(0, amplitude)))

    @staticmethod
    def outer_glow(ctx: FrameContext, sigma: float = 6.0, visible_q: np.ndarray | None = None) -> np.ndarray:
        """Half-res halo just outside the (visible part of the) silhouette — rim lighting.

        ``visible_q`` is an optional quarter-res visibility map (e.g. a dissolve alpha) so the
        rim follows the body as it disappears instead of outlining an empty hole.
        """
        lh, lw = ctx.mask_half.shape
        if visible_q is None:
            key = ("outer_glow", sigma)
            cache = ctx.__dict__.setdefault("_cache", {})
            if key not in cache:
                m = ctx.mask_half
                g = fast_blur(m, sigma)
                cache[key] = np.clip(g * (1.0 - m) * 2.2, 0, 1)
            return cache[key]
        vq = ctx.mask_quarter * visible_q
        g = fast_blur(vq, sigma / 2)
        glow = np.clip(g * (1.0 - vq) * 2.2, 0, 1).astype(np.float32)
        return cv2.resize(glow, (lw, lh), interpolation=cv2.INTER_LINEAR)
