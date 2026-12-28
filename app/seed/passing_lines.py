"""답마다 그날까지만 보일 글. 내용은 `passing_lines.json`에 있고, 답의 글과 똑같이 적는다.

글 대신 `from`이 있는 묶음은 다음 학기의 공고가 나오면 스스로 다시 쓰는 줄이다. `from`은 날짜를
찾는 상황과 단계이고, 지금의 글도 같은 줄(`lines`)에 `term`, `starts`를 넣어 만든다.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from app.domain.next_date import NextDate
from app.domain.passing_lines import PassingLine, Refill
from app.domain.periods import When
from app.domain.term import Term
from app.seed.guide import journeys


@cache
def passing_lines() -> dict[str, tuple[PassingLine, ...]]:
    raw = json.loads(Path(__file__).with_name("passing_lines.json").read_text(encoding="utf-8"))
    return {
        key: tuple(line for day, items in days.items() for x in items for line in _lines(day, x))
        for key, days in raw.items()
    }


def _lines(until: str, item: str | dict[str, Any]) -> Iterator[PassingLine]:
    if isinstance(item, str):
        yield PassingLine(until, item)
        return
    year, half = item["term"].split("-")
    term, rule = Term(int(year), int(half)), _rule_of(item["from"])
    now = NextDate(term, date.fromisoformat(item["starts"]), date.fromisoformat(until))
    for line in item["lines"]:
        yield PassingLine(until, now.write(line), Refill(rule, term, line))
    if link := item.get("link"):
        yield PassingLine(until, link, Refill(rule, term), is_link=True)


def _rule_of(place: str) -> When:
    """`leave/return/복학 신청`의 단계나, 단계를 적지 않은 `leave/other`의 대표 날짜."""
    theme, name, *step = place.split("/")
    journey = journeys().get(f"{theme}/{name}")
    assert journey is not None, place
    when = next(s.when for s in journey.steps if s.title == step[0]) if step else journey.when
    assert when is not None, place
    return when
