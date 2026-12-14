"""EFFECT 4 — Portal Entry (Dramatic Entrance).

In (~2.8 s):
  0.00–0.25  an energy ring tears open around where the person stands, the room darkens
  0.20–0.70  the person is revealed outward from the portal's core, wrapped in magenta glow
  0.70–0.86  the ring collapses inward, particles swirl around the body
  0.86–1.00  flourish: soft flash, a ring of sparkles, a tiny camera bump — fully visible
Out: the portal opens, the person is pulled into its centre, and it snaps shut with a flash.
"""
from __future__ import annotations

import cv2
import numpy as np

from .base import Effect, FrameContext, FxLayers
from .noise import ease_out_back, pulse, sstep
from .particles import ParticleSystem

MAGENTA = np.array((1.0, 0.25, 0.95), np.float32)  # BGR
VIOLET = np.array((1.0, 0.35, 0.55), np.float32)
CYAN = np.array((1.0, 0.9, 0.35), np.float32)
WHITE = np.array((1.0, 0.95, 1.0), np.float32)


class PortalEntry(Effect):
    id = "portal"
    name = "PORTAL ENTRY"
    tagline = "Arrive through an energy portal"
    natural_duration = 2.8
    accent = (168, 85, 247)

    def on_start(self, ctx: FrameContext) -> None:
        self.ps = ParticleSystem(5000)
        self.ps.fade_in, self.ps.fade_out = 0.1, 0.5
        self.ref = ctx.scale_ref
        x0, y0, x1, y1 = ctx.bbox
        self.cx, self.cy = (x0 + x1) / 2, (y0 + y1) / 2
        # keep the portal inside the frame even when the person fills it (typical webcam framing)
        self.rx = min(max((x1 - x0) * 0.62, 0.18 * self.ref), ctx.w * 0.42)
        self.ry = min(max((y1 - y0) * 0.58, 0.25 * self.ref), ctx.h * 0.44)
        self.cx = min(max(self.cx, self.rx * 0.9), ctx.w - self.rx * 0.9)
        self.cy = min(max(self.cy, self.ry * 0.95), ctx.h - self.ry * 0.75)
        self.spin = 0.0
        self.flourished = False
        qh, qw = ctx.mask_quarter.shape
        s = ctx.SMOKE_SCALE
        yy, xx = np.mgrid[0:qh, 0:qw].astype(np.float32)
        r = np.sqrt(((xx / s - self.cx) / self.rx) ** 2 + ((yy / s - self.cy) / self.ry) ** 2)
        self.field = (0.78 * np.clip(r / 1.1, 0, 1) + 0.22 * self.dissolve_noise(ctx, cells=8)).astype(np.float32)

    # ring opening scale over time
    def _ring(self) -> float:
        p = self.p
        if self.direction == "in":
            return ease_out_back(sstep(0.0, 0.25, p)) * (1 - sstep(0.7, 0.86, p))
        return ease_out_back(sstep(0.0, 0.2, p)) * (1 - sstep(0.72, 0.84, p))

    def _th(self) -> float:
        p = self.p
        if self.direction == "in":  # revealed from the portal's core outwards
            return -0.15 + 1.25 * sstep(0.2, 0.7, p)
        return 1.1 - 1.25 * sstep(0.2, 0.72, p)  # swallowed from the outside in

    def _visible_q(self) -> np.ndarray:
        """Quarter-res visibility: 1 where ``field`` (distance from the core) is below the threshold."""
        return 1.0 - self.dissolve(self.field, self._th(), 0.12)

    def alpha(self, ctx: FrameContext):
        return self._visible_q()

    def on_update(self, dt: float, ctx: FrameContext) -> None:
        p = self.p
        ring = self._ring()
        self.spin += dt * (2.2 + 4 * ring)
        # sparks riding the ring
        k = self.rate_count(900 * ring, dt)
        if k:
            ang = self.rng.uniform(0, 2 * np.pi, k)
            rr = ring * self.rng.normal(1.0, 0.04, k)
            x = self.cx + np.cos(ang) * self.rx * rr
            y = self.cy + np.sin(ang) * self.ry * rr
            tang = 0.9 * self.ref * (1 if self.direction == "in" else -1)
            vx = -np.sin(ang) * tang * self.rx / self.ref
            vy = np.cos(ang) * tang * self.ry / self.ref
            col = np.where(self.rng.random((k, 1)) < 0.5, MAGENTA, np.where(self.rng.random((k, 1)) < 0.5, CYAN, VIOLET))
            self.ps.emit(x, y, vx, vy, life=self.life(0.25, 0.6, k), size=self.rng.uniform(1.0, 3.2, k), color=col,
                         intensity=self.rng.uniform(0.7, 1.5, k), drag=1.2, streak=0.035)
        # particles at the reveal front
        th = self._th()
        if -0.1 < th < 1.05:
            a_q = self._visible_q()
            band = 4 * a_q * (1 - a_q) * ctx.mask_quarter
            wsmall = cv2.resize(band, (ctx.mask_small.shape[1], ctx.mask_small.shape[0]), interpolation=cv2.INTER_AREA)
            k = self.rate_count(1100, dt) if wsmall.sum() > 0.5 else 0
            if k:
                x, y = ctx.sample(self.rng, k, wsmall)
                dx, dy = x - self.cx, y - self.cy
                sgn = 1 if self.direction == "in" else -1.6
                self.ps.emit(x, y, dx * 0.6 * sgn - dy * 0.8, dy * 0.6 * sgn + dx * 0.8, life=self.life(0.3, 0.7, k),
                             size=self.rng.uniform(1.0, 2.5, k), color=np.where(self.rng.random((k, 1)) < 0.5, MAGENTA, WHITE),
                             intensity=self.rng.uniform(0.6, 1.2, k), drag=2.0, streak=0.03)
        # flourish
        at = 0.86 if self.direction == "in" else 0.82
        if not self.flourished and p >= at:
            self.flourished = True
            k = self.n(220)
            if self.direction == "in":
                x, y = ctx.sample(self.rng, k, ctx.edge_small)
                dx, dy = x - self.cx, y - self.cy
                d = np.sqrt(dx * dx + dy * dy) + 1e-3
                sp = self.rng.uniform(0.2, 0.6, k) * self.ref
                vx, vy = dx / d * sp, dy / d * sp - 0.15 * self.ref
            else:
                x, y = np.full(k, self.cx), np.full(k, self.cy)
                ang = self.rng.uniform(0, 2 * np.pi, k)
                sp = self.rng.uniform(0.6, 1.8, k) * self.ref
                vx, vy = np.cos(ang) * sp, np.sin(ang) * sp
            self.ps.emit(x, y, vx, vy, life=self.life(0.4, 0.9, k), size=self.rng.uniform(1.0, 3.0, k),
                         color=np.where(self.rng.random((k, 1)) < 0.5, WHITE, MAGENTA), intensity=self.rng.uniform(0.8, 1.5, k),
                         drag=2.5, twinkle=0.6)
        self.ps.update(dt)

    def draw(self, ctx: FrameContext, fx: FxLayers) -> None:
        p = self.p
        ring = self._ring()
        lh, lw = fx.light.shape[:2]
        s = ctx.LIGHT_SCALE
        fx.dim = max(fx.dim, 0.55 * sstep(0.0, 0.2, p) * (1 - sstep(0.75, 0.95, p)))
        if ring > 0.01:
            layer = np.zeros((lh, lw, 3), np.float32)
            c = (int(self.cx * s), int(self.cy * s))
            ax = (max(1, int(self.rx * s * ring)), max(1, int(self.ry * s * ring)))
            inner = np.zeros((lh, lw), np.float32)
            cv2.ellipse(inner, c, ax, 0, 0, 360, 1.0, -1, cv2.LINE_AA)
            inner = cv2.GaussianBlur(inner, (0, 0), 6)
            layer += inner[..., None] * VIOLET * 0.12  # glowing disc behind
            thick = max(2, int(4 * s * self.ref / 300))
            cv2.ellipse(layer, c, ax, 0, 0, 360, tuple(float(v) for v in MAGENTA * 1.4), thick, cv2.LINE_AA)
            cv2.ellipse(layer, c, (max(1, int(ax[0] * 0.92)), max(1, int(ax[1] * 0.92))), 0, 0, 360,
                        tuple(float(v) for v in CYAN * 0.6), max(1, thick // 2), cv2.LINE_AA)
            # rotating energy arcs
            for i in range(3):
                a0 = np.degrees(self.spin) + i * 120
                cv2.ellipse(layer, c, (int(ax[0] * 1.06) + 1, int(ax[1] * 1.06) + 1), 0, a0, a0 + 50,
                            tuple(float(v) for v in WHITE * 1.2), max(1, thick // 2 + 1), cv2.LINE_AA)
            fx.light += layer * min(1.0, ring * 1.2)
        a_q = self._visible_q()
        fx.add_light(self.band(a_q, ctx.mask_quarter, (lh, lw)), MAGENTA, 0.9)
        rim = sstep(0.3, 0.6, p) * (1 - sstep(0.85, 1.0, p)) if self.direction == "in" else sstep(0.0, 0.2, p) * (1 - sstep(0.5, 0.75, p))
        fx.add_light(self.outer_glow(ctx, 9, a_q), MAGENTA, 0.9 * rim)
        fx.glow(self.ps)
        at = 0.86 if self.direction == "in" else 0.82
        fx.flash(WHITE, 0.22 * pulse(p, at + 0.01, 0.05))
        if abs(p - at) < 0.04:
            self.shake(fx, 3.0)
