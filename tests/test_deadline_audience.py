"""마감이 누구의 날인지 읽는 규칙. 이름은 실제 공지에서 가져왔다."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest

from app.domain.deadline_audience import (
    is_for_few,
    is_others_turn,
    is_same_turn,
    label_fits_grade,
    my_names,
    same_application,
    some_grades,
    whose,
    without_group,
)
from app.domain.notice import DeadlineKind, DeadlineSpec
from app.domain.student import StudentProfile
from tests.support.notices import make_notice

FIRST = "인공지능융합대학, 공과대학, 인문사회과학대학, 경영대학 소속 학과(부)"
SECOND = "전자정보공과대학, 자연과학대학, 정책법학대학, 참빛인재대학 소속 학과(부)"


def _day(label: str, ends_at: str, quote: str = "") -> DeadlineSpec:
    return DeadlineSpec(label, DeadlineKind.APPLY, ends_at, evidence_quote=quote)


@pytest.mark.parametrize(
    ("label", "grades"),
    [
        ("2~4(5)학년 수강신청(인융·공·인사·경영)", "2345"),
        ("2~4·건축5학년 신청", "2345"),
        ("2～4학년 신청", "2345"),
        ("3ㆍ4학년 신청", "345"),
        ("3‧4학년 신청", "345"),
        ("2학년~4학년 신청", "2345"),
        ("3학년 이상 신청", "345"),
        ("2학년 2학기 이상 재학생", "2345"),
        ("1학년 수강신청", "1"),
        ("1·2학년 신청", "12"),
        ("1~2차 3학년 신청", "3"),
        ("건축5학년 신청", "5"),
        ("제1학년도 신청", "12345"),
        ("2026학년도 1학기 신청", "12345"),
        ("전체·편입·재입학생 수강신청", "12345"),
    ],
)
def test_the_grades_in_a_name_are_read_whole(label: str, grades: str) -> None:
    """5는 초과 학기다. 5학년이 따로 안 적혀 있으면 4학년의 날을 본다."""
    assert "".join(str(g) for g in range(1, 6) if label_fits_grade(label, g)) == grades
    assert label_fits_grade(label, 0)


@pytest.mark.parametrize(
    ("label", "whose_day"),
    [
        ("1학년(신입생, 재학생, 복학생) 수강신청", "1학년"),
        ("2~4학년(건축학과 5학년) 수강신청", "2~4학년"),
        ("AI융합·공대·인문·경영 2~5학년 신청", "2~4학년"),
        ("2~4(5)학년 수강신청(공대 등)", "2~4학년"),
        ("1·2학년 신청", "1~2학년"),
        ("1, 3학년 신청", "1, 3학년"),
        ("3학년 이상 신청", "3~4학년"),
        ("건축5학년 신청", "5학년"),
        # 모두의 날이거나 학년을 말하지 않는다
        ("1~4학년 신청", ""),
        ("전체 학생, 편입생, 타 학과 교과목 수강신청", ""),
        ("2027학년도 1학기 신청", ""),
        ("신청", ""),
    ],
)
def test_a_day_for_some_grades_says_which(label: str, whose_day: str) -> None:
    assert some_grades(label) == whose_day


def test_only_those_who_did_not_choose_a_grade_are_told_whose_day_it_is() -> None:
    days = (
        _day("2~4학년 수강신청", "2027-02-18T15:00"),
        _day("1학년 수강신청", "2027-02-22T15:00"),
        _day("전체 학생 수강신청", "2027-02-23T15:00"),
    )
    post = make_notice("1", "수강신청 공고", *days)

    def told(hour: datetime, grade: int | None) -> object:
        who = None if grade is None else StudentProfile(id="s", grade=grade)
        return post.to_summary_dict(hour, who)["due_for"]

    for grade in (None, 0):  # 손님도 학년을 고르지 않은 사람이다
        assert told(datetime(2027, 2, 17), grade) == "2~4학년"
        assert told(datetime(2027, 2, 19), grade) == "1학년"
        assert told(datetime(2027, 2, 23), grade) == ""
    for grade in (1, 2, 5):
        assert told(datetime(2027, 2, 17), grade) == ""


def test_the_same_application_is_known_without_whose_it_is() -> None:
    assert same_application("2~4·건축5학년 신청", "2~4학년 신청")
    assert same_application("2~4(5)학년 수강신청(인융·공)", "2~4(5)학년 수강신청(전정·자과)")
    assert not same_application("2~4학년 신청", "추가 신청")
    assert not same_application("폐강 교과목 정정", "수강 정정")


def test_a_grade_in_brackets_is_not_a_group() -> None:
    day = _day("2~4(5)학년 수강신청(인융·공)", "2026-08-18")
    assert whose(day) == "인융·공"
    assert without_group(day.label) == "2~4(5)학년 수강신청"


def test_colleges_in_front_of_the_name_do_not_make_another_application() -> None:
    one = _day("인공지능융합·공과대 2~4학년(건축학과 5학년) 수강신청", "2027-02-18", FIRST)
    two = _day("전자정보공과·자연과학대 2~4학년(건축학과 5학년) 수강신청", "2027-02-19", SECOND)
    fresh = _day("1학년 수강신청", "2027-02-22", SECOND)
    change = _day("전자정보공과·자연과학대 2~4학년 수강정정", "2027-03-02", SECOND)
    assert is_same_turn(one, two) and is_same_turn(two, one)
    assert not is_same_turn(one, fresh) and not is_same_turn(one, change)
    assert whose(one) == "인공지능융합대학, 공과대학, 인문사회과학대학, 경영대학"
    plain = (
        _day("공과대 수강신청", "2027-02-18", FIRST),
        _day("자연대 수강신청", "2027-02-19", SECOND),
    )
    assert is_same_turn(*plain)


def test_a_name_that_ends_with_the_colleges_is_the_same_turn() -> None:
    """공지 dept-elcomm-1212의 이름이다. 내 날이 지나면 남의 날을 보이지 않는다."""
    one = _day("2~4학년 인융·공과·인사·경영", "2026-08-18T15:00", FIRST)
    two = _day("2~4학년 전정·자연·정법·참빛", "2026-08-19T15:00", SECOND)
    change = _day("2~4학년 수강정정", "2026-09-08", SECOND)
    assert is_same_turn(one, two)
    assert not is_same_turn(one, change)
    after = datetime(2026, 8, 18, 15, 1)
    assert is_others_turn(two, (one, two), ("화학공학과", "공과대학"), after)


def test_a_second_round_is_not_another_colleges_turn() -> None:
    """근거의 단과대학이 장소일 수도 있다. 1차가 지나도 2차는 내 날이다."""
    first = _day("1차", "2027-03-05", "1차: ~3/5, 공과대학 세미나실")
    second = _day("2차", "2027-03-12", "2차: ~3/12, 경영대학 세미나실")
    names = ("화학공학과", "공과대학")
    assert not is_same_turn(first, second)
    assert not is_others_turn(second, (first, second), names, datetime(2027, 3, 6))


def test_only_the_same_application_of_other_colleges_is_their_turn() -> None:
    mine = _day("2~4·건축5학년 신청", "2027-02-18T15:00", FIRST)
    theirs = _day("2~4학년 신청", "2027-02-19T15:00", SECOND)
    everyone = _day("전체·편입·재입학생 수강신청", "2027-02-23T15:00", "전체 학생 및 편입생")
    again = _day("신청", "2027-02-25", "추가로 받는다")
    days = (mine, theirs, everyone, again)
    before, after = datetime(2027, 2, 18, 9), datetime(2027, 2, 18, 16)
    names = ("공과대학",)
    assert not any(is_others_turn(d, days, names, before) for d in days)
    assert [d for d in days if is_others_turn(d, days, names, after)] == [theirs]
    assert not any(is_others_turn(d, days, (), after) for d in days)  # 손님은 다 본다
    assert not any(is_others_turn(d, days, ("전자정보공과대학",), after) for d in days)


def test_the_main_major_decides_when_its_day_is_written() -> None:
    days = (_day("2~4학년 신청", "2027-02-18", FIRST), _day("2~4학년 신청", "2027-02-19", SECOND))
    both = StudentProfile(
        id="s",
        college="전자정보공과대학",
        department="전자공학과",
        second_college="경영대학",
        second_department="경영학부",
    )
    assert my_names(days, both) == ("전자공학과", "전자정보공과대학")
    # 자율전공학부는 갈린 날에 적혀 있지 않다. 다전공의 날이 내 날이 되면 안 된다
    undecided = replace(both, college="인제니움학부대학", department="자율전공학부")
    assert my_names(days, undecided) == ("자율전공학부", "인제니움학부대학")
    # 학과마다 갈린 날은 다전공의 날도 내 날이다
    by_department = (
        _day("신청(경영학부)", "2027-02-18", "경영학부"),
        _day("신청(전자공학과)", "2027-02-19", "전자공학과"),
    )
    assert "경영학부" in my_names(by_department, undecided)
    # 어느 날이 먼저 적혀 있든 같다
    mixed = (_day("수강신청(경영학부)", "2027-02-18"), _day("수강신청(공과대학)", "2027-02-17"))
    materials = replace(both, department="전자재료공학과")
    assert my_names(mixed, materials) == my_names(mixed[::-1], materials)
    assert "경영학부" not in my_names(mixed, materials)
    only_second = (_day("경영학부 면접", "2027-02-18", "경영학부"),)
    assert "경영학부" in my_names(only_second, both)


@pytest.mark.parametrize(
    ("label", "few"),
    [
        ("창업휴학 신청", True),
        ("군입휴학 인터넷 신청", True),
        ("군 휴학", True),
        ("외국인 유학생 수강신청", True),
        ("우선감면 희망 복학생 복학 신청", True),
        ("1학년(신입·재학·복학생)", False),
        ("추가 수강신청(기간 후 복학생·미신청자)", False),
        ("미신청 재학생·지연 복학생 수강신청", False),
        ("일반휴학 신청", False),
    ],
)
def test_a_day_for_a_few_people_is_told_from_everyones(label: str, few: bool) -> None:
    assert is_for_few(label) is few
