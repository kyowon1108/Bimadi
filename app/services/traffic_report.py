"""적어 둔 접속과 서버 상태를 대시보드의 시리즈와 표로 모은다."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.slo import SLO_TARGET, SLO_WINDOW_MINUTES, Health
from app.domain.time_series import columns, step_part, total
from app.domain.traffic import BOUNDS_MS, KEEP_MINUTES, Traffic
from app.ports.traffic import TrafficRepository
from app.services.traffic_meter import SLOT_S, SLOTS_A_MINUTE, TrafficMeter

KST = ZoneInfo("Asia/Seoul")
HOUR = 60
MINUTE_S = 60
MAX_POINTS = 180
STEPS_S = (60, 120, 300, 600, 900, 1800, 3600, 7200)
LIVE_S = 900  # 여기까지는 10초 칸으로 본다
MIN_WIDTH_S = 300
TOP_ROUTES = 40
ENOUGH_S = 600.0  # 이보다 짧게 켜져 있던 시간대는 한 시간 값으로 늘려 보지 않는다

RANGES = {"15m": 900, "1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800, "14d": 1209600}


@dataclass(frozen=True, slots=True)
class Window:
    """그래프가 보는 동안. 점은 `step`초마다 하나다."""

    start: int
    step: int
    points: int

    @property
    def end(self) -> int:
        return self.start + self.step * self.points

    @classmethod
    def last(cls, width_s: int, now: float) -> Window:
        return cls.between(int(now) - width_s, int(now), now)

    @classmethod
    def between(cls, start: int, end: int, now: float) -> Window:
        """고른 동안을 180점 안으로 나눈다. 기록이 있는 14일 밖으로는 나가지 않는다."""
        end = min(max(end, start + MIN_WIDTH_S), int(now))
        start = min(max(start, int(now) - KEEP_MINUTES * MINUTE_S), end - MIN_WIDTH_S)
        live = end - start <= LIVE_S and now - start <= LIVE_S + SLOT_S
        steps = (SLOT_S, *STEPS_S) if live else STEPS_S
        step = next((s for s in steps if (end - start) / s <= MAX_POINTS), STEPS_S[-1])
        # 마지막 점에 `end`가 들어간다. 10초 칸은 다 찬 것까지만 본다
        last = end // step - (step == SLOT_S)
        return cls((last - (end - start) // step + 1) * step, step, max((end - start) // step, 1))


class TrafficReport:
    def __init__(
        self,
        repo: TrafficRepository,
        meter: TrafficMeter,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._repo = repo
        self._meter = meter
        self._clock = clock

    def view(self, window: Window) -> dict[str, Any]:
        with self._meter.steady() as (waiting, slots):
            if window.step < MINUTE_S:
                blocks, whole = self._live(window, waiting, slots)
            else:
                blocks = self._blocks(window, waiting)
                whole = total(b for b in blocks if b)
        return {
            "series": columns(blocks, window.step),
            "latency": {
                "bounds": BOUNDS_MS,
                "counts": [_buckets(b, window.step) if b else [] for b in blocks],
            },
            "total": _totals(whole),
            "routes": _routes(whole),
            "pages": sorted(
                ({"name": n, "count": c} for n, c in whole.pages.items()),
                key=lambda p: -int(str(p["count"])),
            )[:TOP_ROUTES],
        }

    def _blocks(self, window: Window, waiting: dict[int, Traffic]) -> list[Traffic | None]:
        first, step = window.start // MINUTE_S, window.step // MINUTE_S
        settled = min([int(self._clock() // MINUTE_S), *waiting])
        found = self._repo.blocks(first, step, window.points, settled=settled)
        for minute, tally in waiting.items():
            start = first + (minute - first) // step * step
            if first <= minute < first + step * window.points:
                found.setdefault(start, Traffic()).add(tally)
        return [found.get(first + i * step) for i in range(window.points)]

    def _live(
        self, window: Window, waiting: dict[int, Traffic], slots: dict[int, Traffic]
    ) -> tuple[list[Traffic | None], Traffic]:
        """10초 칸. 다시 켜기 전이라 칸이 없으면 그 1분의 값으로 그린다."""
        first = window.start // SLOT_S
        minutes = self._blocks(
            Window(window.start // MINUTE_S * MINUTE_S, MINUTE_S, window.points * SLOT_S // 60 + 2),
            waiting,
        )
        began = window.start // MINUTE_S
        blocks: list[Traffic | None] = []
        whole, borrowed = Traffic(), set()
        for slot in range(first, first + window.points):
            block = slots.get(slot)
            minute = slot // SLOTS_A_MINUTE
            if block is None and not any(s // SLOTS_A_MINUTE == minute for s in slots):
                block = minutes[minute - began]
                if block and minute not in borrowed:
                    borrowed.add(minute)
                    whole.add(block)
            elif block:
                whole.add(block)
            blocks.append(block)
        return blocks, whole

    def health(self, minutes: int) -> Health:
        """지난 동안의 좋은 분과 나쁜 분. 아직 안 끝난 분은 보지 않는다."""
        now = int(self._clock() // MINUTE_S)
        with self._meter.steady() as (waiting, _):
            return self._repo.health(now - minutes, min([now, *waiting]) - 1)

    def slo(self) -> dict[str, Any]:
        day, week = self.health(24 * HOUR), self.health(SLO_WINDOW_MINUTES)
        return {
            "target": SLO_TARGET,
            "availability_24h": day.availability,
            "availability_7d": week.availability,
            "bad_minutes": round(week.bad, 1),
            "budget_minutes": round(week.budget_minutes, 1),
            "budget_left": week.budget_left,
        }

    def visitors_today(self) -> int:
        now = datetime.fromtimestamp(self._clock(), KST)
        midnight = int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() // 60)
        with self._meter.steady() as (waiting, _):
            unsaved = sum(t.visitors for m, t in waiting.items() if m >= midnight)
            return self._repo.visitors(midnight) + unsaved

    def week(self) -> list[list[int | None]]:
        """월요일부터 일요일, 0시부터 23시. 한 시간에 온 요청의 평균. 지난 14일을 본다."""
        first = int(self._clock() // MINUTE_S) - KEEP_MINUTES
        sums = [[(0, 0.0)] * 24 for _ in range(7)]
        for hour, (requests, up_s) in self._repo.hours(first).items():
            when = datetime.fromtimestamp(hour * 3600, KST)
            before = sums[when.weekday()][when.hour]
            sums[when.weekday()][when.hour] = (before[0] + requests, before[1] + up_s)
        return [
            [round(n / up_s * 3600) if up_s >= ENOUGH_S else None for n, up_s in row]
            for row in sums
        ]


def _buckets(block: Traffic, step_s: float) -> list[tuple[int, float]]:
    part = step_part(block, step_s)
    return [(bucket, round(n * part, 2)) for bucket, n in block.timings.sparse().items()]


def _totals(whole: Traffic) -> dict[str, Any]:
    return {
        "requests": whole.requests,
        "statuses": whole.statuses,
        "files": whole.files,
        "visitors": whole.visitors,
        "page_views": sum(whole.pages.values()),
        "up_seconds": whole.up_seconds,
        "counters": whole.server.counters,
    }


def _routes(whole: Traffic) -> list[dict[str, Any]]:
    busiest = sorted(whole.routes.items(), key=lambda r: -r[1].count)[:TOP_ROUTES]
    return [
        {
            "route": name,
            "count": t.count,
            "rps": t.count / whole.up_seconds if whole.up_seconds else 0.0,
            "p50": t.timings.percentile(0.50),
            "p95": t.timings.percentile(0.95),
            "p99": t.timings.percentile(0.99),
            "failed": t.failed,
            "refused": t.refused,
        }
        for name, t in busiest
    ]
