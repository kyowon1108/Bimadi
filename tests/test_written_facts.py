"""요약과 신청 방법에 든 날짜와 전화번호를 원문에서 찾는다."""

from __future__ import annotations

import pytest

from app.domain.written_facts import unwritten_facts

SOURCE = """신청기간: 2027. 1. 4.(월) ~ 1. 15.(금) 18:00
발표 2027년 2월 3일, 평점 3.5 이상, 문의 02)940-5114, 1588-0000"""


@pytest.mark.parametrize(
    "said",
    [
        "1월 4일부터 15일까지",
        "1월 4일~15일 신청",
        "1.15까지 온라인 신청",
        "2027.1.15까지",
        "2/3 발표",
        "평점 3.5 이상, 3학점, 2시간",
        "월 3,083,340원과 휴가 8.5일",
        "2027-1학기 휴학, 24시간 접수",
        "02-940-5114로 문의",
        "940-5114로 문의",
        "1588-0000",
        "",
    ],
)
def test_what_the_page_says_is_fine(said: str) -> None:
    assert unwritten_facts(said, SOURCE) == []


@pytest.mark.parametrize(
    ("said", "missing"),
    [
        ("1월 16일까지", ["1월 16일"]),
        ("1월 4일~16일 신청", ["1월 4일~16일"]),
        ("3/3까지 신청", ["3/3"]),
        ("2027.1.16까지", ["2027.1.16"]),
        ("평점 4.5 이상", ["4.5"]),
        ("940-5115로 전화", ["940-5115"]),
        ("2월 3일 발표, 2월 4일 안내, 031-111-2222", ["2월 4일", "031-111-2222"]),
    ],
)
def test_what_the_page_does_not_say_is_found(said: str, missing: list[str]) -> None:
    assert unwritten_facts(said, SOURCE) == missing
