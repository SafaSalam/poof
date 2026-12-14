import time

import numpy as np

from poof.core.buffers import LatestSlot
from poof.core.vcam import VCamStatus, VirtualCameraOutput


class FakeCam:
    def __init__(self, w, h, fps):
        self.frames = []
        self.device = "Fake Cam"
        self.closed = False

    def send(self, f):
        assert f.dtype == np.uint8 and f.ndim == 3
        self.frames.append(f[0, 0].copy())

    def close(self):
        self.closed = True


def test_streams_and_repeats_last_frame_when_source_is_idle():
    slot = LatestSlot()
    cams = []
    out = VirtualCameraOutput(slot, camera_factory=lambda w, h, f: cams.append(FakeCam(w, h, f)) or cams[-1])
    slot.put(np.full((48, 64, 3), 7, np.uint8))
    assert out.start(64, 48, 30)
    assert out.status == VCamStatus.LIVE and "Fake Cam" in out.message
    time.sleep(0.5)  # no new frames published: output must keep flowing
    out.stop()
    cam = cams[0]
    assert len(cam.frames) >= 12 and all((f == 7).all() for f in cam.frames)
    assert cam.closed and out.status == VCamStatus.OFF


def test_resizes_mismatched_frames():
    slot = LatestSlot()
    cams = []
    out = VirtualCameraOutput(slot, camera_factory=lambda w, h, f: cams.append(FakeCam(w, h, f)) or cams[-1])
    slot.put(np.zeros((100, 100, 3), np.uint8))
    out.start(64, 48, 30)
    time.sleep(0.1)
    out.stop()
    assert cams[0].frames


def test_missing_driver_reports_helpful_error():
    def boom(w, h, f):
        raise RuntimeError("no backend available")

    out = VirtualCameraOutput(LatestSlot(), camera_factory=boom)
    assert out.start(64, 48, 30) is False
    assert out.status == VCamStatus.ERROR
    assert "no backend available" in out.message and len(out.message) > 60


def test_real_pyvirtualcam_absent_driver_fails_gracefully():
    """In CI there is no driver: pyvirtualcam must raise and we must fall back, not crash."""
    out = VirtualCameraOutput(LatestSlot())
    ok = out.start(64, 48, 30, wait=10)
    if ok:  # a driver actually exists on this machine
        out.stop()
    else:
        assert out.status == VCamStatus.ERROR
