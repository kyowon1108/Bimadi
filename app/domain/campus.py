"""학식, 학사일정, 교내 시설 예약 허브 도메인 모델."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

_TIME_RANGE = re.compile(r"(\d{1,2}):(\d{2})\s*[~-]\s*(\d{1,2}):(\d{2})")


@dataclass(frozen=True, slots=True)
class MealCorner:
    """학식 한 코너의 메뉴, 가격, 운영시간."""

    name: str
    price: str
    operating_time: str
    items: tuple[str, ...]

    def status_at(self, now: datetime, target_date: str) -> str:
        today_str = now.strftime("%Y-%m-%d")
        if target_date != today_str:
            return "scheduled" if target_date > today_str else "ended"
        match = _TIME_RANGE.search(self.operating_time)
        if not match:
            return "scheduled"
        start_m = int(match.group(1)) * 60 + int(match.group(2))
        end_m = int(match.group(3)) * 60 + int(match.group(4))
        cur_m = now.hour * 60 + now.minute
        if cur_m < start_m:
            return "upcoming"
        if start_m <= cur_m <= end_m:
            return "open"
        return "ended"

    def to_dict(self, now: datetime, target_date: str) -> dict[str, object]:
        return {
            "name": self.name,
            "price": self.price,
            "operating_time": self.operating_time,
            "items": list(self.items),
            "status": self.status_at(now, target_date),
        }


@dataclass(frozen=True, slots=True)
class DailyCafeteriaMenu:
    """특정 날짜의 함지마루 식단표."""

    date: str  # YYYY-MM-DD
    weekday: str
    corners: tuple[MealCorner, ...] = field(default_factory=tuple)
    note: str = ""
    closed: dict[str, str] = field(default_factory=dict)  # 쉬는 끼니와 까닭

    def to_dict(self, now: datetime) -> dict[str, object]:
        return {
            "date": self.date,
            "weekday": self.weekday,
            "note": self.note,
            "corners": [c.to_dict(now, self.date) for c in self.corners],
            "closed": self.closed,
        }


@dataclass(frozen=True, slots=True)
class AcademicEvent:
    """광운대 공식 학사일정 항목."""

    start: str  # YYYY-MM-DD
    end: str  # YYYY-MM-DD
    title: str

    def to_dict(self) -> dict[str, object]:
        return {
            "start": self.start,
            "end": self.end,
            "title": self.title,
        }


@dataclass(frozen=True, slots=True)
class BookingLink:
    """학교 예약 화면 하나."""

    name: str
    url: str

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "url": self.url}
