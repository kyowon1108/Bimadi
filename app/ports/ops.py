"""서버가 켜진 때와 알림의 기록, 다시 켜도 이어 볼 값을 두는 곳의 모양 (Ports)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class OpsEvent:
    at: float
    kind: str  # start, stop, firing, resolved
    name: str  # 켜진 때는 커밋, 알림은 규칙의 이름
    value: float | None = None


class OpsRepository(ABC):
    @abstractmethod
    def add_event(self, event: OpsEvent) -> None:
        raise NotImplementedError

    @abstractmethod
    def events(self, kinds: tuple[str, ...], *, since: float, limit: int = 200) -> list[OpsEvent]:
        """최근 것부터."""
        raise NotImplementedError

    @abstractmethod
    def forget_events(self, before: float) -> None:
        raise NotImplementedError

    @abstractmethod
    def load_state(self, name: str) -> dict[str, Any] | None:
        raise NotImplementedError

    @abstractmethod
    def save_states(self, states: dict[str, dict[str, Any]]) -> None:
        raise NotImplementedError
