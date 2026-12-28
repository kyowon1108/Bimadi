"""답의 글에서 지나면 틀린 말이 되는 때를 읽는다."""

from __future__ import annotations

import pytest

from app.domain.told_days import told_days


@pytest.mark.parametrize(
    ("text", "day", "is_planned"),
    [
        ("자료집은 2027년 1월 초에 올라올 예정입니다.", "2027-01-10", True),
        ("신청은 2027년 1월경 예정입니다.", "2027-01-31", True),
        ("결과는 2027년 2월 3일에 나올 예정입니다.", "2027-02-03", True),
        ("신청기간은 2027년 1월 25일~28일 예정이며, 따로 확정됩니다.", "2027-01-28", True),
        ("취소 기한은 2026년 12월 28일이며, 취소하면 회복됩니다.", "2026-12-28", False),
        ("제출기간은 2026.12.14.~12.28. 오후 3시입니다.", "2026-12-28", False),
        ("운영하지 않는 기간은 2026.12.22.~1.14.입니다.", "2027-01-14", False),
        ("신청 기간은 2027.2.10.(수)~2.26.(금)입니다.", "2027-02-26", False),
        ("다음 신청은 2027년 1월경으로 예정되어 있습니다.", "2027-01-31", True),
        ("학위수여식은 2027년 2월 23일로 학사일정에 잡혀 있습니다.", "2027-02-23", True),
        ("1차를 놓쳤으면 2027년 3월 16일까지 2차에 신청합니다.", "2027-03-16", False),
        ("1차는 2026.11.2.~11.18.이었고 2차는 2027년 2월 5일까지입니다.", "2027-02-05", False),
    ],
)
def test_the_last_day_a_sentence_tells(text: str, day: str, is_planned: bool) -> None:
    [found] = told_days([text])
    assert (found.day.isoformat(), found.is_planned) == (day, is_planned)


@pytest.mark.parametrize(
    "text",
    [
        "2027학년도 1학기 전과는 2026년 11월 16일~27일에 신청을 받았고 추가 접수는 없습니다.",
        "2026.10.26.부터 졸업생은 로그인할 수 없습니다.",
        "등록 기간의 규정은 2026.3.1. 개정으로 바뀝니다.",
        "2017년 7월경 준공된 행복기숙사입니다.",
        "전역예정일이 2027년 3월 22일 뒤면 신청할 수 없습니다.",
        "평점 3.5 이상이면 3학점까지 더 신청합니다.",
        "매년 2월 말까지 신청합니다.",
        "개강일은 3월 2일까지 확정됩니다.",
    ],
)
def test_what_stays_true_after_the_day_is_not_told(text: str) -> None:
    assert told_days([text]) == []


def test_each_sentence_is_read_on_its_own() -> None:
    line = "1차 신청은 2027년 1월 7일까지입니다. 2차 신청은 2027년 2월 26일까지입니다."
    assert [d.day.isoformat() for d in told_days([line])] == ["2027-01-07", "2027-02-26"]
