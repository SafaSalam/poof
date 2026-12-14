"""Virtual camera output via pyvirtualcam, on its own thread.

The output thread paces itself to the configured FPS and *always* sends a frame: if the
renderer has nothing new (e.g. the webcam is reconnecting) the last frame is repeated, so
meeting apps never see the camera freeze or drop. While the person is invisible the frames
simply contain the background and effects.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from enum import Enum
from typing import Callable, Optional

import cv2
import numpy as np

from .buffers import LatestSlot, RateMeter

log = logging.getLogger(__name__)


class VCamStatus(str, Enum):
    OFF = "off"
    STARTING = "starting"
    LIVE = "live"
    ERROR = "error"


def _help_for(exc: Exception) -> str:
    msg = str(exc)
    if sys.platform.startswith("win"):
        return (
            "No virtual camera driver found. Install OBS Studio (28 or newer) — it ships the "
            "'OBS Virtual Camera' driver — then restart POOF!. Close OBS's own virtual camera "
            f"if it is running. (Details: {msg})"
        )
    if sys.platform == "darwin":
        return (
            "Install OBS Studio 30+, open it once and click 'Start Virtual Camera' to approve the "
            f"system extension, then stop it and retry. (Details: {msg})"
        )
    return (
        "Load the v4l2loopback module, e.g. `sudo modprobe v4l2loopback devices=1 exclusive_caps=1 "
        f"card_label=POOF`. (Details: {msg})"
    )


class VirtualCameraOutput:
    def __init__(self, source: LatestSlot[np.ndarray], camera_factory: Callable | None = None) -> None:
        self.source = source
        self.meter = RateMeter()
        self.status = VCamStatus.OFF
        self.message = ""
        self.device = ""
        self.frames_sent = 0
        self._factory = camera_factory
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._listeners: list[Callable[[VCamStatus, str], None]] = []

    def add_listener(self, fn: Callable[[VCamStatus, str], None]) -> None:
        self._listeners.append(fn)

    def _set(self, status: VCamStatus, msg: str) -> None:
        self.status, self.message = status, msg
        for fn in list(self._listeners):
            try:
                fn(status, msg)
            except Exception:
                pass

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, width: int, height: int, fps: int, backend: str = "auto", wait: float = 5.0) -> bool:
        """Start streaming. Returns True once the device is open (False → preview-only mode)."""
        self.stop()
        self._stop.clear()
        self._ready.clear()
        self._set(VCamStatus.STARTING, "Starting virtual camera…")
        self._thread = threading.Thread(target=self._run, args=(width, height, fps, backend), name="poof-vcam", daemon=True)
        self._thread.start()
        self._ready.wait(wait)
        return self.status == VCamStatus.LIVE

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._thread = None
        if self.status != VCamStatus.ERROR:
            self._set(VCamStatus.OFF, "Virtual camera off")

    def _open(self, width: int, height: int, fps: int, backend: str):
        if self._factory is not None:
            return self._factory(width, height, fps)
        import pyvirtualcam  # imported lazily so preview-only mode works without it

        kwargs = dict(width=width, height=height, fps=fps, fmt=pyvirtualcam.PixelFormat.BGR, print_fps=False)
        if backend and backend != "auto":
            kwargs["backend"] = backend
        return pyvirtualcam.Camera(**kwargs)

    def _run(self, width: int, height: int, fps: int, backend: str) -> None:
        try:
            cam = self._open(width, height, fps, backend)
        except Exception as exc:
            log.warning("virtual camera failed: %s", exc)
            self._set(VCamStatus.ERROR, _help_for(exc))
            self._ready.set()
            return
        self.device = getattr(cam, "device", "") or "virtual camera"
        self._set(VCamStatus.LIVE, f"Streaming to “{self.device}” · {width}×{height} @ {fps} fps")
        self._ready.set()
        last = np.zeros((height, width, 3), np.uint8)
        period = 1.0 / fps
        next_t = time.perf_counter()
        try:
            while not self._stop.is_set():
                frame, _ = self.source.get()
                if frame is not None:
                    if frame.shape[1] != width or frame.shape[0] != height:
                        frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
                    last = frame
                cam.send(np.ascontiguousarray(last))
                self.frames_sent += 1
                self.meter.tick()
                next_t += period
                delay = next_t - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
                else:
                    next_t = time.perf_counter()  # we're late: don't try to catch up in a burst
        except Exception as exc:  # device yanked, driver crashed …
            log.exception("virtual camera stream failed")
            self._set(VCamStatus.ERROR, f"Virtual camera stopped: {exc}")
        finally:
            try:
                cam.close()
            except Exception:
                pass
