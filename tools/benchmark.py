"""Measure per-stage cost of the POOF! pipeline and print a Markdown report.

    python tools/benchmark.py [--image some_person.jpg] [--frames 120]

Segmentation runs the real MediaPipe models on a real photo (MediaPipe's public-domain
portrait test asset is used if no --image is given and it can be downloaded/cached).
"""
from __future__ import annotations

import argparse
import os
import platform
import sys
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from poof.config import cache_dir  # noqa: E402
from poof.core.background import BackgroundProvider  # noqa: E402
from poof.core.camera import cover_resize  # noqa: E402
from poof.core.compositor import Compositor  # noqa: E402
from poof.core.segmentation import MaskRefiner, MediaPipeSegmenter  # noqa: E402
from poof.fx import REGISTRY  # noqa: E402
from poof.fx.base import FrameContext, FxLayers  # noqa: E402

PORTRAIT_URL = "https://storage.googleapis.com/mediapipe-assets/portrait.jpg"


def load_image(path: str | None) -> np.ndarray:
    if path:
        return cv2.imread(path)
    p = cache_dir() / "testdata" / "portrait.jpg"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(PORTRAIT_URL, timeout=20) as r:
            p.write_bytes(r.read())
    img = cv2.imread(str(p))
    return img[: int(img.shape[0] * 0.62)]


def stats(ms: list[float]) -> str:
    a = np.array(ms)
    return f"{a.mean():6.1f} | {np.percentile(a, 95):6.1f} | {1000 / a.mean():6.0f}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image")
    ap.add_argument("--frames", type=int, default=90)
    args = ap.parse_args()
    src = load_image(args.image)
    cv2.setNumThreads(0)
    cv2.setNumThreads(-1)
    print(f"## POOF! benchmark\n\n{platform.platform()} · Python {platform.python_version()} · "
          f"{os.cpu_count()} logical CPUs · OpenCV {cv2.__version__}\n")

    print("### Segmentation (per frame, real MediaPipe)\n")
    print("| stage | resolution | mean ms | p95 ms | max fps |\n|---|---|---|---|---|")
    masks = {}
    for kind in ("fast", "quality"):
        try:
            seg = MediaPipeSegmenter(kind)
        except Exception as exc:
            print(f"| {kind} model | – | unavailable: {exc} | | |")
            continue
        for w, h in ((640, 360), (1280, 720)):
            img = cover_resize(src, w, h)
            ref = MaskRefiner()
            t_seg, t_ref = [], []
            for _ in range(args.frames):
                t0 = time.perf_counter()
                raw = seg(img)
                t1 = time.perf_counter()
                m = ref(raw, img)
                t2 = time.perf_counter()
                t_seg.append((t1 - t0) * 1000)
                t_ref.append((t2 - t1) * 1000)
            masks[(w, h)] = m
            print(f"| {kind} model inference | {w}×{h} | {stats(t_seg)} |")
            print(f"| mask refine (temporal + guided filter) | {w}×{h} | {stats(t_ref)} |")
        seg.close()

    print("\n### Effects + compositing (per output frame)\n")
    print("| effect | resolution | mean ms | p95 ms | max fps |\n|---|---|---|---|---|")
    for w, h in ((640, 360), (1280, 720), (1920, 1080)):
        img = cover_resize(src, w, h)
        mask = masks.get((w, h))
        if mask is None:
            mask = cv2.resize(masks[(1280, 720)], (w, h))
        bg = BackgroundProvider()
        bg.plate.update(img, mask)
        comp = Compositor()
        # passthrough (visible, no effect) and invisible frames
        for label, alpha in (("idle / visible (passthrough)", 1.0), ("invisible (background only)", 0.0)):
            ts = []
            for i in range(args.frames):
                t0 = time.perf_counter()
                ctx = FrameContext(img, mask, i / 30)
                fx = FxLayers.for_frame(h, w)
                if alpha >= 1.0:
                    comp.compose(ctx, img, 1.0, fx, person_visible_shortcut=True)
                else:
                    comp.compose(ctx, bg.layer("original", img, mask, i / 30), 0.0, fx)
                ts.append((time.perf_counter() - t0) * 1000)
            print(f"| {label} | {w}×{h} | {stats(ts)} |")
        for eid, cls in REGISTRY.items():
            for direction in ("out", "in"):
                eff = cls(direction, seed=0)
                ts, t = [], 0.0
                while not eff.done:
                    t0 = time.perf_counter()
                    ctx = FrameContext(img, mask, t)
                    eff.update(1 / 30, ctx)
                    fx = FxLayers.for_frame(h, w)
                    eff.render(ctx, fx)
                    comp.compose(ctx, bg.layer("original", img, mask, t), eff.person_alpha(ctx), fx)
                    ts.append((time.perf_counter() - t0) * 1000)
                    t += 1 / 30
                print(f"| {cls.name} ({direction}) | {w}×{h} | {stats(ts)} |")


if __name__ == "__main__":
    main()
