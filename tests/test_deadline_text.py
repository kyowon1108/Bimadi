"""시각을 빠뜨리지 않기: 하루 안에 열고 닫는 신청과 행사는 시작 시각이 보인다."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from app.adapters.ai.grounding import (
    GroundingValidator,
    clock_appears_in_text,
    numbers_come_from,
    quote_appears_in_text,
    to_korean_time,
)
from app.domain.deadline_text import due_text, one_day_window
from app.domain.notice import DeadlineKind, DeadlineSpec
from app.domain.reminder import DueNotice, compose
from app.services.campus_services import _ics_deadline

BEFORE = datetime(2027, 2, 17, 9, 0)
OPEN = datetime(2027, 2, 18, 11, 0)
OPENS, CLOSES = "2027-02-18T10:00", "2027-02-18T15:00"

DUE_TEXT = Path(__file__).parent / "fixtures" / "due_text.json"


@pytest.mark.parametrize(
    ("starts_at", "ends_at", "now", "shown"),
    [
        (OPENS, CLOSES, BEFORE, "2.18 (목) 10:00~15:00"),
        (OPENS, CLOSES, OPEN, "~2.18 (목) 15:00"),
        (None, CLOSES, BEFORE, "~2.18 (목) 15:00"),
        ("2027-02-10T10:00", CLOSES, BEFORE, "~2.18 (목) 15:00"),
        (None, "2027-02-18T23:59", BEFORE, "~2.18 (목)"),
        (None, "2027-02-18", BEFORE, "~2.18 (목)"),
        (OPENS, "2027-02-18", BEFORE, "2.18 (목) 10:00~"),
        (OPENS, "2027-02-18T23:59", BEFORE, "2.18 (목) 10:00~"),
        (CLOSES, CLOSES, BEFORE, "~2.18 (목) 15:00"),
        (CLOSES, OPENS, BEFORE, "~2.18 (목) 10:00"),
    ],
)
def test_the_start_comes_first_until_it_opens(
    starts_at: str | None, ends_at: str, now: datetime, shown: str
) -> None:
    assert due_text(starts_at, ends_at, now) == shown


def test_the_calendar_file_keeps_the_whole_window() -> None:
    interview = DeadlineSpec("면접", DeadlineKind.EVENT, "2027-01-08T18:30", "2027-01-08T16:30")
    when, shown, _ = _ics_deadline(interview)
    assert when == ["DTSTART:20270108T073000Z", "DTEND:20270108T093000Z"]
    assert shown == " (16:30~18:30)"
    orientation = DeadlineSpec("OT", DeadlineKind.EVENT, "2027-01-04T11:00")
    assert _ics_deadline(orientation)[1] == " (11:00)"
    apply = DeadlineSpec("신청", DeadlineKind.APPLY, "2027-01-04T11:00")
    assert _ics_deadline(apply)[1] == " (11:00까지)"


def test_the_reminder_says_when_it_opens() -> None:
    message = compose([DueNotice("1", "수강신청", CLOSES, 1, OPENS)])
    assert (message.title, message.body) == ("내일 신청", "수강신청\n2월 18일 10:00~15:00")
    late = compose([DueNotice("1", "장학금", CLOSES, 1)])
    assert (late.title, late.body) == ("내일 마감", "장학금\n2월 18일 15:00까지")


def test_foreign_clocks_become_korean() -> None:
    assert to_korean_time("2027-02-01T14:00", "Europe/Budapest") == "2027-02-01T22:00"
    assert to_korean_time("2027-02-01T14:00", "") == "2027-02-01T14:00"
    assert to_korean_time("2027-02-01T14:00", "어딘가") == "2027-02-01"
    assert to_korean_time("2027-02-01", "Europe/Budapest") == "2027-02-01"


def test_closing_at_midnight_means_the_day_before() -> None:
    late = DeadlineSpec("신청", DeadlineKind.APPLY, "2027-02-18T00:00", "2027-02-10")
    [kept] = GroundingValidator().validate((late,), "2. 10. ~ 2. 18. 0시")
    assert (kept.ends_at, kept.starts_at) == ("2027-02-17T23:59", "2027-02-10")
    assert kept.day_in_text == "2027-02-18"  # 원문과는 적힌 날로 견준다
    result = DeadlineSpec("발표", DeadlineKind.RESULT, "2027-02-18T00:00")
    [kept] = GroundingValidator().validate((result,), "발표 2. 18. 0시")
    assert kept.ends_at == "2027-02-18T00:00"


def test_a_made_up_midnight_does_not_move_the_day() -> None:
    spec = DeadlineSpec("신청", DeadlineKind.APPLY, "2026-12-31T00:00", "2026-12-24T00:00")
    [kept] = GroundingValidator().validate((spec,), "신청 12.24.(목) ~ 12.31.(목)까지")
    assert (kept.starts_at, kept.ends_at) == ("2026-12-24", "2026-12-31")
    [kept] = GroundingValidator().validate((spec,), "신청 12.24. ~ 12.31. 24시까지")
    assert kept.ends_at == "2026-12-31T23:59"


@pytest.mark.parametrize(
    ("text", "answered", "ends_at"),
    [
        ("신청: 12.18.(금) 24:00까지 / 발표: 12.19.(토)", "2026-12-19", "2026-12-18T23:59"),
        ("신청: 12월 18일 자정까지\n발표: 12월 19일", "2026-12-19", "2026-12-18T23:59"),
        ("신청: 12.18.(금) 24:00까지", "2026-12-19", "2026-12-18T23:59"),
        ("신청: 12월 18일 24시까지", "2026-12-18", "2026-12-18T23:59"),
        ("신청: 12월 18일 0시까지", "2026-12-18", "2026-12-17T23:59"),
        ("신청: 12.1.(화) 00:00 ~ 12.15.(화)", "2026-12-15", "2026-12-15"),
        ("신청: 12.1 ~ 12.15\n점검: 12.20 00:00~02:00", "2026-12-15", "2026-12-15"),
        ("신청: 12.1 ~ 12.15\n마감 시각: 0시", "2026-12-15", "2026-12-14T23:59"),
        ("신청: 12.18(금)\n00:00까지", "2026-12-18", "2026-12-17T23:59"),
        ("신청: 12월 18일(금) 자정(00:00)까지", "2026-12-18", "2026-12-17T23:59"),
        ("1차 11.18 24:00까지 / 2차 12.18 00:00까지", "2026-12-18", "2026-12-17T23:59"),
        ("신청: 12.18(금) 09:00 ~ 24:00\n발표: 12.19", "2026-12-19", "2026-12-18T23:59"),
        ("신청: 12.18(금) 오전 10시부터 자정까지\n발표: 12.19", "2026-12-19", "2026-12-18T23:59"),
        ("신청: 12.18(금) 밤 12시까지\n발표: 12.19", "2026-12-19", "2026-12-18T23:59"),
        ("마감일: 12.18(금)\n마감시간: 24:00\n발표: 12.19", "2026-12-19", "2026-12-18T23:59"),
        ("신청: 12.31 24시까지", "2027-01-01", "2026-12-31T23:59"),
        ("신청: 12.18(금) 00:00까지", "2026-12-19", "2026-12-17T23:59"),
        ("신청: 12.18(금) 오전 12시까지", "2026-12-18", "2026-12-17T23:59"),
        ("신청: 12.18(금) 12:00 AM까지", "2026-12-18", "2026-12-17T23:59"),
        ("신청: 12.31 밤 12시까지", "2027-01-01", "2026-12-31T23:59"),
        ("신청: 3월 1일 0시까지", "2027-03-01", "2027-02-28T23:59"),
    ],
)
def test_midnight_never_shows_the_deadline_late(text: str, answered: str, ends_at: str) -> None:
    spec = DeadlineSpec("신청", DeadlineKind.APPLY, f"{answered}T00:00")
    [kept] = GroundingValidator().validate((spec,), text)
    assert kept.ends_at == ends_at


@pytest.mark.parametrize(
    "text",
    [
        "12월 24일(목)부터 31일(목)까지",
        "12.24.(목)∼31.(목)",
        "12.24. - 31.",
        "2026.12.24-31",
        "12월 24-31일",
        "12/24-31",
        "20261224 ~ 20261231",
    ],
)
def test_common_ways_to_write_a_period_keep_the_deadline(text: str) -> None:
    spec = DeadlineSpec("신청", DeadlineKind.APPLY, "2026-12-31", "2026-12-24")
    [kept] = GroundingValidator().validate((spec,), text)
    assert (kept.starts_at, kept.ends_at) == ("2026-12-24", "2026-12-31")


def test_one_moment_is_not_a_window() -> None:
    assert one_day_window(CLOSES, CLOSES) == ""
    meeting = DeadlineSpec("OT", DeadlineKind.EVENT, CLOSES, CLOSES)
    [kept] = GroundingValidator().validate((meeting,), "OT 2/18 15시")
    assert kept.starts_at is None


def test_each_deadline_carries_its_own_zone() -> None:
    abroad = DeadlineSpec("해외", DeadlineKind.APPLY, "2027-02-01T23:59:00")
    here = DeadlineSpec("국내", DeadlineKind.DOCUMENT, "2027-02-01T23:59")
    text = "접수 2027. 2. 1. 23:59 (CET) / 서류 2027. 2. 1. 23:59"
    found = GroundingValidator().validate((abroad, here), text, zones=("Europe/Budapest", "KST"))
    by_name = {d.label: d for d in found}
    assert by_name["해외"].ends_at == "2027-02-02T07:59"
    assert by_name["해외"].day_in_text == "2027-02-01"  # 원문과는 적힌 날로 견준다
    assert (by_name["국내"].ends_at, by_name["국내"].written_on) == ("2027-02-01T23:59", "")
    for korean in ("GMT+9", "KST (UTC+9)", "한국 시간", "Korea Standard Time"):
        assert to_korean_time("2027-02-01T14:00", korean) == "2027-02-01T14:00"


def test_a_start_that_is_not_written_is_dropped() -> None:
    def start(starts_at: str, text: str) -> str | None:
        spec = DeadlineSpec("신청", DeadlineKind.APPLY, "2027-02-18T15:00", starts_at)
        [kept] = GroundingValidator().validate((spec,), text)
        return kept.starts_at

    assert start("2027-02-18T10:00", "신청 2. 18.(목) 10:00~15:00") == "2027-02-18T10:00"
    assert start("2027-02-18T09:00", "신청 2. 18.(목) 15시까지") == "2027-02-18"
    assert start("2027-02-01", "신청 2. 18.(목) 15시까지") is None


@pytest.mark.parametrize(
    ("clock", "text", "found"),
    [
        ("13:30", "13시 30분", True),
        ("13:30", "오후 1:30", True),
        ("13:30", "오후 1시 반", True),
        ("10:00", "10~15시", True),
        ("12:00", "정오까지", True),
        ("10:00", "10시간 이상", False),
        ("09:00", "오전 9 ~ 오후 6시", True),
        ("10:00", "10：00~15：00", True),
        ("10:00", "10AM~3PM", True),
        ("10:00", "1000~1500", True),
        ("10:00", "선착순 1000명", False),
        ("09:00", "10:00~19:00", False),
    ],
)
def test_a_clock_can_be_written_many_ways(clock: str, text: str, found: bool) -> None:
    assert clock_appears_in_text(clock, text) is found


@pytest.mark.parametrize(
    ("text", "quote", "same"),
    [
        ("평점 3.5 이상", "평점 3.0 이상", False),
        ("2027년 2월 졸업예정자", "2027.02 졸업예정자", True),
        ("2001년 이후 출생", "2001.01.01 이후 출생자", True),
        ("평점 3.5 이상", "평점 3.50 이상", True),
        ("80점 이상", "180점 이상", False),
        ("3, 4학년", "3,4학년", True),
        ("150만원 이하", "1,500,000원 이하", True),
        ("2027-1학기 재학생", "'27-1학기 재학생", True),
    ],
)
def test_numbers_are_compared_as_numbers(text: str, quote: str, same: bool) -> None:
    assert numbers_come_from(text, quote) is same


def test_a_quote_does_not_start_inside_a_number() -> None:
    assert not quote_appears_in_text("80점 이상", "토익 180점 이상")
    assert quote_appears_in_text("80점 이상", "성적 80점 이상")


@pytest.mark.parametrize(
    ("quote", "text", "found"),
    [
        ("4학년 재학생", "1. 재학생\n2. 4학년 재학생\n3. 평점 3.0 이상", True),
        ("3학년 이상 재학생", "대상 | 1 | 3학년 이상 재학생", True),
        ("평점 3.0", "평점 3.0\n2. 소득 8분위", True),
        ("12. 24.(목) 18:00", "12.24.(목) 18:00까지", True),
        ("80점 이상", "180점 이상", False),
        ("평점 3", "평점 3.5 이상", False),
        ("5 이상", "평점 3.5 이상", False),
        ("E-mail: [이메일] (제목에 학번)", "- E-mail: a@kw.ac.kr (제목에 학번 + 성명)", True),
        ("a@kw.ac.kr로 문의", "누락된 경우엔 [이메일]로 문의", True),
        ("a@kw.ac.kr", "문의: a@kw.ac.kr", True),
        ("a@kw.ac.kr", "문의: b@kw.ac.kr", False),
        ("[이메일]로 접수", "a@kw.ac.kr로 문의", False),
    ],
)
def test_numbered_lists_do_not_hide_a_quote(quote: str, text: str, found: bool) -> None:
    assert quote_appears_in_text(quote, text) is found


@pytest.mark.parametrize("row", json.loads(DUE_TEXT.read_text()), ids=lambda r: r["text"])
def test_the_server_and_the_screen_write_the_same_words(row: dict[str, str]) -> None:
    """같은 표를 화면 시험(`frontend/test`)도 읽는다."""
    now = datetime.fromisoformat(row["now"])
    assert due_text(row["starts_at"] or None, row["ends_at"], now) == row["text"]
