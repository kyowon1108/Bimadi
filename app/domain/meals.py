"""학생식당 식단표 읽기. 메뉴 자리에 적힌 알림을 가려내고, 끼니마다 왜 쉬는지 챙긴다."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date

from app.domain.campus import DailyCafeteriaMenu, MealCorner

# 메뉴 자리에 적힌 알림. `재료 소진 시 조기 종료`나 `방학특선 돈가스`는 메뉴다
_CLOSED_LINE = re.compile(
    r"(?:급식|학식|식당|운영)\S{0,2}\s*종료(?:되었습니다|됩니다|합니다)?$"
    r"|(?:휴무|휴점|미운영|방학)(?:입니다)?$|쉽니다$|운영하지\s*않|운영\s*안\s*함"
)
# 알림이 여러 줄로 나뉠 때 앞줄에 오는 말. 음식 이름이 있으면 메뉴다
_NOTICE_WORDS = re.compile(r"[\s\d년도월일학기중간부터까지동하계여름겨울방시험기간및.,~()-]*")
TERM_OVER = re.compile(r"종료|방학")
_HALL = re.compile(r"^함지마루\s*")
_START = re.compile(r"(\d{1,2}):(\d{2})")


def closed_line(corner: MealCorner) -> str:
    """메뉴 자리에 적힌 `2026년도 2학기 급식 종료` 같은 알림. 메뉴면 빈 글자."""
    text = " ".join(corner.items).strip(" ★※*.!")
    before = corner.items[:-1]
    if not _CLOSED_LINE.search(text) or not all(_NOTICE_WORDS.fullmatch(x) for x in before):
        return ""
    return text


def meal_name(raw: str) -> str:
    """`함지마루천원의 아침` → `천원의 아침밥`. 식당 이름은 화면 위에 한 번만 나온다."""
    name = _HALL.sub("", raw).strip() or raw
    return "천원의 아침밥" if name.replace(" ", "") == "천원의아침" else name


def open_day(day: DailyCafeteriaMenu) -> DailyCafeteriaMenu:
    """알림은 메뉴에서 빼 끼니마다 적고, 하루 종일 쉬면 그 까닭을 날짜에도 붙인다."""
    corners = [replace(c, name=meal_name(c.name)) for c in day.corners]
    closed = {c.name: why for c in corners if (why := closed_line(c))}
    menu = tuple(c for c in corners if c.name not in closed)
    common = Counter(closed.values()).most_common(1)
    note = common[0][0] if common and not menu else day.note
    return replace(day, corners=menu, note=note, closed=closed)


def next_term_after(day: date) -> date:
    starts = [date(y, m, 1) for y in (day.year, day.year + 1) for m in (3, 9)]
    return min(d for d in starts if d > day)


@dataclass(frozen=True, slots=True)
class MealRow:
    """식단표의 줄 하나."""

    name: str
    price: str
    time: str

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "price": self.price, "time": self.time}

    @property
    def starts_at(self) -> int:
        found = _START.search(self.time)
        return int(found[1]) * 60 + int(found[2]) if found else 24 * 60


class MealTable:
    """최근 식단표 여러 장을 이어 읽어, 줄(끼니)과 끝난 끼니를 안다."""

    def __init__(self, days: list[DailyCafeteriaMenu]) -> None:
        self._rows: dict[str, MealRow] = {}
        self._ended: dict[str, tuple[date, str]] = {}
        for raw in sorted(days, key=lambda d: d.date):
            self._read(raw)

    def _read(self, raw: DailyCafeteriaMenu) -> None:
        for corner in raw.corners:
            name = meal_name(corner.name)
            before = self._rows.get(name, MealRow(name, "", ""))
            self._rows[name] = MealRow(
                name, corner.price or before.price, corner.operating_time or before.time
            )
            why = closed_line(corner)
            if not why:
                self._ended.pop(name, None)
            elif TERM_OVER.search(why):
                self._ended[name] = (date.fromisoformat(raw.date), why)

    @property
    def rows(self) -> list[MealRow]:
        return sorted(self._rows.values(), key=lambda r: r.starts_at)

    def why_closed(self, name: str, day: str) -> str:
        """전에 `운영 종료`라고 적힌 끼니는 다음 학기 전까지 이어서 쉰다."""
        since, why = self._ended.get(name, (date.max, ""))
        on = date.fromisoformat(day)
        return why if since <= on and on < next_term_after(since) else ""
