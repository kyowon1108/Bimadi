"""달력에 적는 공휴일 하루."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class Holiday:
    day: date
    name: str

    def to_dict(self) -> dict[str, str]:
        return {"date": self.day.isoformat(), "name": self.name}
