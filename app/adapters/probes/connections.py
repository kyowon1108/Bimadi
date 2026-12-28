"""열려 있는 연결 수. uvicorn이 들고 있는 것을 센다."""

from __future__ import annotations

from collections.abc import Sized

from app.domain.metrics import Gauge, Level, Reading


class ConnectionProbe:
    def __init__(self) -> None:
        self._open: Sized | None = None

    def watch(self, connections: Sized) -> None:
        """uvicorn 서버를 만든 쪽(app/server.py)이 이어 준다."""
        self._open = connections

    @property
    def count(self) -> int:
        return len(self._open) if self._open is not None else 0

    def read(self) -> Reading:
        if self._open is None:
            return Reading()
        return Reading(levels={Gauge.CONNECTIONS: Level.of(self.count)})
