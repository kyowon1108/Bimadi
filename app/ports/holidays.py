"""공휴일을 알려 주는 곳의 모양."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from app.domain.holiday import Holiday


class HolidayCalendar(Protocol):
    def between(self, first: date, last: date) -> list[Holiday]:
        """두 날을 넣어 그 사이의 공휴일. 날짜 순서다."""
        ...
