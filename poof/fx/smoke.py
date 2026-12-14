"""EFFECT 1 — POOF! Smoke disappearance (the signature effect).

Timeline (direction "out", p = progress 0..1, default ~2.2 s):
  0.00–0.10  a dense smoke burst erupts from the silhouette, sparks pop, a short flash + shake
  0.10–0.50  the person dissolves in irregular patches behind the thickening smoke
  0.50–1.00  smoke expands, rises and disperses until only the background remains

Direction "in" plays the same burst and reveals the person while the smoke covers them.
"""
from __future__ import annotations

import numpy as np

from .base import Effect, FrameContext, FxLayers
from .noise import smoothstep, sstep
from .particles import ParticleSystem

SMOKE_TINTS = np.array([
    (0.96, 0.95, 0.97),  # warm white
    (1.00, 0.92, 0.96),  # lavender
    (0.90, 0.88, 0.92),  # cool grey
    (0.98, 0.88, 0.98),  # pink-violet
], np.float32)


class PoofSmoke(Effect):
    id = "poof"
    name = "POOF!"
    tagline = "Vanish in a puff of smoke"
    natural_duration = 2.2
    accent = (255, 61, 154)

    def on_start(self, ctx: FrameContext) -> None:
        self.smoke = ParticleSystem(3000)
        self.smoke.fade_in, self.smoke.fade_out = 0.06, 0.65
        self.sparks = ParticleSystem(1500)
        self.sparks.fade_in, self.sparks.fade_out = 0.0, 0.7
        self.ref = ctx.scale_ref
        self.cx, self.cy = ctx.centroid
        self.burst_total = self.n(240)
        self.burst_emitted = 0
        self._pop(ctx)

    def _pop(self, ctx: FrameContext) -> None:
        k = self.n(120)
        x, y = ctx.sample(self.rng, k, ctx.mask_small * 0.4 + ctx.edge_small)
        ang = self.rng.uniform(0, 2 * np.pi, k)
        sp = self.rng.uniform(0.6, 1.6, k) * self.ref
        cols = np.where(self.rng.random((k, 1)) < 0.5, (1.0, 0.85, 1.0), (1.0, 0.55, 1.0)).astype(np.float32)
        self.sparks.emit(x, y, np.cos(ang) * sp, np.sin(ang) * sp - 0.2 * self.ref, life=self.life(0.25, 0.7, k),
                         size=self.rng.uniform(1.0, 3.5, k), color=cols, intensity=self.rng.uniform(0.6, 1.4, k),
                         drag=3.0, ay=0.4 * self.ref, streak=0.03)

    def _emit_smoke(self, ctx: FrameContext, k: int, speed: float, from_body: float = 1.0) -> None:
        if k <= 0:
            return
        x, y = ctx.sample(self.rng, k, ctx.mask_small * from_body + ctx.edge_small * 0.6)
        dx, dy = x - self.cx, y - self.cy
        d = np.sqrt(dx * dx + dy * dy) + 1e-3
        sp = self.rng.uniform(0.25, 1.0, k) * speed * self.ref
        swirl = self.rng.normal(0, 0.15, k) * self.ref
        vx = dx / d * sp - dy / d * swirl
        vy = dy / d * sp + dx / d * swirl - 0.15 * self.ref
        self.smoke.emit(x, y, vx, vy, life=self.life(1.1, 1.9, k), size=self.rng.uniform(0.035, 0.08, k) * self.ref,
                        grow=self.rng.uniform(1.0, 2.2, k), color=SMOKE_TINTS[self.rng.integers(0, len(SMOKE_TINTS), k)],
                        intensity=self.rng.uniform(0.8, 1.3, k), drag=2.2, ay=-0.12 * self.ref,
                        wobble=0.05 * self.ref, wfreq=self.rng.uniform(1.5, 3.5, k))

    def on_update(self, dt: float, ctx: FrameContext) -> None:
        p = self.p
        # main burst: most smoke in the first ~0.2 s, front-loaded for a punchy "pop"
        target = int(self.burst_total * sstep(0.0, 0.09, p) ** 0.6)
        k = target - self.burst_emitted
        if k > 0:
            self._emit_smoke(ctx, k, speed=1.3)
            self.burst_emitted += k
        # lingering wisps rising from where the person still is
        if 0.08 < p < 0.6:
            self._emit_smoke(ctx, self.rate_count(110, dt), speed=0.35, from_body=1.5)
        self.smoke.update(dt)
        self.sparks.update(dt)

    def alpha(self, ctx: FrameContext):
        noise = self.dissolve_noise(ctx, cells=5)
        if self.direction == "out":
            q = float(smoothstep(0.08, 0.5, self.p))
            th = -0.2 + q * 1.4
        else:
            q = float(smoothstep(0.12, 0.55, self.p))
            th = 1.2 - q * 1.4
        return self.dissolve(noise, th, 0.2)

    def draw(self, ctx: FrameContext, fx: FxLayers) -> None:
        p = self.p
        fx.smoke(self.smoke)
        fx.smoke_detail = max(fx.smoke_detail, 0.8)
        fx.glow(self.sparks)
        # pop flash + warm rim light while the smoke is densest
        flash = (1.0 - sstep(0.0, 0.07, p)) * 0.35 if p < 0.07 else 0.0
        fx.flash((1.0, 0.85, 1.0), flash * 0.5)
        fx.add_light(self.outer_glow(ctx, 10), (1.0, 0.45, 0.95), 0.35 * (1 - sstep(0.0, 0.3, p)))
        self.shake(fx, 7.0 * (1.0 - sstep(0.0, 0.12, p)))
