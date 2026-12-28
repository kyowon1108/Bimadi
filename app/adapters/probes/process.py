"""이 프로세스가 쓴 CPU, 메모리(RSS), 열린 파일, 스레드."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from app.domain.metrics import Counter, Gauge, Level, Reading

MB = 1024 * 1024
PROC = Path("/proc/self")


def rss_mb() -> float | None:
    """지금 물리 메모리에 올라와 있는 양. 리눅스가 아니면 None."""
    try:
        pages = int((PROC / "statm").read_text(encoding="ascii").split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return pages * os.sysconf("SC_PAGE_SIZE") / MB


def open_fds() -> int | None:
    try:
        return len(os.listdir(PROC / "fd"))
    except OSError:
        return None


class ProcessProbe:
    def __init__(self) -> None:
        self._cpu_s = time.process_time()

    def read(self) -> Reading:
        now = time.process_time()
        used, self._cpu_s = now - self._cpu_s, now
        levels = {
            Gauge.RSS_MB: rss_mb(),
            Gauge.FDS: open_fds(),
            Gauge.OS_THREADS: threading.active_count(),
        }
        return Reading(
            {Counter.CPU_SECONDS: used},
            {name: Level.of(value) for name, value in levels.items() if value is not None},
        )
