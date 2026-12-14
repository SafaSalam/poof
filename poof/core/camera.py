"""Webcam capture on its own thread, with device discovery and automatic reconnection."""
from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional, Protocol

import cv2
import numpy as np

from .buffers import LatestSlot, RateMeter

log = logging.getLogger(__name__)

# Devices that are themselves virtual cameras. Selecting one as input would feed POOF!
# its own output, so they are flagged in the UI.
VIRTUAL_CAMERA_NAMES = ("obs virtual camera", "unity video capture", "poof", "v4l2loopback", "dummy video device")


class CameraStatus(str, Enum):
    STOPPED = "stopped"
    CONNECTING = "connecting"
    LIVE = "live"
    DISCONNECTED = "disconnected"


@dataclass
class CameraFrame:
    image: np.ndarray  # BGR uint8
    timestamp: float  # perf_counter() at capture
    index: int


@dataclass
class CameraInfo:
    index: int
    name: str

    @property
    def is_virtual(self) -> bool:
        return any(v in self.name.lower() for v in VIRTUAL_CAMERA_NAMES)


class FrameSource(Protocol):
    def read(self) -> tuple[bool, Optional[np.ndarray]]: ...
    def release(self) -> None: ...
    def isOpened(self) -> bool: ...


def _default_backend() -> int:
    if sys.platform.startswith("win"):
        return cv2.CAP_DSHOW  # fast open, honours resolution requests, supports MJPG
    if sys.platform == "darwin":
        return cv2.CAP_AVFOUNDATION
    return cv2.CAP_V4L2


def open_opencv_camera(index: int, width: int, height: int, fps: int) -> FrameSource:
    cap = cv2.VideoCapture(index, _default_backend())
    if not cap.isOpened():
        cap.release()
        cap = cv2.VideoCapture(index)  # let OpenCV pick any backend
    if cap.isOpened():
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        cap.set(cv2.CAP_PROP_FPS, fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # we always want the freshest frame
    return cap


def _windows_device_names() -> list[str]:
    try:  # optional dependency, Windows only: real DirectShow friendly names
        from pygrabber.dshow_graph import FilterGraph  # type: ignore

        return list(FilterGraph().get_input_devices())
    except Exception:
        return []


def list_cameras(max_index: int = 6) -> list[CameraInfo]:
    """Probe for connected cameras. Names come from DirectShow on Windows when available."""
    names = _windows_device_names() if sys.platform.startswith("win") else []
    if names:
        return [CameraInfo(i, n) for i, n in enumerate(names)]
    found: list[CameraInfo] = []
    for i in range(max_index):
        if sys.platform.startswith("linux"):
            import os

            if not os.path.exists(f"/dev/video{i}"):
                continue
            try:
                name = open(f"/sys/class/video4linux/video{i}/name").read().strip()
            except OSError:
                name = f"Camera {i}"
        else:
            name = f"Camera {i}"
        cap = cv2.VideoCapture(i, _default_backend())
        ok = cap.isOpened() and cap.read()[0]
        cap.release()
        if ok:
            found.append(CameraInfo(i, name))
    return found


OpenFn = Callable[[int, int, int, int], FrameSource]


class CameraManager:
    """Continuously captures frames into a :class:`LatestSlot`.

    * Never blocks consumers: the slot only keeps the newest frame.
    * Survives unplugging: after ``fail_threshold`` failed reads the device is released and
      reopened with back-off until it comes back.
    * Can be reconfigured (device / resolution / fps) while running.
    """

    def __init__(
        self,
        index: int = 0,
        size: tuple[int, int] = (1280, 720),
        fps: int = 30,
        mirror: bool = True,
        open_fn: OpenFn = open_opencv_camera,
        fail_threshold: int = 15,
        retry_interval: float = 1.0,
    ) -> None:
        self.frames: LatestSlot[CameraFrame] = LatestSlot()
        self.meter = RateMeter()
        self._open_fn = open_fn
        self._index, self._size, self._fps, self.mirror = index, size, fps, mirror
        self._fail_threshold = fail_threshold
        self._retry_interval = retry_interval
        self._status = CameraStatus.STOPPED
        self._status_msg = ""
        self._listeners: list[Callable[[CameraStatus, str], None]] = []
        self._reconfigure = threading.Event()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._frame_index = 0
        self.reconnects = 0
        self.actual_size: tuple[int, int] | None = None

    # ---------------------------------------------------------------- public
    @property
    def status(self) -> CameraStatus:
        return self._status

    @property
    def status_message(self) -> str:
        return self._status_msg

    def add_listener(self, fn: Callable[[CameraStatus, str], None]) -> None:
        self._listeners.append(fn)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="poof-camera", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._reconfigure.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._set_status(CameraStatus.STOPPED, "")

    def configure(self, index: int | None = None, size: tuple[int, int] | None = None, fps: int | None = None) -> None:
        if index is not None:
            self._index = index
        if size is not None:
            self._size = size
        if fps is not None:
            self._fps = fps
        self._reconfigure.set()

    # --------------------------------------------------------------- internals
    def _set_status(self, status: CameraStatus, msg: str) -> None:
        changed = status != self._status or msg != self._status_msg
        self._status, self._status_msg = status, msg
        if changed:
            for fn in list(self._listeners):
                try:
                    fn(status, msg)
                except Exception:  # listener bugs must not kill capture
                    log.exception("camera listener failed")

    def _run(self) -> None:
        backoff = self._retry_interval
        while not self._stop.is_set():
            self._reconfigure.clear()
            index, (w, h), fps = self._index, self._size, self._fps
            self._set_status(CameraStatus.CONNECTING, f"Opening camera {index}…")
            try:
                cap = self._open_fn(index, w, h, fps)
            except Exception as exc:  # driver exceptions happen on some systems
                log.warning("camera open raised: %s", exc)
                cap = None
            if cap is None or not cap.isOpened():
                if cap is not None:
                    cap.release()
                self._set_status(CameraStatus.DISCONNECTED, f"Camera {index} unavailable — retrying")
                self._reconfigure.wait(backoff)
                backoff = min(backoff * 1.5, 4.0)
                continue

            backoff = self._retry_interval
            failures = 0
            got_first = False
            while not self._stop.is_set() and not self._reconfigure.is_set():
                ok, img = cap.read()
                if not ok or img is None or img.size == 0:
                    failures += 1
                    if failures >= self._fail_threshold:
                        break
                    time.sleep(0.02)
                    continue
                failures = 0
                if img.ndim == 2:
                    img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
                elif img.shape[2] == 4:
                    img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
                if self.mirror:
                    img = cv2.flip(img, 1)
                if not got_first:
                    got_first = True
                    self.actual_size = (img.shape[1], img.shape[0])
                    self._set_status(CameraStatus.LIVE, f"Camera {index} · {img.shape[1]}×{img.shape[0]}")
                self._frame_index += 1
                self.frames.put(CameraFrame(img, time.perf_counter(), self._frame_index))
                self.meter.tick()
            cap.release()
            if not self._stop.is_set() and not self._reconfigure.is_set():
                self.reconnects += 1
                self._set_status(CameraStatus.DISCONNECTED, "Camera disconnected — reconnecting…")
                self._reconfigure.wait(self._retry_interval)


class LoopingFileSource:
    """Developer/test source: loops an image or video file *as if* it were a camera.

    Only reachable through the ``--dev-source`` command-line flag; the app itself always
    uses the real webcam.
    """

    def __init__(self, path: str, width: int, height: int, fps: int, jitter: bool = True) -> None:
        self._img = cv2.imread(path)
        self._cap = None if self._img is not None else cv2.VideoCapture(path)
        self._size, self._period, self._jitter = (width, height), 1.0 / max(fps, 1), jitter
        self._next = time.perf_counter()
        self._t0 = time.perf_counter()
        if self._img is not None:
            self._img = _cover_resize(self._img, width, height)

    def isOpened(self) -> bool:
        return self._img is not None or (self._cap is not None and self._cap.isOpened())

    def read(self):
        now = time.perf_counter()
        if self._next > now:
            time.sleep(self._next - now)
        self._next = max(self._next + self._period, time.perf_counter() - self._period)
        if self._img is not None:
            if not self._jitter:
                return True, self._img.copy()
            t = time.perf_counter() - self._t0  # gentle sway so temporal code is exercised
            m = np.float32([[1, 0, 6 * np.sin(t * 1.3)], [0, 1, 3 * np.sin(t * 0.9)]])
            return True, cv2.warpAffine(self._img, m, self._size, borderMode=cv2.BORDER_REFLECT)
        ok, frame = self._cap.read()
        if not ok:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self._cap.read()
        return ok, (_cover_resize(frame, *self._size) if ok else None)

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()


def _cover_resize(img: np.ndarray, w: int, h: int) -> np.ndarray:
    ih, iw = img.shape[:2]
    s = max(w / iw, h / ih)
    nw, nh = int(round(iw * s)), int(round(ih * s))
    img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    x0, y0 = (nw - w) // 2, (nh - h) // 2
    return np.ascontiguousarray(img[y0 : y0 + h, x0 : x0 + w])


cover_resize = _cover_resize
