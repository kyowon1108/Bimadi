"""DB를 읽어야 아는 값. 1분에 한 번만 새로 읽고 그사이에는 들고 있는 것을 쓴다."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


class MinuteFacts:
    def __init__(self, slo: Callable[[], dict[str, Any]], ai_share: Callable[[], float]) -> None:
        self._read_slo = slo
        self._read_ai_share = ai_share
        self.slo: dict[str, Any] | None = None
        self.ai_share: float | None = None

    def refresh(self) -> None:
        self.slo = self._read_slo()
        self.ai_share = self._read_ai_share()

    @property
    def budget_left(self) -> float | None:
        return self.slo["budget_left"] if self.slo else None
