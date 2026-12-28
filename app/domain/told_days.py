"""답의 글에 적힌 때. 그때가 지나면 틀린 말이 되는 문장을 찾는다."""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date

from app.domain.emphasis import sentences

# 해가 적힌 날, 달, 해가 없는 날. 해가 없으면 같은 문장에서 앞에 적힌 해를 잇는다
_DAY = re.compile(
    r"(?<![\d.])(?:(?P<year>20\d{2})\s*(?:년|\.|-)\s*)?"
    r"(?P<month>1[0-2]|0?[1-9])\s*(?:월|\.|-)\s*"
    r"(?:(?P<day>3[01]|[12]\d|0?[1-9])(?!\d)\s*일?|(?P<part>초|중순|말|중|하순)?(?=[^\d]|$))"
)
_UNTIL = re.compile(
    r"\.?\s*(?:\([월화수목금토일]\))?\s*[~∼-]\s*(?P<day>3[01]|[12]\d|0?[1-9])(?=일|\.)"
)
_PLANNED = re.compile(r"예정(?=이|입|되|돼|일(?!\s*(?:이|을|인))|$|\s*\))|잡혀\s*있")
# 그날부터 달라진 규칙이나 규정의 판이다. 지나도 틀린 말이 되지 않는다
_FROM_THEN_ON = re.compile(
    r"^\W*(?:일|자)?\W*(?:부터|이후|이전|개정|시행|신설|제정|적용|기준|현재)"
)
# 이런 말이 없으면 `공지 기준`, `준공된`처럼 때를 밝힌 것뿐이다
_CLOSES = re.compile(r"기한|마감|기간|까지|제출|접수")
_LAST_DAY = {"초": 10, "중순": 20}
_SSANG_SIOT = 20  # 받침 ㅆ. `받았`, `올라왔`, `했`


@dataclass(frozen=True, slots=True)
class ToldDay:
    """한 문장이 말하는 마지막 날."""

    text: str
    day: date
    is_planned: bool


def _says_past(text: str) -> bool:
    """이미 지난 일로 적었다. `있다`, `하겠다`, `놓쳤으면`의 받침은 지난 때를 말하지 않는다."""
    return any(
        "가" <= c <= "힣"
        and (ord(c) - 0xAC00) % 28 == _SSANG_SIOT
        and c not in "있겠"
        and not text.startswith(("으면", "다면"), at)
        for at, c in enumerate(text, start=1)
    )


def _days_in(text: str, *, is_planned: bool) -> Iterator[date]:
    year = 0
    last_month = 0
    for found in _DAY.finditer(text):
        month = int(found["month"])
        if found["year"]:
            year = int(found["year"])
        elif not year or not found["day"]:
            continue
        elif month < last_month:  # `2026.12.22.~1.14.`
            year += 1
        last_month = month
        end = calendar.monthrange(year, month)[1]
        until = _UNTIL.match(text, found.end()) if found["day"] else None
        after = text[(until or found).end() :]
        if _FROM_THEN_ON.match(after) or (not is_planned and _says_past(after)):
            continue
        day = int((until or found)["day"]) if found["day"] else _LAST_DAY.get(found["part"], end)
        if day <= end:
            yield date(year, month, day)


def told_days(lines: Iterable[str]) -> list[ToldDay]:
    """지나면 틀린 말이 되는 문장들. 지난 일로 적은 날은 지나도 맞는 말이라 뺀다."""
    out = []
    for line in lines:
        for text in sentences(line):
            is_planned = _PLANNED.search(text) is not None
            if not is_planned and not _CLOSES.search(text):
                continue
            if last := max(_days_in(text, is_planned=is_planned), default=None):
                out.append(ToldDay(text, last, is_planned))
    return out
