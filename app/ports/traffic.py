"""접속 기록을 적고 읽는 곳의 모양 (Ports)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping

from app.domain.slo import Health
from app.domain.traffic import Traffic


class TrafficRepository(ABC):
    @abstractmethod
    def save(self, minutes: Mapping[int, Traffic], *, forget_before: int) -> None:
        """분마다 한 줄. 이미 있는 분이면 더한다. `forget_before`보다 앞선 줄은 지운다."""
        raise NotImplementedError

    @abstractmethod
    def blocks(self, first: int, step: int, count: int, *, settled: int) -> dict[int, Traffic]:
        """`first`분부터 `step`분씩 `count`묶음. 묶음이 시작하는 분이 열쇠다. 기록이 없으면 빠진다.

        `settled`분보다 앞은 더 바뀌지 않는다. 들고 있다가 다시 쓴다.
        """
        raise NotImplementedError

    @abstractmethod
    def health(self, first: int, last: int) -> Health:
        """`first`분부터 `last`분까지 좋은 분과 나쁜 분."""
        raise NotImplementedError

    @abstractmethod
    def hours(self, first: int) -> dict[int, tuple[int, float]]:
        """한 시간마다 (요청 수, 켜져 있던 초). `first`분부터."""
        raise NotImplementedError

    @abstractmethod
    def visitors(self, first: int) -> int:
        """`first`분부터 센 방문자."""
        raise NotImplementedError
