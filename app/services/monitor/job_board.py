"""뒤에서 도는 일마다 마지막 실행, 걸린 시간, 이어서 실패한 횟수."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from typing import Any

from app.services.monitor.error_log import ErrorLog

STALE_S = 24 * 3600


@dataclass(slots=True)
class Job:
    name: str
    started_at: float | None = None
    duration_ms: float | None = None
    succeeded_at: float | None = None
    next_at: float | None = None
    failures: int = 0
    runs: int = 0
    last_error: str = ""


class JobBoard:
    def __init__(self, errors: ErrorLog, *, clock: Callable[[], float] = time.time) -> None:
        self._errors = errors
        self._clock = clock
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._running: set[str] = set()

    @contextmanager
    def run(self, name: str, *, every_s: float | None = None) -> Iterator[None]:
        """한 번 도는 동안을 감싼다. 예외는 적고 그대로 다시 낸다."""
        started = self._clock()
        with self._lock:
            job = self._jobs.setdefault(name, Job(name))
            job.started_at = started
            self._running.add(name)
        error: Exception | None = None
        try:
            yield
        except Exception as raised:
            error = raised
            self._errors.record(raised, f"job:{name}")
            raise
        finally:
            now = self._clock()
            with self._lock:
                self._running.discard(name)
                job.runs += 1
                job.duration_ms = (now - started) * 1000
                job.next_at = now + every_s if every_s is not None else None
                job.failures = job.failures + 1 if error else 0
                job.last_error = type(error).__name__ if error else ""
                if error is None:
                    job.succeeded_at = now

    def plan(self, name: str, at: float | None) -> None:
        """정해진 때에 도는 일의 다음 차례."""
        with self._lock:
            self._jobs.setdefault(name, Job(name)).next_at = at

    def worst_streak(self) -> int:
        """이름이 바뀌었거나 없앤 작업의 옛 실패로 영영 울리지 않게, 하루 넘게 안 돈 것은 뺀다."""
        since = self._clock() - STALE_S
        with self._lock:
            live = [job for job in self._jobs.values() if (job.started_at or 0.0) >= since]
            return max((job.failures for job in live), default=0)

    def view(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {**asdict(job), "running": job.name in self._running}
                for job in sorted(self._jobs.values(), key=lambda j: (-j.failures, j.name))
            ]

    def dump(self) -> dict[str, Any]:
        with self._lock:
            return {name: asdict(job) for name, job in self._jobs.items()}

    def load(self, saved: dict[str, Any]) -> None:
        with self._lock:
            for name, job in saved.items():
                self._jobs[name] = Job(**{**job, "next_at": None})
