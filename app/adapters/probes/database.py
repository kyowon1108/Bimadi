"""SQLite를 쓰는 시간. 잠금을 기다린 때와 붙잡고 있던 때를 나눠 잰다."""

from __future__ import annotations

import threading

from app.domain.histogram import Histogram
from app.domain.metrics import DB_BOUNDS_MS, Reading, Timing


class DatabaseProbe:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._wait, self._held = Histogram(DB_BOUNDS_MS), Histogram(DB_BOUNDS_MS)

    def __call__(self, waited_s: float, held_s: float) -> None:
        with self._lock:
            self._wait.record(waited_s * 1000)
            self._held.record(held_s * 1000)

    def read(self) -> Reading:
        with self._lock:
            wait, held = self._wait, self._held
            self._wait, self._held = Histogram(DB_BOUNDS_MS), Histogram(DB_BOUNDS_MS)
        if not held.total:
            return Reading()
        return Reading(timings={Timing.DB_LOCK_WAIT: wait, Timing.DB_TRANSACTION: held})
