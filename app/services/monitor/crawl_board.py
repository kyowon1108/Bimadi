"""학교 서버에 보낸 요청마다 답이 무엇이었는지. 서버마다 마지막 성공과 오늘 보낸 수를 안다."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.metrics import Counter, Reading

KST = ZoneInfo("Asia/Seoul")


@dataclass(slots=True)
class CrawledServer:
    asked_at: float | None = None
    succeeded_at: float | None = None
    last_status: str = ""  # 200, 403, network처럼
    day: str = ""
    requests: int = 0
    failed: int = 0


class CrawlBoard:
    def __init__(self, *, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._servers: dict[str, CrawledServer] = {}
        self._ok = self._failed = 0

    def _today(self) -> str:
        return datetime.fromtimestamp(self._clock(), KST).date().isoformat()

    def fetched(self, server: str, reason: str) -> None:
        """`reason`은 StreamFetchResult의 것. `ok`이거나 `http_403`처럼 까닭이다."""
        now, today = self._clock(), self._today()
        good = reason == "ok"
        with self._lock:
            seen = self._servers.setdefault(server, CrawledServer())
            if seen.day != today:
                seen.day, seen.requests, seen.failed = today, 0, 0
            seen.asked_at = now
            seen.last_status = "200" if good else reason.removeprefix("http_")
            seen.requests += 1
            seen.failed += not good
            if good:
                seen.succeeded_at = now
            self._ok += good
            self._failed += not good

    def last_success(self) -> float | None:
        with self._lock:
            return max(
                (s.succeeded_at for s in self._servers.values() if s.succeeded_at), default=None
            )

    def servers(self) -> dict[str, CrawledServer]:
        today = self._today()
        with self._lock:
            return {
                key: CrawledServer(
                    **{**asdict(s), **({} if s.day == today else {"requests": 0, "failed": 0})}
                )
                for key, s in self._servers.items()
            }

    def read(self) -> Reading:
        with self._lock:
            ok, failed, self._ok, self._failed = self._ok, self._failed, 0, 0
        return Reading({Counter.CRAWL_OK: ok, Counter.CRAWL_FAILED: failed})

    def dump(self) -> dict[str, Any]:
        with self._lock:
            return {key: asdict(s) for key, s in self._servers.items()}

    def load(self, saved: dict[str, Any]) -> None:
        with self._lock:
            self._servers = {key: CrawledServer(**s) for key, s in saved.items()}
