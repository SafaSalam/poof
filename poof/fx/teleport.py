"""EFFECT 2 — Teleportation.

Out (~2.4 s):
  0.00–0.35  blue energy particles orbit in, a cyan glow builds around the body, scene dims
  0.30–0.78  the person dissolves top-to-bottom into upward-streaking particles
  0.78–0.86  final energy burst: flash, beam column, radial shockwave of sparks, shake
  0.86–1.00  particles fade, lighting returns to normal
In: a beam column charges, particles rain down, the body materialises, then the burst.
"""
from __future__ import annotations

import cv2
import numpy as np

from .base import Effect, FrameContext, FxLayers
from .noise import pulse, sstep
from .particles import ParticleSystem

CYAN = np.array((1.0, 0.85, 0.25), np.float32)  # BGR
BLUE = np.array((1.0, 0.45, 0.10), np.float32)
WHITE_CYAN = np.array((1.0, 0.97, 0.80), np.float32)


class Teleport(Effect):
    id = "teleport"
    name = "TELEPORT"
    tagline = "Beam out in a burst of energy"
    natural_duration = 2.4
    accent = (61, 231, 255)

    def on_start(self, ctx: FrameContext) -> None:
        self.ps = ParticleSystem(5000)
        self.ps.fade_in, self.ps.fade_out = 0.1, 0.5
        self.ref = ctx.scale_ref
        self.cx, self.cy = ctx.centroid
        self.x0, self.y0, self.x1, self.y1 = ctx.bbox
        self.burst_done = False
        mq = ctx.mask_quarter
        qh, qw = mq.shape
        s = ctx.SMOKE_SCALE
        ys = (np.arange(qh, dtype=np.float32) / s - self.y0) / max(self.y1 - self.y0, 1)
        ynorm = np.clip(ys, 0, 1)[:, None].repeat(qw, 1)
        # top of the body has the lowest values: it vanishes first ("out") and, because the
        # threshold sweeps downwards for "in", the body materialises from the feet up.
        self.field = 0.62 * ynorm + 0.38 * self.dissolve_noise(ctx, cells=10)

    # timeline helpers
    def _dissolve_th(self) -> float:
        p = self.p
        if self.direction == "out":
            return -0.15 + 1.35 * sstep(0.30, 0.78, p)
        return 1.2 - 1.35 * sstep(0.25, 0.72, p)

    @property
    def _burst_at(self) -> float:
        return 0.78 if self.direction == "out" else 0.72

    def alpha(self, ctx: FrameContext):
        th = self._dissolve_th()
        return self.dissolve(self.field, th, 0.08)

    def on_update(self, dt: float, ctx: FrameContext) -> None:
        p = self.p
        ref = self.ref
        charge_end = 0.35 if self.direction == "out" else 0.25
        # 1. charging: particles spiral towards the silhouette
        if p < charge_end + 0.1:
            k = self.rate_count(700 * sstep(0.0, charge_end, p) + 120, dt)
            if k:
                ang = self.rng.uniform(0, 2 * np.pi, k)
                rx = (self.x1 - self.x0) * 0.75 + 0.1 * ref
                ry = (self.y1 - self.y0) * 0.6 + 0.1 * ref
                x = self.cx + np.cos(ang) * rx * self.rng.uniform(0.8, 1.3, k)
                y = self.cy + np.sin(ang) * ry * self.rng.uniform(0.8, 1.3, k)
                if self.direction == "in":  # rain down from above
                    y = self.y0 - self.rng.uniform(0.05, 0.6, k) * ref
                    x = self.rng.uniform(self.x0, self.x1, k)
                    vx, vy = self.rng.normal(0, 0.05, k) * ref, self.rng.uniform(1.0, 2.2, k) * ref
                else:
                    tx, ty = self.cx - x, self.cy - y
                    vx = tx * 1.2 - ty * 0.9
                    vy = ty * 1.2 + tx * 0.9
                col = np.where(self.rng.random((k, 1)) < 0.6, CYAN, BLUE)
                self.ps.emit(x, y, vx, vy, life=self.life(0.35, 0.8, k), size=self.rng.uniform(1.0, 3.0, k), color=col,
                             intensity=self.rng.uniform(0.5, 1.1, k), drag=1.5, streak=0.04)

        # 2. dissolve front sheds particles
        th = self._dissolve_th()
        if -0.1 < th < 1.05:
            a_q = self.dissolve(self.field, th, 0.08)
            band = 4 * a_q * (1 - a_q) * ctx.mask_quarter
            wsmall = cv2.resize(band, (ctx.mask_small.shape[1], ctx.mask_small.shape[0]), interpolation=cv2.INTER_AREA)
            k = self.rate_count(2600, dt) if wsmall.sum() > 0.5 else 0
            if k:
                x, y = ctx.sample(self.rng, k, wsmall)
                col = 0.55 * ctx.colors_at(x, y) + 0.45 * WHITE_CYAN
                up = -1 if self.direction == "out" else 1
                self.ps.emit(x, y, self.rng.normal(0, 0.06, k) * ref, up * self.rng.uniform(0.6, 1.6, k) * ref,
                             life=self.life(0.3, 0.75, k), size=self.rng.uniform(1.5, 4.5, k), color=col,
                             intensity=self.rng.uniform(1.0, 2.0, k), drag=0.6, streak=0.06)

        # 3. final burst
        if not self.burst_done and p >= self._burst_at:
            self.burst_done = True
            k = self.n(260)
            ang = self.rng.uniform(0, 2 * np.pi, k)
            sp = self.rng.uniform(1.0, 2.6, k) * ref
            col = np.where(self.rng.random((k, 1)) < 0.5, WHITE_CYAN, CYAN)
            self.ps.emit(np.full(k, self.cx), np.full(k, self.cy - 0.1 * ref), np.cos(ang) * sp, np.sin(ang) * sp * 0.7,
                         life=self.life(0.3, 0.7, k), size=self.rng.uniform(1.2, 4.0, k), color=col,
                         intensity=self.rng.uniform(0.8, 1.6, k), drag=3.0, streak=0.04)
        self.ps.update(dt)

    def draw(self, ctx: FrameContext, fx: FxLayers) -> None:
        p = self.p
        out = self.direction == "out"
        charge = sstep(0.0, 0.33, p) if out else sstep(0.1, 0.6, p)
        fade = 1.0 - sstep(self._burst_at, 1.0, p)
        glow = charge * fade
        fx.dim = max(fx.dim, 0.35 * glow)
        # rim light + body tint while charged
        th = self._dissolve_th()
        a_q = self.dissolve(self.field, th, 0.08)
        fx.add_light(self.outer_glow(ctx, 8, a_q), CYAN, 1.3 * glow)
        tint = cv2.resize(ctx.mask_quarter * a_q, (fx.light.shape[1], fx.light.shape[0]), interpolation=cv2.INTER_LINEAR)
        fx.add_light(tint, BLUE, 0.16 * glow)
        fx.add_light(self.band(a_q, ctx.mask_quarter, fx.light.shape[:2]), WHITE_CYAN, 1.2)
        fx.glow(self.ps)
        # vertical beam column around the burst
        b = pulse(p, self._burst_at, 0.10) + (0.0 if out else 0.3 * sstep(0.0, 0.2, p) * (1 - sstep(0.45, 0.65, p)))
        if b > 0.01:
            lh, lw = fx.light.shape[:2]
            xs = np.arange(lw, dtype=np.float32)
            sigma = 0.04 * ref_half(self, ctx)
            col = np.exp(-0.5 * ((xs - self.cx * ctx.LIGHT_SCALE) / max(sigma, 1)) ** 2)
            fx.light += (col[None, :, None] * WHITE_CYAN) * (0.9 * b)
        fx.flash(WHITE_CYAN, 0.35 * pulse(p, self._burst_at + 0.01, 0.05))
        if abs(p - self._burst_at) < 0.06:
            self.shake(fx, 5.0)


def ref_half(effect: Teleport, ctx: FrameContext) -> float:
    return effect.ref * ctx.LIGHT_SCALE
