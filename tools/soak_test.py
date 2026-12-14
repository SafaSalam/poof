"""Sustained-operation test: run the full threaded pipeline for N minutes.

Camera → real MediaPipe segmentation → effects firing every few seconds → compositor →
virtual-camera output thread (fake driver unless --real-vcam). Reports FPS, latency, frame
timing, memory growth and errors once a minute.

    python tools/soak_test.py --minutes 10                    # uses a looping photo as the camera
    python tools/soak_test.py --minutes 10 --webcam 0 --real-vcam   # on your own machine
"""
from __future__ import annotations

import argparse
import gc
import os
import sys
import time
import tracemalloc
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from benchmark import load_image  # noqa: E402

from poof.config import Settings  # noqa: E402
from poof.core.camera import LoopingFileSource, open_opencv_camera  # noqa: E402
from poof.core.pipeline import Pipeline  # noqa: E402


def rss_mb() -> float:
    try:
        with open(f"/proc/{os.getpid()}/status") as f:
            for line in f:
                if line.startswith("VmRSS"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    try:
        import psutil  # type: ignore

        return psutil.Process().memory_info().rss / 2**20
    except Exception:
        return float("nan")


class CountingVCam:
    def __init__(self, *a):
        self.n = 0
        self.device = "soak-test sink"

    def send(self, f):
        assert f.dtype == np.uint8 and f.ndim == 3
        self.n += 1

    def close(self):
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--webcam", type=int)
    ap.add_argument("--real-vcam", action="store_true")
    ap.add_argument("--resolution", default="1280x720")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--image")
    args = ap.parse_args()

    s = Settings(camera_resolution=args.resolution, output_resolution=args.resolution, output_fps=args.fps)
    if args.webcam is not None:
        s.camera_index = args.webcam
        open_fn = open_opencv_camera
    else:
        import cv2

        img_path = Path(__file__).resolve().parent / ".soak_source.jpg"
        cv2.imwrite(str(img_path), load_image(args.image))
        s.mirror = False
        open_fn = lambda i, w, h, f: LoopingFileSource(str(img_path), w, h, f)  # noqa: E731
    sinks = []
    vf = None if args.real_vcam else (lambda w, h, f: sinks.append(CountingVCam()) or sinks[-1])
    p = Pipeline(s, open_fn=open_fn, vcam_factory=vf)
    p.start()
    ok = p.start_virtual_camera()
    print(f"virtual camera: {p.vcam.status.value} — {p.vcam.message}")
    tracemalloc.start()
    time.sleep(3)
    gc.collect()
    rss0 = rss_mb()
    effects = ["poof", "teleport", "magic_dust", "portal"]
    t_end = time.time() + args.minutes * 60
    next_fx = time.time() + 1
    next_report = time.time() + 60
    i = 0
    rejected = 0
    rows = []
    render_samples, lat_samples, out_samples = [], [], []
    start = time.time()
    while time.time() < t_end:
        now = time.time()
        if now >= next_fx:
            r = p.director.toggle(effects[i % len(effects)])
            rejected += not r.ok
            i += 1
            next_fx = now + 4.0
        st = p.stats
        render_samples.append(st.render_fps)
        lat_samples.append(st.latency_ms)
        out_samples.append(st.output_fps)
        if now >= next_report:
            next_report = now + 60
            row = (f"{(now - start) / 60:4.1f} min | render {st.render_fps:5.1f} fps ({st.render_ms:4.1f} ms avg, "
                   f"{st.render_max_ms:5.1f} max) | vcam {st.output_fps:5.1f} fps | seg {st.seg_fps:5.1f} fps "
                   f"({st.seg_ms:4.1f} ms) | latency {st.latency_ms:5.0f} ms | effects {p.director.completed} | "
                   f"RSS {rss_mb():6.0f} MB")
            print(row, flush=True)
            rows.append(row)
        time.sleep(0.25)
    st = p.stats
    sent = sinks[0].n if sinks else p.vcam.frames_sent
    p.stop()
    dur = time.time() - start
    print("\n### Soak summary")
    print(f"- duration: {dur / 60:.1f} min, effects completed: {p.director.completed}, rejected triggers: {rejected}")
    print(f"- virtual-camera frames sent: {sent} ({sent / (dur + 3):.1f} fps average, started={ok})")
    print(f"- render fps: median {np.median(render_samples):.1f}, 5th pct {np.percentile(render_samples, 5):.1f}")
    print(f"- vcam fps: median {np.median(out_samples):.1f}, 5th pct {np.percentile(out_samples, 5):.1f}")
    print(f"- latency (capture→output): median {np.median(lat_samples):.0f} ms, 95th pct {np.percentile(lat_samples, 95):.0f} ms")
    print(f"- RSS: {rss0:.0f} MB → {rss_mb():.0f} MB")
    print(f"- frames rendered: {st.frames_rendered}, camera reconnects: {p.camera.reconnects}, "
          f"segmentation error: {st.segmentation_error or 'none'}")


if __name__ == "__main__":
    main()
