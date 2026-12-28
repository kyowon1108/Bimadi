"""답에서 굵게 보일 값 고르기. 원문 글자는 그대로 두고, 값이 아닌 숫자는 고르지 않는다."""

from __future__ import annotations

import pytest

from app.domain.emphasis import mark, sentences


def _bold(text: str) -> list[str]:
    parts = mark(text)
    assert "".join(str(t) for t, _ in parts) == text
    return [str(t) for t, bold in parts if bold]


@pytest.mark.parametrize(
    ("text", "bold"),
    [
        ("재학 중 최대 8과목까지 합니다.", ["최대 8과목까지"]),
        ("C+ 이하만 되고 평점 3.0 이상이어야 합니다.", ["C+ 이하", "3.0 이상"]),
        ("1통 1,000원, 1통 추가할 때 500원", ["1통 1,000원", "1통", "500원"]),
        ("1~3학점 1/6, 4~6학점 1/3", ["1~3학점 1/6", "4~6학점 1/3"]),
        ("2026.7.6.~7.10. 현장 접수", ["2026.7.6.~7.10."]),
        ("11월 2일(월) 09:00부터 신청", ["11월 2일(월) 09:00부터"]),
        ("재입학생은 신청할 수 없습니다.", ["신청할 수 없습니다"]),
        ("2만 5,000원을 냅니다.", ["2만 5,000원"]),
        ("등록금 전액을 돌려받습니다.", ["전액"]),
    ],
)
def test_values_are_marked(text: str, bold: list[str]) -> None:
    assert _bold(text) == bold


@pytest.mark.parametrize(
    "text",
    [
        "학칙 제29조 제2항, 별표 1에 있습니다.",
        "2027학년도 1학기부터 바뀝니다.",
        "교육지원팀(02-940-5021~4)에 문의하세요.",
        "2020학번부터이고 1140번 버스가 섭니다.",
        "2021.01.15 기준 정보이므로 확인할 수 없습니다.",
        "실습기간의 5분의 1",
        "4개년 성적을 봅니다.",
        "불가피한 사정이 있으면 연락하세요.",
        "전액환불이 아니므로 확인하세요.",
        "전액환불이 아닌 일부입니다.",
        "무료가 아닌 유료입니다.",
        "불가능하지 않습니다.",
        "https://www.kw.ac.kr/ko/life/notice.jsp?DUID=53200",
    ],
)
def test_other_numbers_are_not(text: str) -> None:
    assert _bold(text) == []


def test_sentences_do_not_break_inside_dates() -> None:
    assert sentences("2026.8.12. 개정입니다. KLAS에서 신청합니다.") == [
        "2026.8.12. 개정입니다.",
        "KLAS에서 신청합니다.",
    ]
    assert sentences("") == []


def test_a_value_is_bold_only_the_first_time() -> None:
    shown: set[str] = set()
    assert [x for x, bold in mark("통산 6학기까지입니다.", shown) if bold] == ["통산 6학기까지"]
    assert [x for x, bold in mark("통산 6학기까지, 1회입니다.", shown) if bold] == ["1회"]
    fees = "국문 1통 1,000원, 영문 1통 1,000원"
    assert sum(bold for _, bold in mark(fees, shown)) == sum(bold for _, bold in mark(fees)) == 2
