"""Record a real demo from YOUR webcam: runs the live pipeline and plays every effect.

    python tools/record_demo.py --camera 0 --out poof_demo_webcam.mp4

Stand in frame; the script waits 3 s, then performs POOF! exit → Teleport entrance →
Magic Dust exit → Portal entrance, writing exactly what the virtual camera would send.
Optionally step out of frame during the first 3 seconds so the clean plate is perfect.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from poof.config import Settings  # noqa: E402
from poof.core.pipeline import Pipeline  # noqa: E402

SCRIPT = [(0.0, "exit", "poof"), (3.6, "enter", "teleport"), (7.4, "exit", "magic_dust"), (11.2, "enter", "portal")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--out", default="poof_demo_webcam.mp4")
    ap.add_argument("--resolution", default="1280x720")
    ap.add_argument("--background", default="original")
    args = ap.parse_args()
    s = Settings(camera_index=args.camera, camera_resolution=args.resolution, output_resolution=args.resolution,
                 output_fps=30, background_mode=args.background)
    p = Pipeline(s)
    p.start()
    print("Warming up — stand in frame (or step out for a moment to capture a clean plate)…")
    p.capture_clean_plate(2.5)
    time.sleep(3.0)
    w, h = s.output_size
    writer = cv2.VideoWriter(args.out, cv2.VideoWriter_fourcc(*"mp4v"), 30, (w, h))
    start = time.perf_counter()
    pending = list(SCRIPT)
    last_seq = 0
    try:
        while time.perf_counter() - start < 15.5:
            t = time.perf_counter() - start
            if pending and t >= pending[0][0]:
                _, action, eid = pending.pop(0)
                r = p.director.request_exit(eid) if action == "exit" else p.director.request_enter(eid)
                print(f"{t:5.1f}s  {r.message}")
            frame, seq = p.output.wait_newer(last_seq, 0.2)
            if frame is not None and seq != last_seq:
                last_seq = seq
                writer.write(frame)
    finally:
        writer.release()
        p.stop()
    st = p.stats
    print(f"Saved {args.out} · render {st.render_fps:.1f} fps · latency {st.latency_ms:.0f} ms")


if __name__ == "__main__":
    main()
