"""5초마다 재는 것을 모두 읽어 칸에 담고, 알림 규칙을 견준다."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from app.domain.metrics import Reading
from app.ports.probe import Probe
from app.services.monitor.alert_watch import AlertWatch
from app.services.monitor.error_log import ErrorLog
from app.services.monitor.minute_facts import MinuteFacts
from app.services.monitor.state_keeper import StateKeeper
from app.services.traffic_meter import TrafficMeter

EVERY_S = 5.0  # 10초 칸마다 적어도 한 번은 읽는다


class Monitor:
    def __init__(
        self,
        meter: TrafficMeter,
        probes: Sequence[Probe],
        errors: ErrorLog,
        facts: MinuteFacts,
        alerts: AlertWatch,
        keeper: StateKeeper,
    ) -> None:
        self._meter = meter
        self._probes = probes
        self._errors = errors
        self._facts = facts
        self._alerts = alerts
        self._keeper = keeper

    def step(self) -> None:
        """하나가 실패해도 나머지를 한다. DB에 못 적는 동안에도 알림은 돌아야 한다."""
        self._read_probes()
        self._run(self._save_minutes, self._alerts.step)

    def close(self) -> None:
        self._read_probes()
        self._run(self._meter.close, self._keeper.save)

    def _save_minutes(self) -> None:
        wrote = self._meter.step()
        steps = []
        if wrote or self._facts.slo is None:
            steps.append(self._facts.refresh)
        if wrote:
            steps.append(self._keeper.save)
        self._run(*steps)

    @staticmethod
    def _run(*steps: Callable[[], object]) -> None:
        """모두 해 보고, 처음 난 예외를 끝에 낸다. 그래야 작업 표에 실패로 남는다."""
        first: Exception | None = None
        for step in steps:
            try:
                step()
            except Exception as error:
                first = first or error
        if first is not None:
            raise first

    def _read_probes(self) -> None:
        """하나를 못 재도 나머지는 잰다."""
        whole = Reading()
        for probe in self._probes:
            try:
                whole.add(probe.read())
            except Exception as error:
                self._errors.record(error, f"probe:{type(probe).__name__}")
        self._meter.absorb(whole)
