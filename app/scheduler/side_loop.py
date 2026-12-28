"""수집과 따로 도는 고리. 한쪽이 느려도 다른 쪽이 기다리지 않는다."""

from __future__ import annotations

import threading
from collections.abc import Callable

from app.services.monitor.job_board import JobBoard


class SideLoop:
    def __init__(
        self, name: str, step: Callable[[], object], every_s: float, jobs: JobBoard
    ) -> None:
        self._name = name
        self._step = step
        self._every_s = every_s
        self._jobs = jobs
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name=self._name, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def _run(self) -> None:
        while not self._stop.wait(self._every_s):
            try:
                with self._jobs.run(self._name, every_s=self._every_s):
                    self._step()
            except Exception as error:
                print(f"[{self._name}] 실패: {type(error).__name__}", flush=True)
