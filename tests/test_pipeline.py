"""End-to-end: camera → segmentation → effects → compositor → virtual camera (fakes at the edges)."""
import time

import cv2
import numpy as np

from poof.config import Settings
from poof.core.camera import CameraStatus
from poof.core.pipeline import Pipeline
from poof.core.state_machine import PresenceState


class SceneCamera:
    """Room + a moving ellipse person. Can be 'unplugged' via the class flag."""

    unplugged = False

    def __init__(self, w, h):
        self.w, self.h, self.t = w, h, 0.0

    def isOpened(self):
        return not SceneCamera.unplugged

    def read(self):
        time.sleep(1 / 60)
        if SceneCamera.unplugged:
            return False, None
        self.t += 1 / 30
        img = np.full((self.h, self.w, 3), (90, 120, 140), np.uint8)
        cx = int(self.w / 2 + 20 * np.sin(self.t))
        cv2.ellipse(img, (cx, self.h), (self.w // 5, self.h // 2), 0, 0, 360, (30, 30, 200), -1)
        return True, img

    def release(self):
        pass


def color_segmenter(kind):
    """Deterministic test segmenter: the red ellipse is the person."""
    def seg(bgr):
        return ((bgr[..., 2] > 150) & (bgr[..., 0] < 80)).astype(np.float32)
    return seg


class FakeVCam:
    def __init__(self, *a):
        self.sent = []
        self.device = "Fake"

    def send(self, f):
        self.sent.append(float(f.mean()))

    def close(self):
        pass


def make(settings=None):
    s = settings or Settings(camera_resolution="640x360", output_resolution="640x360", output_fps=30,
                             particle_density=0.5)
    cams = []
    p = Pipeline(s, open_fn=lambda i, w, h, f: SceneCamera(w, h), segmenter_factory=color_segmenter,
                 vcam_factory=lambda w, h, f: cams.append(FakeVCam()) or cams[-1])
    return p, cams


def test_end_to_end_effects_reach_virtual_camera():
    SceneCamera.unplugged = False
    p, cams = make()
    p.start()
    try:
        assert p.start_virtual_camera()
        time.sleep(1.0)
        assert p.stats.person_present and p.stats.render_fps > 20
        assert p.director.request_exit("poof").ok
        time.sleep(2.8)
        assert p.director.state == PresenceState.INVISIBLE
        out, _ = p.output.get()
        # person (red) must be gone from the output while invisible
        assert (out[..., 2] > 150).mean() < 0.01
        assert p.director.request_enter("portal").ok
        time.sleep(3.3)
        assert p.director.state == PresenceState.VISIBLE
        n = len(cams[0].sent)
        assert n > 30 * 6  # continuous stream throughout
    finally:
        p.stop()


def test_virtual_camera_survives_camera_disconnect():
    SceneCamera.unplugged = False
    p, cams = make()
    p.camera._retry_interval = 0.05
    p.start()
    try:
        p.start_virtual_camera()
        time.sleep(0.8)
        p.director.hide_instantly()
        SceneCamera.unplugged = True
        time.sleep(1.0)
        assert p.camera.status in (CameraStatus.DISCONNECTED, CameraStatus.CONNECTING)
        before = len(cams[0].sent)
        time.sleep(1.0)
        assert len(cams[0].sent) - before > 20  # still streaming during outage
        SceneCamera.unplugged = False
        t0 = time.time()
        while p.camera.status != CameraStatus.LIVE and time.time() - t0 < 5:
            time.sleep(0.05)
        assert p.camera.status == CameraStatus.LIVE
    finally:
        SceneCamera.unplugged = False
        p.stop()


def test_rehearsal_does_not_touch_live_output():
    SceneCamera.unplugged = False
    p, _ = make()
    p.start()
    try:
        time.sleep(0.6)
        p.set_rehearsal(True)
        assert p.stage is p.rehearsal
        assert p.stage.request_exit("teleport").ok
        time.sleep(1.5)
        assert p.director.state == PresenceState.IDLE  # audience never saw it
        pf, _ = p.preview.get()
        out, _ = p.output.get()
        assert np.abs(pf.processed.astype(int) - out.astype(int)).mean() > 1
    finally:
        p.stop()


def test_placeholder_when_no_camera():
    SceneCamera.unplugged = True
    p, _ = make()
    try:
        p.render_once(1 / 30, 0.0)
        out, _ = p.output.get()
        assert out.shape == (360, 640, 3)
    finally:
        SceneCamera.unplugged = False


def test_background_modes_render(tmp_path):
    SceneCamera.unplugged = False
    img = tmp_path / "bg.png"
    cv2.imwrite(str(img), np.full((50, 50, 3), 200, np.uint8))
    for mode in ("original", "blur", "cinematic", "green", "image"):
        s = Settings(camera_resolution="640x360", output_resolution="640x360", background_mode=mode,
                     background_image=str(img))
        p, _ = make(s)
        p.start()
        try:
            time.sleep(0.5)
            p.director.request_exit("magic_dust")
            time.sleep(0.6)
            out, _ = p.output.get()
            assert out is not None and out.shape == (360, 640, 3)
        finally:
            p.stop()
