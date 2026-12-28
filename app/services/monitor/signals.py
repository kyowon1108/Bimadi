"""알림 규칙이 보는 값을 지금 잰 것에서 뽑는다. DB는 재시작 횟수를 볼 때만 연다."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from app.domain.alerts import Signal
from app.domain.board_quiet import CLOSES, OPENS
from app.domain.metrics import Counter, Gauge
from app.domain.time_series import SERIES
from app.domain.traffic import Traffic
from app.services.monitor.crawl_board import CrawlBoard
from app.services.monitor.job_board import JobBoard
from app.services.monitor.minute_facts import MinuteFacts
from app.services.traffic_meter import TrafficMeter

KST = ZoneInfo("Asia/Seoul")
WINDOW_S = 300.0
SHORT_S = 60.0
ENOUGH_REQUESTS = 20  # 5분에 몇 번뿐이면 하나만 실패해도 몇십 %가 된다
# 방금 지난 몇 분을 메모리에서만 세는 것. 다시 켜면 처음부터라 한동안 멀쩡해 보인다
WINDOWED = frozenset(
    {
        Signal.ERROR_SHARE,
        Signal.P95_MS,
        Signal.SHED,
        Signal.CPU_THROTTLED,
        Signal.LOOP_LAG_MS,
        Signal.POOL_WAITING,
    }
)


class SignalReader:
    def __init__(
        self,
        meter: TrafficMeter,
        jobs: JobBoard,
        crawls: CrawlBoard,
        *,
        memory_limit_mb: Callable[[], float | None],
        rebuilding_s: Callable[[], float],
        facts: MinuteFacts,
        restarts: Callable[[float], int],
        ai_failures: Callable[[], int],
        crawling_since: Callable[[], float | None],
        clock: Callable[[], float] = time.time,
    ) -> None:
        """`crawling_since`는 수집을 켠 때. 꺼 두었거나 멈췄으면 None."""
        self._meter = meter
        self._jobs = jobs
        self._crawls = crawls
        self._memory_limit_mb = memory_limit_mb
        self._rebuilding_s = rebuilding_s
        self._facts = facts
        self._restarts = restarts
        self._ai_failures = ai_failures
        self._crawling_since = crawling_since
        self._clock = clock
        self._began = clock()

    def read(self) -> dict[Signal, float | None]:
        now = self._clock()
        wide, short = self._meter.recent(WINDOW_S), self._meter.recent(SHORT_S)
        enough = wide.requests >= ENOUGH_REQUESTS
        shed = wide.server.counter(Counter.SHED) + wide.server.counter(Counter.SHED_BY_UVICORN)
        return {
            Signal.ERROR_SHARE: SERIES["error_share"](wide) if enough else None,
            Signal.P95_MS: wide.timings.percentile(0.95) if enough else None,
            Signal.SHED: shed,
            Signal.RSS_SHARE: self._rss_share(short),
            Signal.CPU_THROTTLED: SERIES["cpu_throttled"](wide),
            Signal.LOOP_LAG_MS: short.server.peak(Gauge.LOOP_LAG_MS),
            Signal.POOL_WAITING: short.server.peak(Gauge.THREADS_WAITING),
            Signal.DISK_FREE: short.server.mean(Gauge.DISK_FREE),
            Signal.WAL_MB: short.server.peak(Gauge.WAL_MB),
            Signal.RESTARTS: float(self._restarts(now - 3600)),
            Signal.CRAWLER_STALE: self._crawler_stale(now),
            Signal.JOB_FAILURES: float(self._jobs.worst_streak()),
            Signal.AI_CAP_SHARE: self._facts.ai_share,
            Signal.AI_FAILURES: float(self._ai_failures()),
            Signal.BUDGET_LEFT: self._facts.budget_left,
            Signal.REBUILD_S: self._rebuilding_s(),
        }

    def unsettled(self) -> frozenset[Signal]:
        """켠 뒤 5분 동안은 메모리에 쌓인 것이 모자란다."""
        return WINDOWED if self._clock() - self._began < WINDOW_S else frozenset()

    def _rss_share(self, short: Traffic) -> float | None:
        limit = self._memory_limit_mb()
        return short.memory_mb / limit if limit and short.memory_mb else None

    def _crawler_stale(self, now: float) -> float | None:
        """마지막으로 학교 서버가 답한 뒤로 지난 분. 밤에는 묻지 않으므로 보지 않는다."""
        local, started = datetime.fromtimestamp(now, KST), self._crawling_since()
        if started is None or not OPENS <= local.hour < CLOSES:
            return None
        opened = local.replace(hour=OPENS, minute=0, second=0, microsecond=0)
        since = max(self._crawls.last_success() or self._began, opened.timestamp(), started)
        return (now - since) / 60
