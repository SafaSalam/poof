"""Vectorised particle system (structure-of-arrays) and its two renderers.

* ``render_glow`` splats particles additively (bilinear, sub-pixel accurate) into a light
  buffer. Particles are binned by size and each bin is blurred once, so thousands of soft
  sprites cost a handful of image operations instead of thousands of draw calls.
* ``render_smoke`` accumulates density + colour into a low-resolution buffer for
  volumetric-looking smoke that the compositor alpha-blends over the scene.

All simulation is delta-time based so motion is identical at 15, 24 or 30 FPS.
"""
from __future__ import annotations

import numpy as np

from .imgops import fast_blur

_FIELDS_F = ("x", "y", "vx", "vy", "age", "life", "size", "grow", "intensity", "drag", "ax", "ay",
             "wobble", "wfreq", "phase", "twinkle", "streak")


class ParticleSystem:
    def __init__(self, capacity: int = 6000) -> None:
        self.capacity = capacity
        self.n = 0
        for f in _FIELDS_F:
            setattr(self, f, np.zeros(capacity, np.float32))
        self.color = np.zeros((capacity, 3), np.float32)
        self.fade_in = 0.08  # fraction of life
        self.fade_out = 0.45  # fraction of life spent fading out

    def __len__(self) -> int:
        return self.n

    def clear(self) -> None:
        self.n = 0

    def emit(self, x, y, vx=0.0, vy=0.0, life=1.0, size=2.0, color=(1, 1, 1), intensity=1.0,
             grow=0.0, drag=0.0, ax=0.0, ay=0.0, wobble=0.0, wfreq=0.0, phase=None,
             twinkle=0.0, streak=0.0) -> int:
        x = np.atleast_1d(np.asarray(x, np.float32))
        k = min(len(x), self.capacity - self.n)
        if k <= 0:
            return 0
        s = slice(self.n, self.n + k)

        def put(name, v):
            arr = getattr(self, name)
            v = np.asarray(v, np.float32)
            arr[s] = v[:k] if v.ndim else v

        put("x", x)
        put("y", y)
        put("vx", vx)
        put("vy", vy)
        put("life", np.maximum(np.asarray(life, np.float32), 1e-3))
        put("size", size)
        put("grow", grow)
        put("intensity", intensity)
        put("drag", drag)
        put("ax", ax)
        put("ay", ay)
        put("wobble", wobble)
        put("wfreq", wfreq)
        put("twinkle", twinkle)
        put("streak", streak)
        self.age[s] = 0.0
        self.phase[s] = np.random.random(k) * 6.283 if phase is None else np.asarray(phase, np.float32)[:k] if np.ndim(phase) else phase
        c = np.asarray(color, np.float32)
        self.color[s] = c[:k] if c.ndim == 2 else c
        self.n += k
        return k

    def update(self, dt: float) -> None:
        n = self.n
        if n == 0:
            return
        age = self.age[:n]
        age += dt
        alive = age < self.life[:n]
        if not alive.all():
            idx = np.flatnonzero(alive)
            m = len(idx)
            for f in _FIELDS_F:
                arr = getattr(self, f)
                arr[:m] = arr[idx]
            self.color[:m] = self.color[idx]
            self.n = n = m
            if n == 0:
                return
        vx, vy = self.vx[:n], self.vy[:n]
        vx += self.ax[:n] * dt
        vy += self.ay[:n] * dt
        damp = np.exp(-self.drag[:n] * dt)
        vx *= damp
        vy *= damp
        wob = self.wobble[:n] * np.sin(self.phase[:n] + self.age[:n] * self.wfreq[:n])
        self.x[:n] += (vx + wob) * dt
        self.y[:n] += vy * dt

    # ------------------------------------------------------------------ helpers
    def life_frac(self) -> np.ndarray:
        n = self.n
        return np.clip(self.age[:n] / self.life[:n], 0, 1)

    def envelope(self) -> np.ndarray:
        f = self.life_frac()
        fi = np.clip(f / max(self.fade_in, 1e-3), 0, 1)
        fo = np.clip((1 - f) / max(self.fade_out, 1e-3), 0, 1)
        env = fi * fo * fo * (3 - 2 * fo)
        tw = self.twinkle[: self.n]
        if tw.any():
            env = env * (1 - tw * 0.5 * (1 + np.sin(self.phase[: self.n] * 3 + self.age[: self.n] * 17)))
        return env

    def current_size(self) -> np.ndarray:
        return self.size[: self.n] * (1 + self.grow[: self.n] * self.life_frac())


def _bilinear_splat(buf_flat: np.ndarray, h: int, w: int, px: np.ndarray, py: np.ndarray, vals: np.ndarray) -> None:
    """Accumulate (N,C) ``vals`` at float positions into ``buf_flat`` (h*w, C) bilinearly."""
    x0 = np.floor(px)
    y0 = np.floor(py)
    fx, fy = px - x0, py - y0
    x0 = x0.astype(np.int64)
    y0 = y0.astype(np.int64)
    idxs, wts = [], []
    for dx, dy, wgt in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        xi, yi = x0 + dx, y0 + dy
        ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
        idxs.append((yi * w + xi)[ok])
        wts.append((wgt[ok, None] * vals[ok]))
    if not idxs:
        return
    idx = np.concatenate(idxs)
    wv = np.concatenate(wts)
    for c in range(buf_flat.shape[1]):
        buf_flat[:, c] += np.bincount(idx, weights=wv[:, c], minlength=h * w).astype(np.float32)


# size bins (in buffer pixels) -> blur sigma
_GLOW_BINS = ((0.0, 1.6, 0.0), (1.6, 4.0, 1.4), (4.0, 10.0, 3.5), (10.0, 1e9, 8.0))


def render_glow(ps: ParticleSystem, buf: np.ndarray, scale: float) -> None:
    """Additively render particles into ``buf`` (h, w, 3 float32) at ``scale`` x frame res."""
    n = ps.n
    if n == 0:
        return
    h, w = buf.shape[:2]
    env = ps.envelope()
    size = ps.current_size() * scale
    vals = ps.color[:n] * (ps.intensity[:n] * env)[:, None]
    px, py = ps.x[:n] * scale, ps.y[:n] * scale
    streak = ps.streak[:n]
    if streak.any():  # motion streaks: extra taps trailing behind fast particles
        sx, sy = ps.vx[:n] * scale * streak, ps.vy[:n] * scale * streak
        taps = [(px, py, vals)]
        for j, fall in ((1, 0.7), (2, 0.45), (3, 0.25)):
            taps.append((px - sx * j / 3, py - sy * j / 3, vals * fall))
        px = np.concatenate([t[0] for t in taps])
        py = np.concatenate([t[1] for t in taps])
        vals = np.concatenate([t[2] for t in taps])
        size = np.tile(size, 4)
    for lo, hi, sigma in _GLOW_BINS:
        sel = (size >= lo) & (size < hi)
        if not sel.any():
            continue
        # larger sprites spread their energy; compensate so they don't look dim
        gain = 1.0 if sigma == 0 else min(2.0 * np.pi * sigma * sigma * 0.35, 40.0)
        if sigma == 0:
            _bilinear_splat(buf.reshape(-1, 3), h, w, px[sel], py[sel], vals[sel])
        else:
            tmp = np.zeros((h, w, 3), np.float32)
            _bilinear_splat(tmp.reshape(-1, 3), h, w, px[sel], py[sel], vals[sel] * gain)
            buf += fast_blur(tmp, sigma)


_SMOKE_BINS = ((0.0, 5.0, 1.6), (5.0, 10.0, 3.5), (10.0, 18.0, 6.5), (18.0, 1e9, 11.0))


def render_smoke(ps: ParticleSystem, density: np.ndarray, color_acc: np.ndarray, scale: float) -> None:
    """Accumulate smoke density (h, w) and premultiplied colour (h, w, 3) at ``scale``."""
    n = ps.n
    if n == 0:
        return
    h, w = density.shape
    env = ps.envelope()
    size = ps.current_size() * scale
    dens = (ps.intensity[:n] * env).astype(np.float32)
    px, py = ps.x[:n] * scale, ps.y[:n] * scale
    for lo, hi, sigma in _SMOKE_BINS:
        sel = (size >= lo) & (size < hi)
        if not sel.any():
            continue
        tmp = np.zeros((h * w, 4), np.float32)
        # area normalisation keeps per-particle optical mass roughly constant as it grows
        d = dens[sel] * (2.0 * np.pi * sigma * sigma) * 0.42
        vals = np.concatenate([d[:, None], ps.color[:n][sel] * d[:, None]], axis=1)
        _bilinear_splat(tmp, h, w, px[sel], py[sel], vals)
        tmp = fast_blur(tmp.reshape(h, w, 4), sigma)
        density += tmp[..., 0]
        color_acc += tmp[..., 1:]
