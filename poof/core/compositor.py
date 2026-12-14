"""Compositing engine: person layer + background + smoke + light + transitions → output frame."""
from __future__ import annotations

import cv2
import numpy as np

from ..fx.base import Alpha, FrameContext, FxLayers
from ..fx.imgops import fast_blur
from ..fx.noise import fbm


class Compositor:
    def __init__(self) -> None:
        self._smoke_noise: np.ndarray | None = None
        self._rng = np.random.default_rng(3)

    def _detail(self, shape: tuple[int, int], t: float) -> np.ndarray:
        h, w = shape
        if self._smoke_noise is None or self._smoke_noise.shape != (h, w * 2):
            self._smoke_noise = fbm(h, w * 2, self._rng, octaves=4, base_cells=6, tileable=True)
        o = int(t * 14) % (w * 2)
        n = np.roll(self._smoke_noise, -o, axis=1)[:, :w]
        n2 = np.roll(self._smoke_noise[::-1], int(t * 9) % (w * 2), axis=1)[:, :w]
        return 0.5 * n + 0.5 * n2

    def compose(
        self,
        ctx: FrameContext,
        background: np.ndarray,
        person_alpha: Alpha,
        fx: FxLayers | None,
        person_visible_shortcut: bool = False,
    ) -> np.ndarray:
        """Return the final uint8 BGR frame.

        ``person_alpha`` multiplies the segmentation mask (1 = fully visible, 0 = gone).
        """
        frame = ctx.frame
        h, w = ctx.h, ctx.w

        # 1. person over background ------------------------------------------------
        if person_visible_shortcut and (fx is None or fx.empty):
            return frame
        if isinstance(person_alpha, (int, float)):
            pa = float(person_alpha)
            if pa <= 0.0:
                out = background.copy()
            else:
                a = ctx.mask if pa >= 1.0 else (ctx.mask * np.float32(pa))
                out = cv2.blendLinear(frame, background, a, 1.0 - a)
        else:
            a = (ctx.mask * person_alpha).astype(np.float32, copy=False)
            out = cv2.blendLinear(frame, background, a, 1.0 - a)

        if fx is None or fx.empty:
            return out

        # 2. cinematic dimming --------------------------------------------------------
        if fx.dim > 0:
            out = cv2.convertScaleAbs(out, alpha=1.0 - 0.6 * min(fx.dim, 1.0))

        # 3. smoke (alpha over) ---------------------------------------------------------
        dens = fx.smoke_density
        if dens.any():
            col = fx.smoke_color / np.maximum(dens, 1e-4)[..., None]
            d = dens
            if fx.smoke_detail > 0:
                det = self._detail(dens.shape, ctx.time)
                d = dens * (1.0 - fx.smoke_detail + fx.smoke_detail * 2.0 * det * det)
                col = col * (0.88 + 0.22 * self._detail(dens.shape, ctx.time * 0.7 + 3)[..., None])
            # self-shadowing: thick smoke is darker in its core, lighter at wispy edges
            col = col * (1.08 - 0.30 * np.clip(d / 3.0, 0, 1))[..., None]
            # thresholded optical depth -> billows get defined, cauliflower-like edges
            alpha = np.clip(1.0 - np.exp(-2.4 * (d - 0.1)), 0.0, 0.97)
            alpha_full = cv2.resize(alpha.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
            col_full = cv2.resize(np.clip(col * 255, 0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)
            out = cv2.blendLinear(col_full, out, alpha_full, 1.0 - alpha_full)

        # 4. additive light with bloom ---------------------------------------------------
        light = fx.light
        if light.any():
            bloom = light + fast_blur(light, 3) * 0.9 + fast_blur(light, 12) * 0.6
            # soft tone-map so stacked glows saturate towards white instead of clipping hard
            bloom = bloom / (1.0 + 0.35 * bloom)
            light_full = cv2.resize(np.clip(bloom * 255, 0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)
            out = cv2.add(out, light_full)

        # 5. camera shake ---------------------------------------------------------------
        dx, dy = fx.shake
        if abs(dx) > 0.3 or abs(dy) > 0.3:
            m = np.float32([[1, 0, dx], [0, 1, dy]])
            out = cv2.warpAffine(out, m, (w, h), borderMode=cv2.BORDER_REFLECT)
        return out
