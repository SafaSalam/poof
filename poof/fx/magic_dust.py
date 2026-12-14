"""EFFECT 3 — Magic Dust.

Out (~2.6 s):
  0.00–0.25  golden motes emerge along the silhouette and start drifting outward
  0.15–0.80  the person gradually crumbles into twinkling dust (noise dissolve with a gold front)
  0.80–1.00  the last particles float up and fade away
In: dust swirls in from all around, converges on the silhouette and the person condenses from it.
"""
from __future__ import annotations

import cv2
import numpy as np

from .base import Effect, FrameContext, FxLayers
from .noise import sstep
from .particles import ParticleSystem

GOLD = np.array((0.25, 0.78, 1.0), np.float32)  # BGR
AMBER = np.array((0.10, 0.55, 1.0), np.float32)
PALE = np.array((0.75, 0.95, 1.0), np.float32)


class MagicDust(Effect):
    id = "magic_dust"
    name = "MAGIC DUST"
    tagline = "Crumble into golden sparkles"
    natural_duration = 2.6
    accent = (255, 196, 61)

    def on_start(self, ctx: FrameContext) -> None:
        self.ps = ParticleSystem(7000)
        self.ps.fade_in, self.ps.fade_out = 0.15, 0.55
        self.ref = ctx.scale_ref
        self.cx, self.cy = ctx.centroid
        noise = self.dissolve_noise(ctx, cells=14)
        # mostly fine-grained noise with a slight bias so edges crumble before the core
        core = cv2.GaussianBlur(ctx.mask_quarter, (0, 0), 6)
        self.field = 0.8 * noise + 0.2 * np.clip(core * 1.4, 0, 1)
        if self.direction == "in":
            self._converge(ctx, self.n(900))

    def _th(self) -> float:
        if self.direction == "out":
            return -0.1 + 1.25 * sstep(0.15, 0.8, self.p)
        return 1.15 - 1.25 * sstep(0.3, 0.85, self.p)

    def alpha(self, ctx: FrameContext):
        return self.dissolve(self.field, self._th(), 0.06)

    def _palette(self, k: int) -> np.ndarray:
        r = self.rng.random(k)
        return np.where(r[:, None] < 0.55, GOLD, np.where(r[:, None] < 0.85, AMBER, PALE)).astype(np.float32)

    def _converge(self, ctx: FrameContext, k: int) -> None:
        """Particles that fly in from a ring and land on the silhouette around p≈0.3–0.8."""
        tx, ty = ctx.sample(self.rng, k, ctx.mask_small + ctx.edge_small)
        ang = self.rng.uniform(0, 2 * np.pi, k)
        dist = self.rng.uniform(0.35, 0.8, k) * self.ref
        sx, sy = tx + np.cos(ang) * dist, ty + np.sin(ang) * dist
        arrive = self.rng.uniform(0.35, 0.8, k) * self.duration
        life = arrive + self.rng.uniform(0.1, 0.3, k)
        life = np.minimum(life, self.duration)
        self.ps.emit(sx, sy, (tx - sx) / arrive, (ty - sy) / arrive, life=life, size=self.rng.uniform(1.6, 4.5, k),
                     color=self._palette(k), intensity=self.rng.uniform(1.0, 2.0, k), twinkle=0.8,
                     wobble=0.04 * self.ref, wfreq=self.rng.uniform(3, 6, k))

    def on_update(self, dt: float, ctx: FrameContext) -> None:
        p = self.p
        ref = self.ref
        out = self.direction == "out"
        # ambient motes around the silhouette edge
        emerge = sstep(0.0, 0.2, p) * (1 - sstep(0.7, 0.9, p)) if out else sstep(0.2, 0.5, p) * (1 - sstep(0.85, 1.0, p))
        k = self.rate_count(500 * emerge, dt)
        if k:
            x, y = ctx.sample(self.rng, k, ctx.edge_small)
            dx, dy = x - self.cx, y - self.cy
            d = np.sqrt(dx * dx + dy * dy) + 1e-3
            sp = self.rng.uniform(0.05, 0.25, k) * ref
            self.ps.emit(x, y, dx / d * sp, dy / d * sp - 0.1 * ref, life=self.life(0.8, 1.6, k),
                         size=self.rng.uniform(1.5, 4.0, k), color=self._palette(k), intensity=self.rng.uniform(0.8, 1.6, k),
                         drag=0.8, ay=-0.05 * ref, twinkle=0.9, wobble=0.06 * ref, wfreq=self.rng.uniform(2, 5, k))
        # the dissolve front turns the body into dust
        th = self._th()
        if -0.1 < th < 1.05:
            a_q = self.dissolve(self.field, th, 0.06)
            band = 4 * a_q * (1 - a_q) * ctx.mask_quarter
            wsmall = cv2.resize(band, (ctx.mask_small.shape[1], ctx.mask_small.shape[0]), interpolation=cv2.INTER_AREA)
            k = self.rate_count(3000, dt) if wsmall.sum() > 0.5 else 0
            if k:
                x, y = ctx.sample(self.rng, k, wsmall)
                col = 0.45 * ctx.colors_at(x, y) + 0.55 * self._palette(k)
                if out:
                    vx = self.rng.normal(0.08, 0.12, k) * ref
                    vy = self.rng.uniform(-0.35, -0.05, k) * ref
                else:
                    vx = self.rng.normal(0, 0.03, k) * ref
                    vy = self.rng.normal(0, 0.03, k) * ref
                self.ps.emit(x, y, vx, vy, life=self.life(0.6, 1.4, k), size=self.rng.uniform(1.5, 4.0, k), color=col,
                             intensity=self.rng.uniform(1.0, 2.0, k), drag=0.5, ay=-0.08 * ref, twinkle=0.7,
                             wobble=0.05 * ref, wfreq=self.rng.uniform(2, 6, k))
        self.ps.update(dt)

    def draw(self, ctx: FrameContext, fx: FxLayers) -> None:
        p = self.p
        a_q = self.dissolve(self.field, self._th(), 0.06)
        warm = sstep(0.0, 0.25, p) * (1 - sstep(0.75, 1.0, p))
        fx.add_light(self.outer_glow(ctx, 10, a_q), GOLD, 0.7 * warm)
        fx.add_light(self.band(a_q, ctx.mask_quarter, fx.light.shape[:2]), AMBER, 0.45)
        fx.dim = max(fx.dim, 0.12 * warm)
        fx.glow(self.ps)
