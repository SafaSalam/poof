"""Person segmentation: MediaPipe Image Segmenter + temporal smoothing + edge refinement.

The engine produces, for every processed camera frame, a float32 person mask in [0, 1] at
camera resolution. Layers derived from it (foreground person, background, clean plate) are
built by the compositor.
"""
from __future__ import annotations

import logging
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from ..config import cache_dir
from .buffers import LatestSlot, RateMeter
from .camera import CameraFrame

log = logging.getLogger(__name__)

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "models"
MODELS = {
    # Bundled (Apache-2.0, ~250 KB). 256x256 input, single "person" confidence mask.
    "fast": (
        "selfie_segmenter.tflite",
        "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite",
    ),
    # Downloaded on first use (~16 MB). Separate hair / skin / clothes classes: better hair edges.
    "quality": (
        "selfie_multiclass_256x256.tflite",
        "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite",
    ),
}


class SegmentationUnavailable(RuntimeError):
    pass


def resolve_model(kind: str, download: bool = True) -> Path:
    name, url = MODELS[kind]
    for candidate in (ASSETS / name, cache_dir() / "models" / name):
        if candidate.exists() and candidate.stat().st_size > 1000:
            return candidate
    if not download:
        raise SegmentationUnavailable(f"Model {name} not found")
    target = cache_dir() / "models" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    log.info("Downloading segmentation model %s", url)
    tmp = target.with_suffix(".part")
    try:
        with urllib.request.urlopen(url, timeout=30) as r, open(tmp, "wb") as f:
            f.write(r.read())
        tmp.replace(target)
    except Exception as exc:
        raise SegmentationUnavailable(f"Could not download {name}: {exc}") from exc
    return target


class MediaPipeSegmenter:
    """Thin wrapper around ``mediapipe.tasks.vision.ImageSegmenter`` in VIDEO mode."""

    def __init__(self, kind: str = "fast", max_width: int = 640) -> None:
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision
        except Exception as exc:  # pragma: no cover - environment specific
            raise SegmentationUnavailable(f"MediaPipe is not available: {exc}") from exc
        self._mp = mp
        self.kind = kind
        self.max_width = max_width
        path = resolve_model(kind)
        opts = vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=str(path)),
            running_mode=vision.RunningMode.VIDEO,
            output_confidence_masks=True,
            output_category_mask=False,
        )
        try:
            self._seg = vision.ImageSegmenter.create_from_options(opts)
        except Exception as exc:  # pragma: no cover
            raise SegmentationUnavailable(f"Could not start MediaPipe segmenter: {exc}") from exc
        self._last_ts = 0

    def __call__(self, bgr: np.ndarray) -> np.ndarray:
        """Return a float32 person-probability mask at the (possibly downscaled) input size."""
        h, w = bgr.shape[:2]
        if w > self.max_width:
            s = self.max_width / w
            bgr = cv2.resize(bgr, (self.max_width, int(round(h * s))), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        ts = max(int(time.perf_counter() * 1000), self._last_ts + 1)
        self._last_ts = ts
        res = self._seg.segment_for_video(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb), ts)
        masks = res.confidence_masks
        if len(masks) == 1:
            m = masks[0].numpy_view()
        else:  # multiclass: category 0 is background
            m = 1.0 - masks[0].numpy_view()
        m = np.asarray(m, dtype=np.float32)
        return m[..., 0] if m.ndim == 3 else m

    def close(self) -> None:
        try:
            self._seg.close()
        except Exception:
            pass


def guided_filter(guide: np.ndarray, src: np.ndarray, radius: int, eps: float) -> np.ndarray:
    """Edge-aware filter (He et al.). Snaps the low-res mask to image edges (hair, fingers)."""
    if hasattr(cv2, "ximgproc"):
        return cv2.ximgproc.guidedFilter(guide, src, radius, eps)
    ksize = (2 * radius + 1, 2 * radius + 1)
    mean = lambda x: cv2.boxFilter(x, cv2.CV_32F, ksize)  # noqa: E731
    mi, mp_ = mean(guide), mean(src)
    cov = mean(guide * src) - mi * mp_
    var = mean(guide * guide) - mi * mi
    a = cov / (var + eps)
    b = mp_ - a * mi
    return mean(a) * guide + mean(b)


class MaskRefiner:
    """Temporal smoothing + guided-filter upsampling + soft thresholding."""

    def __init__(self, smoothing: float = 0.5, softness: float = 0.5, work_width: int = 480) -> None:
        self.smoothing = smoothing
        self.softness = softness
        self.work_width = work_width
        self._prev: Optional[np.ndarray] = None

    def reset(self) -> None:
        self._prev = None

    def __call__(self, raw: np.ndarray, frame: np.ndarray) -> np.ndarray:
        fh, fw = frame.shape[:2]
        ww = min(self.work_width, fw)
        wh = int(round(fh * ww / fw))
        m = cv2.resize(raw, (ww, wh), interpolation=cv2.INTER_LINEAR)

        # Motion-adaptive exponential smoothing: calm regions are damped strongly (no flicker),
        # moving regions follow the new estimate almost immediately (no ghosting).
        if self._prev is not None and self._prev.shape == m.shape:
            base = 0.85 - 0.6 * self.smoothing  # 0.85 (responsive) .. 0.25 (smooth)
            diff = np.abs(m - self._prev)
            k = np.clip(base + 2.5 * diff, 0.0, 1.0)
            m = self._prev + k * (m - self._prev)
        self._prev = m

        small = cv2.resize(frame, (ww, wh), interpolation=cv2.INTER_AREA)
        guide = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        r = 3 + int(round(4 * self.softness))
        m = guided_filter(guide, m.astype(np.float32), r, 1e-3 + 4e-3 * self.softness)

        lo, hi = 0.42 - 0.3 * self.softness, 0.58 + 0.3 * self.softness
        m = np.clip((m - lo) / (hi - lo), 0.0, 1.0)
        m = m * m * (3.0 - 2.0 * m)  # smoothstep
        return cv2.resize(m, (fw, fh), interpolation=cv2.INTER_LINEAR)


@dataclass
class SegmentationResult:
    frame: np.ndarray  # BGR uint8 (camera resolution)
    mask: np.ndarray  # float32 HxW in [0, 1]
    capture_ts: float
    seg_ms: float
    index: int

    @property
    def person_present(self) -> bool:
        return float(self.mask.mean()) > 0.01


SegmenterFactory = Callable[[str], Callable[[np.ndarray], np.ndarray]]


class SegmentationWorker:
    """Runs segmentation on the newest camera frame in a dedicated thread."""

    def __init__(
        self,
        source: LatestSlot[CameraFrame],
        model: str = "fast",
        smoothing: float = 0.5,
        softness: float = 0.5,
        factory: SegmenterFactory | None = None,
    ) -> None:
        self.source = source
        self.results: LatestSlot[SegmentationResult] = LatestSlot()
        self.meter = RateMeter()
        self.refiner = MaskRefiner(smoothing, softness)
        self._factory = factory or (lambda kind: MediaPipeSegmenter(kind))
        self._model = model
        self._seg = None
        self.error: str = ""
        self.active_model: str = ""
        self._stop = threading.Event()
        self._reload = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def set_model(self, model: str) -> None:
        if model != self._model:
            self._model = model
            self._reload.set()

    def set_quality(self, smoothing: float, softness: float) -> None:
        self.refiner.smoothing, self.refiner.softness = smoothing, softness

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="poof-segmentation", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._close()

    def _close(self) -> None:
        if self._seg is not None and hasattr(self._seg, "close"):
            self._seg.close()
        self._seg = None

    def _load(self) -> None:
        self._close()
        self._reload.clear()
        try:
            self._seg = self._factory(self._model)
            self.active_model, self.error = self._model, ""
        except SegmentationUnavailable as exc:
            log.warning("%s", exc)
            if self._model != "fast":
                self.error = f"{exc} — using the fast model instead"
                try:
                    self._seg = self._factory("fast")
                    self.active_model = "fast"
                    return
                except SegmentationUnavailable as exc2:
                    exc = exc2
            self.error = str(exc)
            self._seg = None
        self.refiner.reset()

    def _run(self) -> None:
        self._load()
        seq = 0
        while not self._stop.is_set():
            if self._reload.is_set():
                self._load()
            frame, new_seq = self.source.wait_newer(seq, timeout=0.25)
            if frame is None or new_seq == seq:
                continue
            seq = new_seq
            if self._seg is None:
                time.sleep(0.5)
                continue
            t0 = time.perf_counter()
            try:
                raw = self._seg(frame.image)
                mask = self.refiner(raw, frame.image)
            except Exception as exc:  # pragma: no cover - keep pipeline alive
                log.exception("segmentation failed")
                self.error = str(exc)
                continue
            ms = (time.perf_counter() - t0) * 1000
            self.meter.tick(ms)
            self.results.put(SegmentationResult(frame.image, mask, frame.timestamp, ms, frame.index))
