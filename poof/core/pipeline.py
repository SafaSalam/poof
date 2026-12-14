"""The real-time pipeline: camera → segmentation → effects/compositing → preview + virtual camera.

Threads
  poof-camera        grabs frames as fast as the camera delivers them   (CameraManager)
  poof-segmentation  segments the newest frame, refines the mask        (SegmentationWorker)
  poof-render        fixed-rate loop: effects, compositing, outputs     (Pipeline._render_loop)
  poof-vcam          paces frames out to the virtual camera driver      (VirtualCameraOutput)
  Qt main thread     UI only; reads the newest preview frame on a timer

Every hand-off is a ``LatestSlot``, so a slow stage drops frames instead of adding latency,
and the UI thread never waits on computer vision.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import cv2
import numpy as np

from ..config import Settings
from ..fx.base import FrameContext, FxLayers
from .background import BackgroundProvider
from .buffers import LatestSlot, RateMeter
from .camera import CameraManager, CameraStatus, OpenFn, cover_resize, open_opencv_camera
from .compositor import Compositor
from .segmentation import SegmentationResult, SegmentationWorker, SegmenterFactory
from .state_machine import EffectDirector, PresenceState
from .vcam import VirtualCameraOutput

log = logging.getLogger(__name__)


@dataclass
class PipelineStats:
    capture_fps: float = 0.0
    seg_fps: float = 0.0
    seg_ms: float = 0.0
    render_fps: float = 0.0
    render_ms: float = 0.0
    render_max_ms: float = 0.0
    output_fps: float = 0.0
    latency_ms: float = 0.0
    dropped_camera: int = 0
    dropped_seg: int = 0
    frames_rendered: int = 0
    camera_status: str = ""
    segmentation_error: str = ""
    person_present: bool = False


@dataclass
class PreviewFrame:
    processed: np.ndarray
    original: np.ndarray
    mask: Optional[np.ndarray]
    stale: bool


def placeholder_card(w: int, h: int, text: str, t: float = 0.0) -> np.ndarray:
    """Branded frame shown when no camera image exists yet (keeps the virtual cam valid)."""
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    top = np.array((40, 8, 22), np.float32)
    bottom = np.array((14, 2, 8), np.float32)
    img = (top * (1 - yy) + bottom * yy).repeat(w, axis=1).astype(np.uint8)
    pulse = 0.6 + 0.4 * np.sin(t * 2.5)
    scale = h / 360
    font = cv2.FONT_HERSHEY_DUPLEX
    (tw, th), _ = cv2.getTextSize("POOF!", font, 2.2 * scale, max(2, int(3 * scale)))
    cv2.putText(img, "POOF!", ((w - tw) // 2, h // 2), font, 2.2 * scale,
                (int(154 * pulse + 60), int(61 * pulse), int(255 * pulse)), max(2, int(3 * scale)), cv2.LINE_AA)
    (sw, _), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6 * scale, 1)
    cv2.putText(img, text, ((w - sw) // 2, h // 2 + int(40 * scale)), cv2.FONT_HERSHEY_SIMPLEX, 0.6 * scale,
                (220, 200, 230), max(1, int(scale)), cv2.LINE_AA)
    return img


class Pipeline:
    def __init__(self, settings: Settings, open_fn: OpenFn = open_opencv_camera,
                 segmenter_factory: SegmenterFactory | None = None, vcam_factory: Callable | None = None) -> None:
        self.settings = settings
        w, h = settings.camera_size
        self.camera = CameraManager(settings.camera_index, (w, h), settings.camera_fps, settings.mirror, open_fn=open_fn)
        self.segmentation = SegmentationWorker(self.camera.frames, settings.segmentation_model,
                                               settings.mask_smoothing, settings.edge_softness, factory=segmenter_factory)
        self.background = BackgroundProvider()
        self.compositor = Compositor()
        self.director = EffectDirector(settings.duration_scale, settings.particle_density, settings.screen_shake)
        self.rehearsal = EffectDirector(settings.duration_scale, settings.particle_density, settings.screen_shake)
        self.rehearsing = False
        self.output: LatestSlot[np.ndarray] = LatestSlot()
        self.preview: LatestSlot[PreviewFrame] = LatestSlot()
        self.vcam = VirtualCameraOutput(self.output, camera_factory=vcam_factory)
        self.render_meter = RateMeter()
        self.stats = PipelineStats()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_seg_seq = 0
        self._last_frame: Optional[np.ndarray] = None
        self._last_mask: Optional[np.ndarray] = None
        self._last_capture_ts = 0.0
        self._last_fresh = 0.0
        self.frames_rendered = 0
        self.background.set_image(settings.background_image)
        if settings.start_invisible:
            self.director.hide_instantly()

    # ----------------------------------------------------------------- control
    def start(self) -> None:
        self._stop.clear()
        self.camera.start()
        self.segmentation.start()
        self._thread = threading.Thread(target=self._render_loop, name="poof-render", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self.vcam.stop()
        self.segmentation.stop()
        self.camera.stop()

    def start_virtual_camera(self) -> bool:
        w, h = self.settings.output_size
        return self.vcam.start(w, h, self.settings.output_fps, self.settings.vcam_backend)

    def stop_virtual_camera(self) -> None:
        self.vcam.stop()

    @property
    def stage(self) -> EffectDirector:
        """The director that UI triggers should drive (rehearsal mode only affects the preview)."""
        return self.rehearsal if self.rehearsing else self.director

    def set_rehearsal(self, on: bool) -> None:
        self.rehearsing = on
        if on:  # start rehearsal from whatever the audience currently sees
            self.rehearsal.reset()
            if self.director.state == PresenceState.INVISIBLE:
                self.rehearsal.hide_instantly()

    def apply_settings(self, s: Settings) -> None:
        old = self.settings
        self.settings = s
        if (s.camera_index, s.camera_resolution, s.camera_fps) != (old.camera_index, old.camera_resolution, old.camera_fps):
            self.camera.configure(s.camera_index, s.camera_size, s.camera_fps)
        self.camera.mirror = s.mirror
        self.segmentation.set_model(s.segmentation_model)
        self.segmentation.set_quality(s.mask_smoothing, s.edge_softness)
        for d in (self.director, self.rehearsal):
            d.duration_scale, d.density, d.shake = s.duration_scale, s.particle_density, s.screen_shake
        self.background.set_image(s.background_image)
        if self.vcam.running and (s.output_resolution, s.output_fps, s.vcam_backend) != (
                old.output_resolution, old.output_fps, old.vcam_backend):
            self.start_virtual_camera()

    def capture_clean_plate(self, seconds: float = 2.5) -> None:
        self.background.plate.start_capture(seconds)

    # ------------------------------------------------------------------- loop
    def _inputs(self, w: int, h: int) -> tuple[Optional[np.ndarray], Optional[np.ndarray], bool]:
        """Newest (frame, mask) at output size. Returns stale=True when re-using an old frame."""
        seg, seg_seq = self.segmentation.results.get()
        cam, _ = self.camera.frames.get()
        now = time.perf_counter()
        fresh = False
        if seg is not None and seg_seq != self._last_seg_seq:
            self._last_seg_seq = seg_seq
            self._set_last(seg.frame, seg.mask, seg.capture_ts, w, h)
            fresh = True
            self._update_plate(seg)
        elif cam is not None and (self._last_frame is None or (cam.timestamp - self._last_capture_ts > 0.4)):
            # segmentation unavailable or lagging badly: show the raw camera, keep last mask if any
            mask = self._last_mask if self._last_mask is not None and self.segmentation.error == "" else None
            self._set_last(cam.image, None, cam.timestamp, w, h, keep_mask=mask is not None)
            fresh = True
        if fresh:
            self._last_fresh = now
        stale = self._last_frame is None or (now - self._last_fresh > 0.5) or self.camera.status != CameraStatus.LIVE
        return self._last_frame, self._last_mask, stale

    def _set_last(self, frame, mask, ts, w, h, keep_mask: bool = False) -> None:
        if frame.shape[1] != w or frame.shape[0] != h:
            frame = cover_resize(frame, w, h)
            if mask is not None:
                mask = cover_resize(mask, w, h)
        self._last_frame = frame
        if mask is not None or not keep_mask:
            self._last_mask = mask
        self._last_capture_ts = ts

    def _update_plate(self, seg: SegmentationResult) -> None:
        if self.settings.background_mode in ("original", "blur"):
            w, h = self.settings.output_size
            frame, mask = seg.frame, seg.mask
            if frame.shape[1] != w or frame.shape[0] != h:
                frame, mask = cover_resize(frame, w, h), cover_resize(mask, w, h)
            self.background.plate.update(frame, mask)

    def _render_with(self, director: EffectDirector, ctx: FrameContext, dt: float) -> np.ndarray:
        director.update(dt, ctx)
        fx = FxLayers.for_frame(ctx.h, ctx.w)
        alpha = director.frame_params(ctx, fx)
        mode = self.settings.background_mode
        shortcut = mode == "original" and isinstance(alpha, float) and alpha >= 1.0
        if shortcut and fx.empty:
            return ctx.frame
        if self._last_mask is None and mode == "original":
            bg = ctx.frame  # no segmentation: we cannot separate the person; effects still render
        else:
            bg = self.background.layer(mode, ctx.frame, ctx.mask, ctx.time)
        return self.compositor.compose(ctx, bg, alpha, fx, person_visible_shortcut=shortcut)

    def render_once(self, dt: float, now: float) -> Optional[np.ndarray]:
        w, h = self.settings.output_size
        frame, mask, stale = self._inputs(w, h)
        if frame is None:
            msg = self.camera.status_message or "Waiting for camera…"
            out = placeholder_card(w, h, msg, now)
            self.output.put(out)
            self.preview.put(PreviewFrame(out, out, None, True))
            return out
        ctx = FrameContext(frame, mask, now)
        out = self._render_with(self.director, ctx, dt)
        preview = out
        if self.rehearsing:
            preview = self._render_with(self.rehearsal, FrameContext(frame, mask, now), dt)
        if stale and now - self._last_fresh > 3.0:  # long outage: tell the audience politely
            card = placeholder_card(w, h, "Camera reconnecting…", now)
            out = cv2.addWeighted(out, 0.35, card, 0.65, 0)
        self.output.put(out)
        self.preview.put(PreviewFrame(preview, frame, mask, stale))
        if self._last_capture_ts:
            self.stats.latency_ms = (time.perf_counter() - self._last_capture_ts) * 1000
        self.stats.person_present = mask is not None and float(mask.mean()) > 0.01
        return out

    def _render_loop(self) -> None:
        last = time.perf_counter()
        t0 = last
        next_t = last
        while not self._stop.is_set():
            period = 1.0 / max(1, self.settings.output_fps)
            now = time.perf_counter()
            dt = now - last
            last = now
            try:
                self.render_once(dt, now - t0)
            except Exception:  # never let one bad frame kill the stream
                log.exception("render failed")
            took = (time.perf_counter() - now) * 1000
            self.render_meter.tick(took)
            self.frames_rendered += 1
            self._refresh_stats()
            next_t += period
            delay = next_t - time.perf_counter()
            if delay > 0:
                self._stop.wait(delay)
            else:
                next_t = time.perf_counter()

    def _refresh_stats(self) -> None:
        s = self.stats
        s.capture_fps = self.camera.meter.fps
        s.seg_fps = self.segmentation.meter.fps
        s.seg_ms = self.segmentation.meter.avg_ms
        s.render_fps = self.render_meter.fps
        s.render_ms = self.render_meter.avg_ms
        s.render_max_ms = self.render_meter.max_ms
        s.output_fps = self.vcam.meter.fps if self.vcam.running else 0.0
        s.dropped_camera = self.camera.frames.dropped
        s.dropped_seg = self.segmentation.results.dropped
        s.frames_rendered = self.frames_rendered
        s.camera_status = self.camera.status.value
        s.segmentation_error = self.segmentation.error
