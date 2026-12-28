"""서버를 재는 것(probe)의 모양 (Ports). 5초마다 한 번 읽힌다."""

from __future__ import annotations

from typing import Protocol

from app.domain.metrics import Reading


class Probe(Protocol):
    def read(self) -> Reading:
        """지난번에 읽은 뒤로 늘어난 것과 지금 값. 읽으면 비운다."""
        ...
