import time

import numpy as np

from poof.core.camera import CameraManager, CameraStatus


class FlakyCamera:
    """Delivers frames, then 'gets unplugged' (read fails) after n frames."""

    instances = []

    def __init__(self, w, h, fail_after=None, open_ok=True):
        self.w, self.h, self.fail_after, self.open_ok, self.n = w, h, fail_after, open_ok, 0
        FlakyCamera.instances.append(self)

    def isOpened(self):
        return self.open_ok

    def read(self):
        time.sleep(1 / 120)
        self.n += 1
        if self.fail_after is not None and self.n > self.fail_after:
            return False, None
        return True, np.full((self.h, self.w, 3), self.n % 255, np.uint8)

    def release(self):
        pass


def wait_for(pred, timeout=5.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(0.01)
    return False


def test_captures_frames_and_mirrors():
    cm = CameraManager(0, (64, 48), 30, mirror=True, open_fn=lambda i, w, h, f: FlakyCamera(w, h))
    cm.start()
    try:
        assert wait_for(lambda: cm.status == CameraStatus.LIVE)
        assert wait_for(lambda: cm.frames.seq > 10)
        f, _ = cm.frames.get()
        assert f.image.shape == (48, 64, 3) and cm.actual_size == (64, 48)
    finally:
        cm.stop()
    assert cm.status == CameraStatus.STOPPED


def test_disconnect_and_reconnect():
    opens = []

    def open_fn(i, w, h, fps):
        opens.append(i)
        # first device dies after 20 frames, 2nd open attempt fails, 3rd works forever
        if len(opens) == 1:
            return FlakyCamera(w, h, fail_after=20)
        if len(opens) == 2:
            return FlakyCamera(w, h, open_ok=False)
        return FlakyCamera(w, h)

    statuses = []
    cm = CameraManager(0, (32, 24), 30, open_fn=open_fn, fail_threshold=5, retry_interval=0.05)
    cm.add_listener(lambda s, m: statuses.append(s))
    cm.start()
    try:
        assert wait_for(lambda: len(opens) >= 3 and cm.status == CameraStatus.LIVE)
        seq = cm.frames.seq
        assert wait_for(lambda: cm.frames.seq > seq + 5)
    finally:
        cm.stop()
    assert CameraStatus.DISCONNECTED in statuses
    assert statuses.index(CameraStatus.DISCONNECTED) < len(statuses) - 1
    assert cm.reconnects >= 1


def test_open_exception_is_survived():
    calls = []

    def open_fn(i, w, h, f):
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("driver exploded")
        return FlakyCamera(w, h)

    cm = CameraManager(0, (32, 24), 30, open_fn=open_fn, retry_interval=0.02)
    cm.start()
    try:
        assert wait_for(lambda: cm.status == CameraStatus.LIVE)
    finally:
        cm.stop()


def test_reconfigure_switches_device():
    seen = []

    def open_fn(i, w, h, f):
        seen.append((i, w, h))
        return FlakyCamera(w, h)

    cm = CameraManager(0, (32, 24), 30, open_fn=open_fn)
    cm.start()
    try:
        assert wait_for(lambda: cm.status == CameraStatus.LIVE)
        cm.configure(index=2, size=(40, 30))
        assert wait_for(lambda: (2, 40, 30) in seen and cm.frames.get()[0].image.shape == (30, 40, 3))
    finally:
        cm.stop()
