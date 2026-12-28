"""때를 타는 줄. 그날까지 그대로 보이고, 지나면 새 공고의 날로 채우거나 답에서 뺀다.

한 줄이 어떻게 보일지는 `lines_on` 한 곳에서만 정한다. 답 전체가 그날로 끝나면 `valid_until`을
쓴다. 그러면 답에 `지난 학기`가 붙고 목록의 뒤로 간다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from app.domain.next_date import NextDate, Unsure
from app.domain.periods import When
from app.domain.questions import Question
from app.domain.term import Term


@dataclass(frozen=True, slots=True)
class Refill:
    """다음 학기의 공고가 나오면 다시 쓰는 법."""

    rule: When
    after: Term  # 지금 글에 적힌 학기
    line: str = ""  # 날짜 자리가 빈 글


@dataclass(frozen=True, slots=True)
class PassingLine:
    """그날까지만 맞는 글. `is_link`면 글이 아니라 단계에 붙은 주소다."""

    until: str
    text: str
    refill: Refill | None = None
    is_link: bool = False

    def is_over(self, today: date) -> bool:
        return self.until < today.isoformat()


@dataclass(frozen=True, slots=True)
class LinesToday:
    """오늘 바꿔 보일 글과 주소. 빈 글자로 바꾸는 것은 빼는 것이다."""

    texts: Mapping[str, str] = field(default_factory=dict)
    links: Mapping[str, str] = field(default_factory=dict)
    filled: tuple[NextDate, ...] = ()
    unsure: tuple[Unsure, ...] = ()


AS_WRITTEN = LinesToday()


def lines_on(
    lines: Iterable[PassingLine],
    today: date,
    find: Callable[[Refill], NextDate | Unsure | None] = lambda _: None,
) -> LinesToday:
    texts: dict[str, str] = {}
    links: dict[str, str] = {}
    filled: dict[NextDate, None] = {}
    unsure: dict[Unsure, None] = {}
    for line in lines:
        found = find(line.refill) if line.refill else None
        if isinstance(found, Unsure):
            unsure[found] = None
        if not line.is_over(today):
            continue
        new = ""
        if isinstance(found, NextDate) and line.refill:
            new = found.url if line.is_link else found.write(line.refill.line)
            filled[found] = None
        (links if line.is_link else texts)[line.text] = new
    return LinesToday(texts, links, tuple(filled), tuple(unsure))


def for_people_to_fix(lines: Iterable[PassingLine], today: date) -> LinesToday:
    """사람이 볼 것만 남긴다. 스스로 채우는 줄과 이미 빠진 줄은 손댈 것이 없다."""
    return LinesToday(
        {x.text: "" for x in lines if not x.is_link and (x.refill or x.is_over(today))}
    )


def _swapped(text: str, texts: Mapping[str, str]) -> str:
    """긴 글이 먼저다. 표의 날짜가 문장 속에도 있어 짧은 것부터 바꾸면 문장이 깨진다."""
    if not any(x in text for x in texts):
        return text
    known = "|".join(re.escape(x) for x in sorted(texts, key=len, reverse=True))
    return re.sub(r" {2,}", " ", re.sub(known, lambda m: texts[m[0]], text)).strip()


def _left(lines: Sequence[str], texts: Mapping[str, str]) -> list[str]:
    return [left for x in lines if (left := _swapped(x, texts))]


def question_on(q: Question, today: LinesToday) -> Question:
    if not today.texts:
        return q
    return replace(
        q,
        answer="\n".join(_left(q.answer.split("\n"), today.texts)),
        conditions=tuple(_left(q.conditions, today.texts)),
        how_to=_swapped(q.how_to, today.texts),
    )


def _row_on(row: Any, texts: Mapping[str, str]) -> Any:
    """표에서는 뺄 글이 든 줄을 통째로 뺀다."""
    if not isinstance(row, list):
        return row
    new = [texts.get(cell, cell) for cell in row]
    return None if any(cell and not left for cell, left in zip(row, new, strict=True)) else new


def shape_on(shape: dict[str, Any], today: LinesToday) -> dict[str, Any]:
    """남는 줄이 없으면 표도 없다."""
    if not today.texts and not today.links:
        return shape
    texts, links = today.texts, today.links
    figure = shape["figure"]
    if figure:
        rows = [new for r in figure["rows"] if (new := _row_on(r, texts)) is not None]
        figure = {**figure, "rows": rows} if rows else None
    return {
        **shape,
        "figure": figure,
        "points": _left(shape["points"], texts),
        "steps": [
            {**s, "text": x, "url": links.get(s["url"], s["url"])}
            for s in shape["steps"]
            if (x := _swapped(s["text"], texts))
        ],
        "warn": _left(shape["warn"], texts),
        "cases": [{**c, "then": x} for c in shape["cases"] if (x := _swapped(c["then"], texts))],
    }
