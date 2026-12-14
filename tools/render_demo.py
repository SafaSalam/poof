"""Render the README demo recording with the real POOF! engine.

Script: visible → POOF! exit → Teleport entrance → Magic Dust exit → Portal entrance.
Input frames come from ``demo_subject.DemoSubject`` (a painted presenter + ground-truth matte,
see that module for why); the effect engine, state machine, clean plate and compositor are
exactly what the app runs. Frames are rendered with a fixed 30 fps clock.

    python tools/render_demo.py --out docs/media
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from demo_subject import DemoSubject  # noqa: E402

from poof.core.background import BackgroundProvider  # noqa: E402
from poof.core.compositor import Compositor  # noqa: E402
from poof.core.state_machine import EffectDirector, PresenceState  # noqa: E402
from poof.fx import REGISTRY  # noqa: E402
from poof.fx.base import FrameContext, FxLayers  # noqa: E402

SCRIPT = [  # (time, action, effect)
    (1.0, "exit", "poof"),
    (4.2, "enter", "teleport"),
    (7.8, "exit", "magic_dust"),
    (11.4, "enter", "portal"),
]
END = 15.4


def caption(img: np.ndarray, text: str, sub: str) -> None:
    h, w = img.shape[:2]
    s = h / 720
    overlay = img.copy()
    cv2.rectangle(overlay, (0, h - int(78 * s)), (w, h), (12, 4, 18), -1)
    cv2.addWeighted(overlay, 0.6, img, 0.4, 0, img)
    cv2.putText(img, text, (int(28 * s), h - int(40 * s)), cv2.FONT_HERSHEY_DUPLEX, 1.0 * s, (154, 61, 255), max(1, int(2 * s)), cv2.LINE_AA)
    cv2.putText(img, sub, (int(30 * s), h - int(14 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.5 * s, (200, 185, 215), 1, cv2.LINE_AA)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/media")
    ap.add_argument("--size", default="1280x720")
    args = ap.parse_args()
    w, h = (int(v) for v in args.size.split("x"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    subject = DemoSubject(w, h)
    bg = BackgroundProvider()
    bg.plate.update(subject.room, np.zeros((h, w), np.float32))  # "Capture clean plate" (presenter out of frame)
    comp = Compositor()
    director = EffectDirector(seed=3)
    fps = 30
    dt = 1 / fps
    writer = cv2.VideoWriter(str(out / "poof_demo.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    gif_frames, sheet, timings, shot = [], [], [], set()
    pending = list(SCRIPT)
    label = "VISIBLE"
    n = int(END * fps)
    for i in range(n):
        t = i * dt
        if pending and t >= pending[0][0]:
            _, action, eid = pending.pop(0)
            r = director.request_exit(eid) if action == "exit" else director.request_enter(eid)
            assert r.ok, r.message
            label = f"{REGISTRY[eid].name}  ·  {'EXIT' if action == 'exit' else 'ENTRANCE'}"
        frame, mask = subject.frame(t)
        t0 = time.perf_counter()
        ctx = FrameContext(frame, mask, t)
        director.update(dt, ctx)
        fx = FxLayers.for_frame(h, w)
        alpha = director.frame_params(ctx, fx)
        layer = bg.layer("original", frame, mask, t)
        img = comp.compose(ctx, layer, alpha, fx)
        timings.append((time.perf_counter() - t0) * 1000)
        img = img.copy()
        state = director.state.value if director.active_effect is None else label
        caption(img, state, "Real POOF! effect engine  |  synthetic presenter + ground-truth matte (the app uses MediaPipe on your webcam)")
        writer.write(img)
        if i % 3 == 0:
            gif_frames.append(cv2.cvtColor(cv2.resize(img, (400, 225), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB))
        eff = director.active_effect
        if eff is not None and eff.p >= 0.33 and (eff.id, eff.direction) not in shot:
            shot.add((eff.id, eff.direction))
            sheet.append(img)
    writer.release()
    try:
        from PIL import Image

        imgs = [Image.fromarray(f) for f in gif_frames]
        imgs[0].save(out / "poof_demo.gif", save_all=True, append_images=imgs[1:], duration=100, loop=0, optimize=True)
    except ImportError:
        print("Pillow not installed: skipping GIF")
    if sheet:
        thumbs = [cv2.resize(s, (640, 360), interpolation=cv2.INTER_AREA) for s in sheet[:4]]
        while len(thumbs) < 4:
            thumbs.append(np.zeros_like(thumbs[0]))
        cv2.imwrite(str(out / "effects_sheet.jpg"), np.vstack([np.hstack(thumbs[:2]), np.hstack(thumbs[2:])]), [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(f"rendered {n} frames · effect+composite avg {np.mean(timings):.1f} ms, p95 {np.percentile(timings, 95):.1f} ms")
    assert director.state == PresenceState.VISIBLE


if __name__ == "__main__":
    main()
