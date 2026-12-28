"""알림 규칙을 5초마다 견주고, 켜지고 꺼진 때를 남긴다."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Collection
from typing import Any

from app.domain.alerts import RULES, AlertStatus, AlertTracker, Signal
from app.ports.ops import OpsEvent, OpsRepository

FIRING, RESOLVED = "firing", "resolved"
LOG_SIZE = 50
MAX_UNSAVED = 200
TITLES = {rule.name: rule.title for rule in RULES}
KEEP_S = 14 * 24 * 3600


class AlertWatch:
    def __init__(
        self,
        repo: OpsRepository,
        read: Callable[[], dict[Signal, float | None]],
        *,
        unsettled: Callable[[], Collection[Signal]] = frozenset,
        tell: Callable[[str, str, bool], None] = lambda *_: None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """`unsettled`는 켠 지 얼마 안 돼 믿을 수 없는 값. 울리던 것을 이 값으로 끄지 않는다."""
        self._repo = repo
        self._read = read
        self._unsettled = unsettled
        self._tell = tell
        self._unsaved: list[OpsEvent] = []
        self._clock = clock
        self._lock = threading.Lock()
        self._tracker = AlertTracker(RULES, self._still_firing())

    def _still_firing(self) -> dict[str, float]:
        """끄기 전에 울리던 것. 규칙마다 마지막 기록을 본다."""
        latest: dict[str, OpsEvent] = {}
        try:
            events = self._repo.events((FIRING, RESOLVED), since=self._clock() - KEEP_S)
        except Exception as error:  # 기록을 못 읽어도 서버는 켜진다
            print(f"[alert] 지난 기록을 읽지 못했다: {type(error).__name__}", flush=True)
            return {}
        for event in events:
            latest.setdefault(event.name, event)
        return {name: e.at for name, e in latest.items() if e.kind == FIRING}

    def step(self) -> None:
        values, now = self._read(), self._clock()
        with self._lock:
            changes = self._tracker.evaluate(now, values, keep=self._unsettled())
        for change in changes:
            kind = FIRING if change.firing else RESOLVED
            self._unsaved.append(OpsEvent(change.at, kind, change.name, change.value))
            print(f"[alert] {change.name} {kind}", flush=True)
            self._tell(change.name, TITLES[change.name], change.firing)
        self._save()

    def _save(self) -> None:
        """적지 못한 것은 들고 있다가 다음에 다시 적는다. 화면의 상태는 이미 바뀌어 있다."""
        del self._unsaved[:-MAX_UNSAVED]
        while self._unsaved:
            self._repo.add_event(self._unsaved[0])
            del self._unsaved[0]

    def view(self) -> list[dict[str, Any]]:
        """울리는 것, 기다리는 것, 나머지 차례."""
        order = [AlertStatus.FIRING, AlertStatus.PENDING, AlertStatus.OK, AlertStatus.NO_DATA]
        with self._lock:
            states = [
                {
                    "name": s.rule.name,
                    "title": s.rule.title,
                    "signal": s.rule.signal,
                    "expr": s.rule.expr,
                    "threshold": s.rule.threshold,
                    "warn_at": s.rule.warn_at,
                    "for_s": s.rule.for_s,
                    "severity": s.rule.severity,
                    "status": s.status,
                    "level": s.rule.level(s.value),
                    "since": s.since or None,
                    "value": s.value,
                }
                for s in self._tracker.states
            ]
        return sorted(states, key=lambda s: order.index(AlertStatus(s["status"])))

    def log(self) -> list[dict[str, Any]]:
        since = self._clock() - KEEP_S
        return [
            {"at": e.at, "title": TITLES.get(e.name, e.name), "kind": e.kind, "value": e.value}
            for e in self._repo.events((FIRING, RESOLVED), since=since, limit=LOG_SIZE)
        ]
