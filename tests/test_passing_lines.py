"""그날이 지나면 답에서 그 줄만 빠지고, 나머지는 그대로 남는다."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.question_repository import SqliteQuestionRepository
from app.adapters.question_source import FAQ, LINKS
from app.domain.passing_lines import LinesToday, lines_on, question_on, shape_on
from app.domain.questions import Question, split_answer
from app.seed.checked_answers import checked_answers, with_added, with_checked
from app.seed.guide import _read, shape_of
from app.seed.passing_lines import passing_lines

LINES = [
    (key, line.until, line.text)
    for key, lines in passing_lines().items()
    for line in lines
    if not line.is_link
]
SHOWN_IN_SHAPE = ("short", "figure", "points", "steps", "warn", "cases")


def _question(key: str) -> Question:
    blank = Question(key, "기타", ("질문?",), "", (), "", "", "", (), "", True, "2026-11-07")
    return next(q for q in with_added(with_checked([blank])) if q.id == key)


def _said(key: str, day: date) -> tuple[Question, str]:
    """그날의 답과 화면에 나오는 모든 글."""
    q = _question(key)
    today = lines_on(passing_lines()[key], day)
    left, shape = question_on(q, today), shape_of(key, q.fingerprint)
    assert shape is not None, key
    kept = shape_on(shape, today)
    texts = [left.answer, *left.conditions, left.how_to]
    return left, json.dumps([texts, [kept[k] for k in SHOWN_IN_SHAPE]], ensure_ascii=False)


@pytest.mark.parametrize(("key", "day", "text"), LINES)
def test_a_line_is_shown_through_its_last_day_and_then_leaves(
    key: str, day: str, text: str
) -> None:
    """답을 고치고 이 목록을 잊으면 지난 날짜가 조용히 남는다."""
    last = date.fromisoformat(day)
    assert text in _said(key, last)[1]
    assert text not in _said(key, last + timedelta(days=1))[1]


@pytest.mark.parametrize("key", passing_lines())
def test_what_is_left_is_still_a_whole_answer(key: str) -> None:
    q = _question(key)
    left, _ = _said(key, date(2030, 1, 1))
    assert split_answer(left.answer)[0] == split_answer(q.answer)[0]  # 결론은 때를 타지 않는다
    before = {*q.answer.split("\n"), *q.conditions, q.how_to}
    for text in {*left.answer.split("\n"), *left.conditions, left.how_to} - before:
        assert re.search(r"다\.$", text), text  # 줄 가운데를 뺀 뒤에도 문장으로 끝난다
    shape = shape_of(key, q.fingerprint)
    assert shape is not None
    kept = shape_on(shape, lines_on(passing_lines()[key], date(2030, 1, 1)))
    assert kept["short"] == shape["short"] and kept["steps"]


@pytest.mark.parametrize(("key", "day", "text"), LINES)
def test_the_last_day_is_written_in_the_line(key: str, day: str, text: str) -> None:
    last = date.fromisoformat(day)
    found = re.search(rf"(?<!\d){last.day}(?:일|\.|\))", text)
    assert found and re.search(rf"(?<!\d){last.month}(?:월|\.)", text)


def test_only_answers_we_checked_have_passing_lines() -> None:
    """받아 오는 답은 글이 바뀔 수 있어 똑같이 적어 둘 수 없다."""
    assert set(passing_lines()) <= set(checked_answers())


def test_a_long_line_goes_before_the_date_inside_it() -> None:
    gone = LinesToday({"2월 15일~26일": "", "등록기간은 2월 15일~26일입니다.": ""})
    shape = {"figure": None, "points": ["등록기간은 2월 15일~26일입니다. 남는 말이에요."]}
    shape |= {"steps": [], "warn": [], "cases": []}
    assert shape_on(shape, gone)["points"] == ["남는 말이에요."]


@pytest.fixture
def show(client: TestClient) -> Callable[[str, date], dict]:
    key = "library-reading-room-hours"
    raw = {
        "id": key,
        "category": "도서관",
        "questions": ["열람실 24시간임?"],
        "answer": "원래 답입니다.",
        "sources": [{"title": "학칙", "url": "https://www.kw.ac.kr/ko/life/bachelor_info08.jsp"}],
        "last_verified": "2026-11-07",
    }
    files = {FAQ: json.dumps({"entries": [raw]}).encode(), LINKS: b'{"links": {}}'}
    container = client.app.state.container
    SqliteQuestionRepository(container.db).replace(1, files)
    book = container.questions

    def on(question_id: str, day: date) -> dict:
        at = datetime(day.year, day.month, day.day, 9, tzinfo=ZoneInfo("Asia/Seoul"))
        book._now = lambda: at.timestamp()
        return client.get(f"/api/v1/questions/{question_id}").json()

    return on


def test_the_page_drops_the_line_by_itself(show: Callable[[str, date], dict]) -> None:
    """서버를 다시 켜지 않아도 날이 바뀌면 빠지고, 답에는 `지난 학기`가 붙지 않는다."""
    key = "library-reading-room-hours"
    before, after = show(key, date(2027, 3, 1)), show(key, date(2027, 3, 2))
    assert "2026년 12월 22일" in json.dumps(before, ensure_ascii=False)
    assert "2026년 12월 22일" not in json.dumps(after, ensure_ascii=False)
    assert (before["past"], after["past"]) == (False, False)
    assert before["shape"]["warn"] and after["shape"]["warn"] == []
    assert after["shape"]["short"] == before["shape"]["short"]
    assert len(before["paragraphs"]) == len(after["paragraphs"]) + 1


def test_finished_events_are_hidden_from_the_guide() -> None:
    gone = {k for k, a in checked_answers().items() if a.get("hidden")}
    assert {"campus-court-schedule-nov-2026", "season-winter-exchange-2026"} <= gone
    linked = json.dumps(_read("journeys.json"))
    assert [k for k in gone if f'"{k}"' in linked] == []
