"""서버가 켜지고 꺼진 때. 그래프의 세로선과 uptime, 재시작 횟수가 여기서 나온다."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from app.ports.ops import OpsEvent, OpsRepository

START, STOP = "start", "stop"
DAY_S = 24 * 3600
KEEP_S = 14 * DAY_S


class Lifetimes:
    def __init__(
        self, repo: OpsRepository, build: str, *, clock: Callable[[], float] = time.time
    ) -> None:
        self._repo = repo
        self._build = build
        self._clock = clock
        self.started_at = clock()
        self._starts: list[float] = []

    def started(self) -> None:
        self.started_at = self._clock()
        self._repo.forget_events(self.started_at - KEEP_S)
        self._repo.add_event(OpsEvent(self.started_at, START, self._build))
        # 켜져 있는 동안에는 늘지 않는다. 한 번만 읽는다
        self._starts = [e.at for e in self._repo.events((START,), since=self.started_at - DAY_S)]

    def stopped(self) -> None:
        self._repo.add_event(OpsEvent(self._clock(), STOP, self._build))

    def starts_since(self, since: float) -> int:
        """지난 하루 안에서만 안다."""
        return sum(at >= since for at in self._starts)

    def marks(self, start: float, end: float) -> list[dict[str, Any]]:
        """커밋이 바뀌었으면 배포, 그대로면 재시작. 끄지 않고 다시 켜졌으면 비정상 종료다."""
        events = list(reversed(self._repo.events((START, STOP), since=0, limit=1000)))
        found, build, running = [], None, False
        for event in events:
            if event.kind == STOP:
                running = False
                continue
            kind = "deploy" if event.name != build else "crash" if running else "restart"
            if start <= event.at <= end:
                found.append({"at": event.at, "kind": kind, "build": event.name})
            build, running = event.name, True
        return found
