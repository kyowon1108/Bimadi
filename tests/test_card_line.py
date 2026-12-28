from __future__ import annotations

import pytest

from app.domain.card_line import card_line, cut_at_sentence

TITLE = "2027학년도 국가우수장학금 안내"


@pytest.mark.parametrize(
    ("summary", "body", "line"),
    [
        ("이공계 학생에게 등록금을 줍니다", "", "이공계 학생에게 등록금을 줍니다"),
        (
            TITLE,
            "안녕하세요. 학생복지팀입니다. 한 학기 등록금을 지원하는 장학금입니다. 신청하세요.",
            "한 학기 등록금을 지원하는 장학금입니다",
        ),
        (
            "",
            "- 직전 학기 12학점 이상 이수한 학생",
            "직전 학기 12학점 이상 이수한 학생",
        ),
        (TITLE, TITLE + "\n짧은 글", ""),
        ("", "", ""),
    ],
)
def test_the_card_line_is_never_the_title_again(summary: str, body: str, line: str) -> None:
    assert card_line(TITLE, summary, body) == line


def test_long_sentences_are_cut() -> None:
    assert card_line(TITLE, "", "가나다라마 " * 40).endswith("…")


def test_a_sentence_that_adds_something_comes_first() -> None:
    title = "국립세계문자박물관 모우먼트 기자단 2기 모집"
    summary = (
        "국립세계문자박물관 모우먼트 기자단 2기를 모집한다. "
        "신청 마감은 12월 27일까지다. 만 19~34세 대학생이 지원서를 이메일로 내면 된다."
    )
    assert card_line(title, summary, "") == "만 19~34세 대학생이 지원서를 이메일로 내면 된다"


def test_the_first_sentence_stays_when_all_are_alike() -> None:
    summary = "학업 장려금을 해마다 줍니다. 기숙사 자리도 함께 줍니다."
    assert card_line(TITLE, summary, "") == "학업 장려금을 해마다 줍니다"


def test_a_summary_cut_in_the_middle_shows_only_whole_sentences() -> None:
    whole = "이공계 재학생에게 한 학기 등록금 전액을 지원하고 생활비도 함께 줍니다."
    cut = f"{whole} "
    cut += "신청서와 성적증명서, 자기소개서를 학생복지팀에"
    cut += " 직접 내거나 우편으로 보내야 하며 서류가 하나라도 빠지면 심사에서 제외되고 선"
    assert len(cut) >= 98
    assert card_line(TITLE, cut, "") == whole.rstrip(".")


def test_lines_that_say_nothing_new_are_left_out() -> None:
    assert card_line(TITLE, "130만원 · 신청기간 2026-11-12 마감.", "") == ""
    assert card_line(TITLE, "문의는 대학원 교학팀으로 하면 됩니다.", "") == ""


def test_long_summaries_end_with_a_sentence() -> None:
    text = "첫 문장은 등록금 지원 안내입니다. 둘째 문장은 한도를 넘어갑니다."
    assert cut_at_sentence(text, 30) == "첫 문장은 등록금 지원 안내입니다."
    assert cut_at_sentence("짧은 글", 30) == "짧은 글"
    assert cut_at_sentence("가" * 40, 30) == "가" * 29 + "…"


@pytest.mark.parametrize(
    "body",
    [
        "12.24(목) 18시에 모여 함께 출발합니다",
        "3.5 이상인 재학생에게 줍니다",
        "online 강의로 진행합니다",
    ],
)
def test_numbers_and_english_keep_their_first_letters(body: str) -> None:
    assert card_line(TITLE, "", body) == body
    assert card_line(TITLE, "", f"1. {body}") == body
    assert card_line(TITLE, "", f"가. {body}") == body
    assert card_line(TITLE, "", f"ㅇ {body}") == body
