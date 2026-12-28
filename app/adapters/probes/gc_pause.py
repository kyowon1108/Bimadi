"""파이썬이 메모리를 치우느라 멈춘 시간."""

from __future__ import annotations

import gc
import time

from app.domain.metrics import Counter, Gauge, Level, Reading


class GcProbe:
    """치우기는 아무 때나, 어느 스레드에서나 일어난다. 여기서는 잠금을 잡지 않는다."""

    def __init__(self) -> None:
        self._started = 0.0
        self._total_ms = self._peak_ms = 0.0
        self._runs = 0

    def start(self) -> None:
        if self._on_gc not in gc.callbacks:
            gc.callbacks.append(self._on_gc)

    def stop(self) -> None:
        if self._on_gc in gc.callbacks:
            gc.callbacks.remove(self._on_gc)

    def _on_gc(self, phase: str, _info: dict[str, int]) -> None:
        if phase == "start":
            self._started = time.perf_counter()
            return
        took = (time.perf_counter() - self._started) * 1000
        self._total_ms += took
        self._peak_ms = max(self._peak_ms, took)
        self._runs += 1

    def read(self) -> Reading:
        total, peak, runs = self._total_ms, self._peak_ms, self._runs
        self._total_ms = self._peak_ms = 0.0
        self._runs = 0
        return Reading(
            {Counter.GC_PAUSE_MS: total, Counter.GC_RUNS: runs},
            {Gauge.GC_PAUSE_MS: Level.of(peak)},
        )
