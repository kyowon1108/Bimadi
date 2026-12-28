"""원문에 적힌 날짜를 알아본다."""

from __future__ import annotations

import pytest

from app.domain.written_date import date_appears_in_text, day_appears_in_text


@pytest.mark.parametrize(
    ("day", "text", "is_written"),
    [
        ("2026-12-23", "온라인 설명회 : 2026년 12월 22일(화), 23일(수) 14시 중 택 1", True),
        ("2026-12-23", "2026년 12월 22일 또는 23일 (양일 중 선택 가능)", True),
        ("2026-12-24", "12. 22.(화), 23.(수), 24(목) 방문", True),
        ("2026-12-23", "12월 22일, 23명 모집", False),
        ("2026-12-10", "12월 22일, 10일간 진행", False),
        ("2026-12-04", "Fri, Dec 4, 1:00 PM French", True),
        ("2026-12-11", "December 8-11, 2026", True),
        ("2026-02-24", "Registration Dates: February 23rd (Mon) and 24th (Tue).", True),
        ("2026-12-09", "1:00 PM on Wednesday, 9 December", True),
        ("2026-12-05", "Fri, Dec 4, 5:00 PM French", False),
        ("2026-05-03", "You may 3 times apply", False),
        ("2026-12-05", "Dec 4, 5 PM", False),
        ("2026-12-10", "12월 22일, 10일 후", False),
        ("2026-13-01", "일정 미정", False),
    ],
)
def test_listed_days_and_english_dates(day: str, text: str, is_written: bool) -> None:
    assert date_appears_in_text(day, text) is is_written


@pytest.mark.parametrize(
    ("day", "text", "found"),
    [
        ("2027-12-08", "December 8-11, 2025", False),
        ("2025-12-08", "December 8-11, 2025", True),
        ("2027-12-11", "December 8-11, 2025", False),
        ("2026-12-28", "December 28 - January 5, 2027", True),
        ("2024-12-28", "December 28 - January 5, 2027", False),
        ("2026-12-08", "8-11 December 2026", True),
        ("2026-12-08", "8 December - 11 January 2027", True),
        ("2027-03-05", "Apply by March 5", True),
    ],
)
def test_the_year_at_the_end_of_an_english_period_counts_for_its_first_day(
    day: str, text: str, found: bool
) -> None:
    assert date_appears_in_text(day, text) is found


@pytest.mark.parametrize("year", [2026, 2027, 2031])
def test_a_day_without_its_year_is_found_in_a_packed_date_of_any_year(year: int) -> None:
    assert day_appears_in_text(12, 31, f"{year}1231 마감")
    assert not day_appears_in_text(12, 30, f"{year}1231 마감")
