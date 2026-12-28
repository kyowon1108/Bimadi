"""대한민국 공휴일. 음력과 대체공휴일은 `holidays`가 법에 맞춰 셈한다. 날짜를 적어 두지 않는다."""

from __future__ import annotations

import re
from datetime import date
from functools import lru_cache

import holidays

from app.domain.holiday import Holiday

# 라이브러리의 이름은 길어 달력 한 칸에 들어가지 않는다. 휴대폰 달력이 쓰는 이름으로 바꾼다
_SHORT = {"신정연휴": "신정", "기독탄신일": "성탄절"}
_BESIDE = re.compile(r"^(설날|추석) (?:전날|다음날)$")
_BESIDE_NAME = {"설날": "설 연휴", "추석": "추석 연휴"}


def _short_name(name: str) -> str:
    if name.endswith("대체 휴일"):
        return "대체휴일"
    if beside := _BESIDE.match(name):
        return _BESIDE_NAME[beside[1]]
    return _SHORT.get(name, name)


def _name_of_day(names: list[str]) -> str:
    """겹친 날은 둘 다 적는다. 칸이 좁아 앞의 것만 보일 수 있으니 명절이 먼저다."""
    short = list(dict.fromkeys(_short_name(name) for name in names))
    return "·".join(sorted(short, key=lambda name: not name.startswith(("설", "추석"))))


@lru_cache(maxsize=8)
def _of_year(year: int) -> tuple[Holiday, ...]:
    found = holidays.country_holidays("KR", years=year, language="ko")
    return tuple(
        Holiday(day, _name_of_day(found[day].split("; ")))
        for day in sorted(found)
        if day.year == year
    )


class KoreanHolidays:
    def between(self, first: date, last: date) -> list[Holiday]:
        return [
            holiday
            for year in range(first.year, last.year + 1)
            for holiday in _of_year(year)
            if first <= holiday.day <= last
        ]
