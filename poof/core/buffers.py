"""Thread hand-off primitives.

Every stage of the pipeline publishes into a ``LatestSlot``: a single-item mailbox that
always holds the *newest* value. Producers never block and consumers never see stale
queues pile up, so a slow stage simply drops frames instead of adding latency.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Generic, Optional, TypeVar

T = TypeVar("T")


class LatestSlot(Generic[T]):
    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._value: Optional[T] = None
        self._seq = 0
        self.dropped = 0
        self._last_read_seq = 0

    def put(self, value: T) -> int:
        with self._cond:
            if self._seq != self._last_read_seq and self._value is not None:
                self.dropped += 1  # previous value was never consumed
            self._value = value
            self._seq += 1
            self._cond.notify_all()
            return self._seq

    def get(self) -> tuple[Optional[T], int]:
        with self._cond:
            self._last_read_seq = self._seq
            return self._value, self._seq

    def wait_newer(self, seq: int, timeout: float) -> tuple[Optional[T], int]:
        """Block until a value newer than ``seq`` is published (or timeout)."""
        with self._cond:
            if self._seq <= seq:
                self._cond.wait(timeout)
            self._last_read_seq = self._seq
            return self._value, self._seq

    @property
    def seq(self) -> int:
        return self._seq

    def clear(self) -> None:
        with self._cond:
            self._value = None


class RateMeter:
    """Rolling frames-per-second and duration statistics."""

    def __init__(self, window: float = 2.0) -> None:
        self.window = window
        self._ticks: deque[float] = deque()
        self._durations: deque[tuple[float, float]] = deque()
        self._lock = threading.Lock()

    def tick(self, duration_ms: float | None = None, now: float | None = None) -> None:
        now = time.perf_counter() if now is None else now
        with self._lock:
            self._ticks.append(now)
            if duration_ms is not None:
                self._durations.append((now, duration_ms))
            cutoff = now - self.window
            while self._ticks and self._ticks[0] < cutoff:
                self._ticks.popleft()
            while self._durations and self._durations[0][0] < cutoff:
                self._durations.popleft()

    @property
    def fps(self) -> float:
        with self._lock:
            if len(self._ticks) < 2:
                return 0.0
            span = self._ticks[-1] - self._ticks[0]
            return (len(self._ticks) - 1) / span if span > 0 else 0.0

    @property
    def avg_ms(self) -> float:
        with self._lock:
            if not self._durations:
                return 0.0
            return sum(d for _, d in self._durations) / len(self._durations)

    @property
    def max_ms(self) -> float:
        with self._lock:
            return max((d for _, d in self._durations), default=0.0)
