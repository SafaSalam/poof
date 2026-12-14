import threading
import time

from poof.core.buffers import LatestSlot, RateMeter


def test_latest_slot_keeps_only_newest_and_counts_drops():
    s = LatestSlot()
    assert s.get() == (None, 0)
    s.put(1)
    s.put(2)  # 1 was never read
    v, seq = s.get()
    assert v == 2 and seq == 2 and s.dropped == 1
    s.put(3)
    assert s.get()[0] == 3 and s.dropped == 1


def test_wait_newer_wakes_on_put():
    s = LatestSlot()
    out = []
    t = threading.Thread(target=lambda: out.append(s.wait_newer(0, 2.0)))
    t.start()
    time.sleep(0.05)
    s.put("x")
    t.join(1)
    assert out and out[0][0] == "x"


def test_wait_newer_times_out():
    s = LatestSlot()
    t0 = time.perf_counter()
    v, seq = s.wait_newer(0, 0.05)
    assert v is None and seq == 0 and time.perf_counter() - t0 < 0.5


def test_rate_meter():
    m = RateMeter(window=5)
    for i in range(31):
        m.tick(duration_ms=10, now=i / 30)
    assert 29 < m.fps < 31
    assert m.avg_ms == 10 and m.max_ms == 10
