"""관리자 대시보드 한 화면에 들어갈 것을 모은다. 재거나 셈하지 않고 받아 담기만 한다."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.adapters.db.backlog_repository import SqliteBacklog
from app.adapters.db.usage_repository import SqliteUsage
from app.adapters.probes.ai import AiProbe
from app.adapters.probes.cgroup import Cgroup
from app.adapters.probes.storage import StorageProbe
from app.domain.time_series import SERIES
from app.services.board_watch import BoardWatch
from app.services.monitor.alert_watch import AlertWatch
from app.services.monitor.crawl_status import CrawlStatus
from app.services.monitor.error_log import ErrorLog
from app.services.monitor.job_board import JobBoard
from app.services.monitor.lifetimes import Lifetimes
from app.services.monitor.log_tail import LogTail
from app.services.monitor.minute_facts import MinuteFacts
from app.services.traffic_meter import TrafficMeter
from app.services.traffic_report import TrafficReport, Window

KST = ZoneInfo("Asia/Seoul")
NOW_S = 60.0
FIVE_MINUTES_S = 300.0
AI_DAYS = 7


@dataclass(frozen=True, slots=True)
class Capacity:
    """넘지 않게 정해 둔 것들. 그래프의 한도선이 된다."""

    in_flight: int
    connections: int
    hard_connections: int
    threads: int


@dataclass(frozen=True, slots=True)
class Build:
    sha: str
    environment: str
    model: str


class Dashboard:
    def __init__(
        self,
        *,
        build: Build,
        capacity: Capacity,
        meter: TrafficMeter,
        report: TrafficReport,
        facts: MinuteFacts,
        lifetimes: Lifetimes,
        alerts: AlertWatch,
        errors: ErrorLog,
        logs: LogTail,
        jobs: JobBoard,
        crawls: CrawlStatus,
        boards: BoardWatch,
        ai: AiProbe,
        ai_calls: Callable[[], dict[str, int]],
        ai_cap: Callable[[], int],
        backlog: SqliteBacklog,
        usage: SqliteUsage,
        cgroup: Cgroup,
        storage: StorageProbe,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._build = build
        self._capacity = capacity
        self._meter = meter
        self._report = report
        self._facts = facts
        self._lifetimes = lifetimes
        self._alerts = alerts
        self._errors = errors
        self._logs = logs
        self._jobs = jobs
        self._crawls = crawls
        self._boards = boards
        self._ai = ai
        self._ai_calls = ai_calls
        self._ai_cap = ai_cap
        self._backlog = backlog
        self._usage = usage
        self._cgroup = cgroup
        self._storage = storage
        self._clock = clock

    def view(self, window: Window) -> dict[str, Any]:
        now = self._clock()
        if self._facts.slo is None:  # 켜자마자 열었다
            self._facts.refresh()
        return {
            "now": now,
            "window": {
                "start": window.start,
                "end": window.end,
                "step": window.step,
                "points": window.points,
            },
            "build": {
                "sha": self._build.sha,
                "environment": self._build.environment,
                "started_at": self._lifetimes.started_at,
                "starts_24h": self._lifetimes.starts_since(now - 86400),
            },
            "capacity": self._limits(),
            "slo": self._facts.slo,
            "current": self._current(),
            "alerts": self._alerts.view(),
            "alert_log": self._alerts.log(),
            "marks": self._lifetimes.marks(window.start, window.end),
            "traffic": self._report.view(window),
            "visitors_today": self._report.visitors_today(),
            "week": self._report.week(),
            "errors": self._errors.recent(),
            "logs": self._logs.recent(),
            "jobs": self._jobs.view(),
            "crawler": self._crawls.view(),
            "board_troubles": self._boards.view(),
            "ai": self._ai_view(),
            "usage": self._usage.counts(self._midnight()),
        }

    def _midnight(self) -> str:
        today = datetime.fromtimestamp(self._clock(), KST).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return today.astimezone(UTC).isoformat(timespec="seconds")

    def _current(self) -> dict[str, float | None]:
        """방금 1분의 값. 시리즈와 같은 식으로 셈한다."""
        recent = self._meter.recent(NOW_S)
        names = ("rps", "rps_2xx", "in_flight", "connections", "cpu_cores", "cpu_throttled")
        more = ("rss_mb", "loop_lag_max", "pool_busy", "pool_waiting", "fds", "os_threads")
        disk = ("db_mb", "wal_mb", "disk_free")
        five = self._meter.recent(FIVE_MINUTES_S)
        return {
            **{name: SERIES[name](recent) for name in (*names, *more, *disk)},
            **{f"{name}_5m": SERIES[name](five) for name in ("p95", "error_share")},
        }

    def _limits(self) -> dict[str, Any]:
        disk = self._storage.disk()
        return {
            "in_flight": self._capacity.in_flight,
            "connections": self._capacity.connections,
            "hard_connections": self._capacity.hard_connections,
            "threads": self._capacity.threads,
            "memory_mb": self._cgroup.memory_limit_mb(),
            "cpu_cores": self._cgroup.cpu_limit_cores(),
            "host_cores": os.cpu_count(),
            "disk_free_bytes": disk[0] if disk else None,
            "disk_total_bytes": disk[1] if disk else None,
        }

    def _ai_view(self) -> dict[str, Any]:
        used, calls = self._ai.by_day(), self._ai_calls()
        today = datetime.fromtimestamp(self._clock(), KST).date()
        days = [(today - timedelta(days=ago)).isoformat() for ago in reversed(range(AI_DAYS))]
        nothing = {"ok": 0, "failed": 0, "input": 0, "output": 0, "cost_usd": 0.0}
        return {
            "model": self._build.model,
            "cap": self._ai_cap(),
            "last_error": self._ai.last_error,
            "waiting_for_page": self._backlog.waiting_for_page(),
            "waiting_for_ai": self._backlog.waiting_for_ai(),
            "days": [
                {"day": day, "calls": calls.get(day, 0), **used.get(day, nothing)} for day in days
            ],
        }
