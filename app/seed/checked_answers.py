"""비마디가 지금 자료로 다시 확인한 답. 내용은 `checked_answers.json`에 있다.

KW Campus의 답 가운데 2003~2006년 FAQ나 지난 학년도 표를 따랐거나 "문서에 없다"고 적힌 것이다.
원래 자료가 여기보다 나중에 확인됐으면 원래 자료를 쓴다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

from app.domain.questions import Question, Source

# 원래 자료의 질문은 줄여 쓰는 말투(`언제 함?`)다. 찾을 때만 쓰고 화면에는 공손하게 보인다
_SOFT = tuple(
    (re.compile(blunt + r"\?$"), polite)
    for blunt, polite in (
        (r"(?<=[있없받내타뽑])음", "나요?"),
        (r"(?:함|해)", "하나요?"),
        (r"(?:됨|돼|되)", "되나요?"),
        (r"임", "인가요?"),
        (r"(?<=[있없])어", "나요?"),
    )
)


def _read(name: str) -> Any:
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))


@cache
def checked_answers() -> dict[str, dict[str, Any]]:
    return _read("checked_answers.json")


@cache
def polite_titles() -> dict[str, str]:
    return _read("question_titles.json")


def polite_title(key: str, asked: str) -> str:
    """미리 고쳐 쓴 제목. 새로 들어온 질문은 끝말만 고친다."""
    if key in polite_titles():
        return polite_titles()[key]
    for blunt, polite in _SOFT:
        if blunt.search(asked):
            return blunt.sub(polite, asked)
    return asked


def with_checked(questions: Iterable[Question]) -> list[Question]:
    out = []
    for found in questions:
        q = replace(found, phrasings=(polite_title(found.id, found.title), *found.phrasings))
        mine = checked_answers().get(q.id)
        if mine is None or q.checked_on > mine["checked_on"]:
            out.append(q)
        elif not mine.get("hidden"):  # 무엇을 묻는지는 알지만 답을 모르는 질문은 보이지 않는다
            out.append(_replaced(q, mine))
    return out


def with_added(questions: Iterable[Question]) -> list[Question]:
    """KW Campus에 없는 질문을 더한다. `category`와 `questions`가 있는 답이 그것이다.

    같은 id가 원래 자료에 생기면 더하지 않는다. 아직 받은 자료가 없으면 이것도 보이지 않는다.
    """
    out = list(questions)
    have = {q.id for q in out}
    for key, mine in checked_answers().items():
        if out and key not in have and "questions" in mine:
            asked = (polite_titles()[key], *mine["questions"])
            blank = Question(
                key, mine["category"], asked, "", (), "", "", "", (), "", True, mine["checked_on"]
            )
            out.append(_replaced(blank, mine))
    return out


def _replaced(q: Question, mine: dict[str, Any]) -> Question:
    office = mine.get("office") or {}
    return replace(
        q,
        answer="\n".join([mine["conclusion"], *mine["paragraphs"]]),
        conditions=tuple(mine["conditions"]),
        how_to=mine["how_to"],
        differs=mine["differs"],
        office_name=office.get("name", q.office_name),
        office_phone=office.get("phone", q.office_phone),
        sources=tuple(Source(s["title"], s["url"], s["date"]) for s in mine["sources"]),
        checked_on=mine["checked_on"],
        valid_until=mine["valid_until"],
        sure=True,
    )
