"""AI가 조금 다르게 답해도 될 학생에게 안 된다고 하지 않는다. 검토에서 재현한 것을 모았다."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from app.adapters.ai.condition_reader import MAX_CONDITIONS, ConditionReader, _short, still_quoted
from app.adapters.ai.grounding import numbers_come_from
from app.domain.eligibility import (
    About,
    Condition,
    EligibilityCriteria,
    EligibilityJudge,
    Fit,
    Program,
    Role,
)
from tests.support.people import student as _student

APRIL = date(2027, 4, 15)
FAR = "\n장학금은 등록금에서 뺍니다\n발표는 누리집에 올립니다\n서류는 온라인으로 냅니다\n"


def _said(text: str, quote: str, about: str = "other", *values: str, **raw: object) -> dict:
    base: dict[str, object] = {
        "text": text,
        "quote": quote,
        "source": "body",
        "role": "must",
        "program": "",
        "about": about,
        "values": list(values),
        "when": "now",
    }
    return base | raw


def _read(body: str, *conditions: dict, **rest: object) -> EligibilityCriteria:
    return ConditionReader(body, False).read({"conditions": list(conditions)} | rest)


def _fit(who: EligibilityCriteria, today: date = APRIL, **student: object) -> Fit:
    return EligibilityJudge(_student(**student), today).overall(who)


@pytest.mark.parametrize(
    ("quote", "about", "values"),
    [
        ("학부생 및 대학원생", "status", ["대학원"]),
        ("재학생 및 휴학생", "status", ["휴학"]),
        ("휴학생도 지원 가능", "status", ["휴학"]),
        ("2027년 3월 대학원 진학 예정자", "status", ["대학원"]),
        ("학·석사 연계과정 지원자", "status", ["대학원"]),
        ("전자공학과, 소프트웨어학부 재학생", "major", ["전자공학과"]),
        ("전자공학과 등 이공계 학과 학생", "major", ["전자공학과"]),
        ("전자공학과 및 관련 학과 학생(타 학과도 지원 가능)", "major", ["전자공학과"]),
        ("전자공학과, 산업공학과 학생", "major", ["전자공학과"]),
        ("본 학과 재학생", "major", ["전자공학과"]),
        ("3학년 이상 또는 60학점 이상 이수자", "grade", ["3", "4"]),
        ("3학년 우대", "grade", ["3"]),
        ("3학년 이하", "grade", ["3"]),
        ("3학년, 4학년", "grade", ["3"]),
        ("3학년 진학 예정자", "grade", ["3"]),
    ],
)
def test_a_careless_answer_does_not_shut_anyone_out(
    quote: str, about: str, values: list[str]
) -> None:
    assert _fit(_read(quote, _said("조건", quote, about, *values))) is Fit.CHECK


def test_a_clear_answer_still_says_no() -> None:
    def no(quote: str, about: str, *values: str, **raw: object) -> bool:
        return _fit(_read(quote, _said("조건", quote, about, *values, **raw))) is Fit.NO

    assert no("4학년 재학생", "grade", "4")
    assert no("전자공학과 및 법학부 학생", "major", "전자공학과", "법학부")
    assert no("대학원생만 신청", "status", "대학원")


def test_students_on_leave_are_shut_out_only_by_words_that_say_so() -> None:
    def fit(quote: str) -> Fit:
        said = _said("휴학생 제외", quote, "status", "휴학", role="exclude")
        return _fit(_read(quote, said), enrollment="leave")

    assert fit("휴학생은 지원 불가(현재 재학생 기준)") is Fit.NO
    assert fit("재학생") is Fit.CHECK
    assert fit("휴학생은 신청 가능, 졸업생 불가") is Fit.CHECK


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        (
            "건축학과 학생은 삼학년도 신청할 수 있고 " + "복학생도 신청할 수 있고 " * 9,
            "단, 건축학과는 3학년도 가능",
        ),
        ("3학년도 가능", "3학년도 건축학과는 가능, 단"),
        ("5학년도 가능", "단, 건축학과는 3학년도 가능"),
    ],
)
def test_a_lost_exception_still_softens_the_answer(text: str, quote: str) -> None:
    # 예외가 멀리 적혀 있어 가까이만 봐서는 모르는 글이다
    body = f"4학년 재학생{FAR}단, 건축학과는 3학년도 가능"
    senior = _said("4학년", "4학년 재학생", "grade", "4")
    assert _fit(_read(body, senior)) is Fit.NO
    who = _read(body, senior, _said(text, quote, role="exception"))
    assert who.lost_exception and _fit(who) is Fit.CHECK
    assert EligibilityCriteria.from_dict(who.to_dict()) == who


def test_exceptions_are_never_cut_by_the_limit() -> None:
    names = "가나다라마바사아자차카타파하거너더러머버서어저처"
    many = [_said(f"조건 {name}", "성적 기준 충족") for name in names]
    rule = _said("기초는 70점", "기초는 70점", role="exception")
    who = _read("성적 기준 충족\n기초는 70점", *many, rule)
    assert len(who.conditions) == MAX_CONDITIONS + 1 and who.conditions[-1].role is Role.EXCEPTION


def test_a_condition_of_an_unknown_program_is_not_for_everyone() -> None:
    programs = [{"name": "생활비", "benefit_text": ""}, {"name": "기숙사", "benefit_text": ""}]

    def read(program: str) -> EligibilityCriteria:
        senior = _said("4학년", "4학년", "grade", "4", program=program)
        return _read("생활비 장학: 4학년 / 기숙사: 전 학년", senior, programs=programs)

    assert read("생활비 장학").conditions[0].program == "생활비"
    assert read("멘토링").conditions[0].values == ()
    assert _fit(read("생활비 장학")) is Fit.CHECK and _fit(read("멘토링")) is Fit.CHECK


@pytest.mark.parametrize(
    ("said", "ends"),
    [
        ("설문이 종료되었습니다.", True),
        ("모집이 마감되었습니다", True),
        ("조기 종료 가능", False),
        ("자동 종료됩니다", False),
        ("12월 31일에 종료됩니다", False),
        ("선착순으로 마감되오니", False),
        ("아직 종료되지 않았습니다", False),
        ("1차 모집은 종료되었습니다", False),
        ("지난 학기 신청은 마감되었습니다", False),
        ("종료되었으나 추가 신청을 받습니다", False),
        ("오전 접수는 마감되었습니다", False),
        ("신청이 완료되었습니다 라는 문구가 뜨면 끝", False),
        ("모집이 마감되었습니다. 단, 대기자 접수 중", False),
        ("모집이 완료되었습니다", True),
        ("1학년 모집은 마감되었습니다", False),
        ("온라인 접수는 종료되었습니다(방문 접수 가능)", False),
        ("생활비 장학금은 마감되었습니다", False),
        ("안내드립니다. 설문조사가 종료되었습니다", True),
    ],
)
def test_only_the_past_tense_closes_a_notice(said: str, ends: bool) -> None:
    assert bool(_read(said, ended_quote=said).ended_quote) is ends


def test_conditions_the_school_erased_do_not_stay() -> None:
    body = "4학년 재학생\n휴학생 제외\n서약서 제출"
    duty = {"text": "서약서 제출", "quote": "서약서 제출", "source": "body"}
    who = _read(body, _said("4학년", "4학년 재학생", "grade", "4"), duties=[duty])
    kept = still_quoted(who, "전 학년 모집\n서약서 제출")
    assert kept.conditions == () and len(kept.duties) == 1


def test_last_years_grade_is_not_trusted_after_march() -> None:
    who = _read("3학년", _said("3학년", "3학년", "grade", "3"))
    march = date(2027, 3, 10)
    assert _fit(who, march, grade_saved_on="2026-12-20") is Fit.CHECK
    assert _fit(who, march, grade_saved_on="2027-03-05") is Fit.NO
    # 엇학기로 9월에 학년이 오른 사람도 있다. 학년이 맞는 사람은 그대로 된다
    october = date(2027, 10, 5)
    assert _fit(who, october, grade_saved_on="2027-03-05") is Fit.CHECK
    assert _fit(who, october, grade_saved_on="2027-09-05") is Fit.NO
    second = _read("2학년", _said("2학년", "2학년", "grade", "2"))
    assert _fit(second, october, grade_saved_on="2027-03-05") is Fit.YES


@pytest.mark.parametrize(
    ("quote", "about", "values"),
    [
        ("전국 대학생 및 대학원생", "status", ("대학원",)),
        ("대학생, 대학원생 누구나", "status", ("대학원",)),
        ("대학원생 포함", "status", ("대학원",)),
        ("휴학생 포함", "status", ("휴학",)),
        ("휴학생 신청 가능", "status", ("휴학",)),
        ("대학원생 지원 가능", "status", ("대학원",)),
        ("휴학생 환영", "status", ("휴학",)),
        ("휴학 신청 대상자", "status", ("휴학",)),
        ("대학원 설명회 참석 가능한 학생", "status", ("대학원",)),
        ("2학년을 마친 학생", "grade", ("2",)),
        ("3학년부터 신청", "grade", ("3",)),
        ("전 학년 / 4학년 가산점", "grade", ("4",)),
        ("4학년은 신청 불가", "grade", ("4",)),
        ("4학년은 신청 시 사유서 제출", "grade", ("4",)),
        ("1학년 필수 참석", "grade", ("1",)),
        ("3학년 이상 권장", "grade", ("3", "4")),
        ("주로 3~4학년", "grade", ("3", "4")),
        ("모집인원 3명, 4학년 우대", "grade", ("4",)),
        ("대학원생은 이메일로 신청", "status", ("대학원",)),
        ("학사·석사·박사 과정생", "status", ("대학원",)),
        ("대학 및 대학원생", "status", ("대학원",)),
        ("휴학생은 별도 문의", "status", ("휴학",)),
        ("전자공학과 주최", "major", ("전자공학과",)),
        ("전자공학과 사무실 제출", "major", ("전자공학과",)),
        ("정책법학대학 법학부 사무실에서 알려드립니다", "major", ("법학부",)),
    ],
)
def test_wording_that_lets_others_in_is_never_a_no(quote, about, values) -> None:
    who = _read(quote, _said("대상", quote, about, *values))
    for grade in (1, 2, 3, 4):
        for enrollment in ("enrolled", "leave"):
            fit = _fit(who, date(2027, 4, 15), grade=grade, enrollment=enrollment)
            assert fit is not Fit.NO, (quote, grade, enrollment)


def test_a_quote_cut_out_of_a_longer_list_is_not_compared() -> None:
    for body in (
        "대상: 3학년, 4학년 재학생",
        "3학년 재학생 및 4학년 재학생",
        "3학년 | 4학년 재학생",
        "3학년\n4학년 재학생",
        "대상\n- 3학년\n- 4학년 재학생",
        "대상\n· 3학년\n· 4학년 재학생",
        "• 3학년\n• 4학년 재학생",
        "가. 3학년\n나. 4학년 재학생",
        "① 3학년 ② 4학년 재학생",
        "4학년 재학생 혹은 3학년",
        "대상: 3·4학년 재학생",
        "대상: 3/4학년 재학생",
        "3학년 | 10명\n4학년 재학생 | 10명",
        "가. 3학년\n - 평점 3.0 이상\n나. 4학년 재학생",
        "4학년 재학생\n※ 3학년도 신청 가능",
        "4학년 재학생, 3학년도 가능",
        "4학년 재학생\n- 평점 3.0 이상\n학년 무관 지원 가능",
    ):
        who = _read(body, _said("4학년", "4학년 재학생", "grade", "4"))
        assert who.conditions and _fit(who, grade=3) is not Fit.NO, body
    alone = _read(
        "대상\n2. 4학년 재학생\n3. 평점 3.0 이상", _said("4학년", "4학년 재학생", "grade", "4")
    )
    assert _fit(alone, grade=3) is Fit.NO and _fit(alone, grade=4) is Fit.YES


def test_a_new_answer_without_conditions_keeps_the_ones_still_written() -> None:
    older = _read("4학년 재학생", _said("4학년", "4학년 재학생", "grade", "4"))
    filled = EligibilityCriteria(quoted=True, summary_text="새 요약").filled_from(older)
    assert (len(filled.conditions), filled.summary_text) == (1, "새 요약")
    erased = still_quoted(replace(older, ended_quote="모집이 종료되었습니다"), "다시 모집합니다")
    assert erased.conditions == () and erased.ended_quote == ""


def test_grades_split_into_two_conditions_are_not_both_required() -> None:
    body = "2학년 재학생\n그 밖의 안내\n3학년 재학생"
    halves = [_said(f"{g}학년", f"{g}학년 재학생", "grade", g) for g in ("2", "3")]
    assert _fit(_read(body, *halves), grade=2) is not Fit.NO


@pytest.mark.parametrize(
    ("quote", "values"),
    [
        ("공과대학 재학생(건축학과는 5학년까지)", ("공과대학", "건축학과")),
        ("공과대학 전체, 건축학과", ("공과대학", "건축학과")),
        ("인공지능융합대학 및 소프트웨어학부", ("인공지능융합대학", "소프트웨어학부")),
    ],
)
def test_a_college_beside_its_department_still_counts(quote, values) -> None:
    [found] = _read(quote, _said("대상", quote, "major", *values)).conditions
    assert set(found.values) in (set(values), set())


def test_a_forgotten_exception_softens_a_no() -> None:
    body = f"4학년 재학생{FAR}단, 졸업유예자는 학년과 상관없이 지원"
    exception = _said("졸업유예자", "졸업유예자는 학년과 상관없이 지원", role="exception")
    older = _read(body, _said("4학년", "4학년 재학생", "grade", "4"), exception)
    newer = _read(body, _said("4학년", "4학년 재학생", "grade", "4"))
    assert _fit(newer) is Fit.NO
    assert _fit(newer.filled_from(older)) is Fit.CHECK
    lost = replace(EligibilityCriteria(quoted=True, summary_text="새"), lost_exception=True)
    assert lost.filled_from(newer).lost_exception


def test_a_grade_chosen_long_ago_may_have_climbed_twice() -> None:
    who = _read("3학년", _said("3학년", "3학년", "grade", "3"))
    january = date(2028, 1, 10)
    assert _fit(who, january, grade=1, grade_saved_on="2026-12-28") is Fit.CHECK
    assert _fit(who, january, grade=1, grade_saved_on="2027-12-28") is Fit.NO


def test_graduate_school_only_is_still_recognised() -> None:
    for quote in ("일반대학원 재학생", "대학원생(수료생 포함)"):
        values = ("대학원",) if "생(" in quote else ("재학", "대학원")
        who = _read(quote, _said("대학원생", quote, "status", *values))
        assert who.conditions[0].values, quote


def test_one_line_out_of_a_list_never_refuses_the_others() -> None:
    for body, quote, about, value in (
        ("- 재학생\n- 휴학생(복학 예정자)", "휴학생", "status", "휴학"),
        ("대상: 재학생, 대학원생", "대학원생", "status", "대학원"),
        ("- 학부생\n- 대학원생", "대학원생", "status", "대학원"),
        ("학부생 | 50만원\n대학원생 | 100만원", "대학원생", "status", "대학원"),
        (
            "전자공학과 재학생\n※ 타 학과 학생도 신청 가능",
            "전자공학과 재학생",
            "major",
            "전자공학과",
        ),
        ("소프트웨어학부, 전자공학과 학생", "전자공학과 학생", "major", "전자공학과"),
        (
            "- 소프트웨어학부 재학생\n- 전자공학과 재학생",
            "전자공학과 재학생",
            "major",
            "전자공학과",
        ),
    ):
        assert _fit(_read(body, _said("대상", quote, about, value))) is not Fit.NO, body


def test_a_grade_cut_from_a_comma_list_never_refuses() -> None:
    for body, quote, value, mine in (
        ("대상: 2, 3학년 재학생", "3학년 재학생", ("3",), 2),
        ("대상: 2·3학년 재학생", "3학년 재학생", ("3",), 2),
        ("대상: 2, 3, 4학년 재학생", "3, 4학년 재학생", ("3", "4"), 2),
        ("대상: 1/2학년", "2학년", ("2",), 1),
    ):
        who = _read(body, _said("대상", quote, "grade", *value))
        assert _fit(who, grade=mine) is not Fit.NO, body
    whole = _read("대상: 2, 3학년 재학생", _said("2, 3학년", "2, 3학년 재학생", "grade", "2", "3"))
    assert _fit(whole, grade=4) is Fit.NO


def test_a_poster_is_never_sure() -> None:
    raw = _said("4학년", "4학년 재학생", "grade", "4") | {"source": "image"}
    who = ConditionReader("본문", True).read({"conditions": [raw]})
    assert _fit(who, grade=2) is Fit.CHECK


def test_departments_split_into_two_conditions_are_not_both_required() -> None:
    body = "소프트웨어학부 재학생\n그 밖의 안내\n전자공학과 재학생"
    names = ("소프트웨어학부", "전자공학과")
    halves = [_said(name, f"{name} 재학생", "major", name) for name in names]
    assert _fit(_read(body, *halves)) is not Fit.NO


@pytest.mark.parametrize(
    ("body", "quote", "about", "values", "student"),
    [
        ("지원자격: 4학년 재학생", "4학년 재학생", "grade", ("4",), {"grade": 2}),
        (
            "- 재학생\n- 3학년 이상\n- 평점 3.0 이상",
            "3학년 이상",
            "grade",
            ("3", "4"),
            {"grade": 1},
        ),
        ("본교 3~4학년 재학생", "본교 3~4학년 재학생", "grade", ("3", "4"), {"grade": 1}),
        ("전자공학과 재학생", "전자공학과 재학생", "major", ("전자공학과",), {}),
        ("대상: 공과대학 학생\n기간: 3월", "공과대학 학생", "major", ("공과대학",), {}),
        (
            "- 신청 대상: 공과대학 재학생\n- 전공 교육과정과 관련 필수",
            "신청 대상: 공과대학 재학생",
            "major",
            ("공과대학",),
            {},
        ),
        ("대학원생만 지원 가능", "대학원생만 지원 가능", "status", ("대학원",), {}),
        ("일반대학원 석사과정", "일반대학원 석사과정", "status", ("대학원",), {}),
    ],
)
def test_a_clear_condition_still_refuses(body, quote, about, values, student) -> None:
    assert _fit(_read(body, _said("대상", quote, about, *values)), **student) is Fit.NO


def test_an_exception_forgotten_for_one_program_softens_it() -> None:
    who = {"about": About.GRADE, "values": ("4",), "is_sure": True}
    must = [Condition("4학년", program=p, **who) for p in ("가", "나")]
    out = [Condition("예외", Role.EXCEPTION, p) for p in ("가", "나")]
    programs = (Program("가"), Program("나"))
    older = EligibilityCriteria(conditions=(*must, *out), programs=programs, quoted=True)
    newer = EligibilityCriteria(conditions=(*must, out[1]), programs=programs, quoted=True)
    judge = EligibilityJudge(_student(), APRIL)
    assert judge.program(newer.filled_from(older), "가") is Fit.CHECK


def test_an_unlisted_program_does_not_bind_everyone() -> None:
    raw = _said("4학년", "생활비: 4학년", "grade", "4") | {"program": "생활비"}
    assert _read("생활비: 4학년", raw).conditions[0].values == ()


def test_a_department_named_with_its_college_means_the_department() -> None:
    quote = "인공지능융합대학 소프트웨어학부 재학생"
    both = _said("소프트웨어학부", quote, "major", "인공지능융합대학", "소프트웨어학부")
    assert _read(quote, both).conditions[0].values == ("소프트웨어학부",)
    college = "전자정보공과대학 재학생"
    only = _read(college, _said("전자정보공과대학", college, "major", "전자정보공과대학"))
    assert only.conditions[0].values == ("전자정보공과대학",)


def test_conditions_in_an_unread_attachment_stay() -> None:
    who = _read("첨부: 4학년 재학생", _said("4학년", "4학년 재학생", "grade", "4"))
    kept = still_quoted(who, "본문만 읽음", before="예전 본문", saw_everything=False)
    assert len(kept.conditions) == 1
    assert (
        still_quoted(who, "본문만 읽음", before="4학년 재학생", saw_everything=False).conditions
        == ()
    )


@pytest.mark.parametrize(
    ("text", "quote", "kept"),
    [
        ("27년 3월 2학년 진학 예정", "2학년에 진학 예정인 자 (‘27년 3월 진학 기준)", True),
        ("27년 3월 2-1 진학 예정", "2학년 1학기에 진학 예정인 자 (‘27년 3월 진학 기준)", True),
        ("27-1학기 복학 예정", "’27년 1학기 복학예정자", True),
        ("26-2학기 2구간 이하", "‘26년 2학기 학자금 지원구간이 2구간 이하인 자", True),
        ("26-2학기 2구간 이하", "‘27년 2학기 학자금 지원구간이 2구간 이하인 자", False),
        ("3월 2일 수여식 참석", "수여식에 참석할 수 있는 자", False),
        ("재학생 평점 3.5/4.5 이상, 입학예정자 수능 5등급 이내", "평점 3.5/4.5, 수능 5등급", True),
    ],
)  # fmt: skip
def test_true_conditions_are_not_thrown_away(text: str, quote: str, kept: bool) -> None:
    raw = {"text": text, "quote": quote, "role": "must", "about": "other", "source": "body"}
    who = ConditionReader(f"모집 안내 {quote} 끝", saw_images=False).read({"conditions": [raw]})
    assert [c.text for c in who.conditions] == ([text] if kept else [])
    assert who.dropped == (() if kept else (text,))
    assert EligibilityCriteria.from_dict(who.to_dict()).dropped == who.dropped


def test_a_wrong_aside_does_not_take_the_condition_with_it() -> None:
    raw = {"quote": "HSK 4급 이상", "role": "must", "about": "other", "source": "body"}
    said = [raw | {"text": "HSK 4급(영어 강의는 3급)"}, raw | {"text": "HSK 5급(영어는 3급)"}]
    who = ConditionReader("어학 HSK 4급 이상", saw_images=False).read({"conditions": said})
    assert [(c.text, c.is_sure) for c in who.conditions] == [("HSK 4급", False)]
    assert who.dropped == ("HSK 4급(영어 강의는 3급)", "HSK 5급(영어는 3급)")


def test_colleges_that_cannot_both_be_mine_become_one_condition() -> None:
    body = "전자정보공과대학, 인공지능융합대학, 공과대학 재학생 여러분께 안내드립니다"
    colleges = ["전자정보공과대학", "인공지능융합대학", "공과대학"]
    who = _read(body, *(_said(c, body, "major", c) for c in colleges))
    [joined] = who.conditions
    assert joined.text == "전자정보공과대학 · 인공지능융합대학 · 공과대학"
    assert set(joined.values) == set(colleges)
    assert _fit(who, department="전자공학과", college="전자정보공과대학") is Fit.YES
    assert _fit(who, department="법학부", college="정책법학대학") is not Fit.YES

    grades = _read("2학년, 3학년 신청", *(_said(f"{g}학년", f"{g}학년", "grade", g) for g in "23"))
    assert [c.values for c in grades.conditions] == [("2", "3")]


def test_conditions_that_may_hold_together_stay_apart() -> None:
    def texts(body: str, *said: dict) -> list[str]:
        return [c.text for c in _read(body, *said).conditions]

    nested = "전자정보공과대학 전자공학과 학생"
    assert len(texts(nested, *(_said(m, m, "major", m) for m in nested.split()[:2]))) == 2
    double = "주전공 경영학부, 복수전공 법학부"
    first = _said("주전공 경영학부", "주전공 경영학부", "major", "경영학부")
    second = _said("복수전공 법학부", "복수전공 법학부", "major", "법학부")
    assert len(texts(double, first, second)) == 2
    status = [_said("재학생", "재학생", "status", "재학"), _said("2학년", "2학년", "grade", "2")]
    assert len(texts("재학생 2학년", *status)) == 2


def test_an_exception_may_take_its_number_from_another_line() -> None:
    body = "가 구간은 경고제 2회까지 적용\n경고제: 70~80점 미만이면 2회까지 수혜 가능"

    def kept(text: str, role: str) -> bool:
        return bool(_read(body, _said(text, "가 구간은 경고제 2회까지 적용", role=role)).conditions)

    assert kept("가 구간은 80점 미만도 2회 가능", "exception")
    assert not kept("가 구간은 80점 미만도 2회 가능", "must")
    assert not kept("가 구간은 60점 미만도 2회 가능", "exception")


@pytest.mark.parametrize(
    ("text", "quote", "same"),
    [("2027년 입학자", "27년 이상 경력", False), ("2027년 입학자", "27년 입학자", True)],
)
def test_years_of_work_are_not_a_calendar_year(text: str, quote: str, same: bool) -> None:
    assert numbers_come_from(text, quote) is same


def test_an_aside_that_lets_people_in_is_not_cut_off() -> None:
    body = "휴학생 제외, 단 2027-1학기 복학예정자는 신청 가능"
    who = _read(body, _said("휴학생 제외(28-1 복학예정자는 가능)", body, "status", "휴학"))
    assert who.conditions == () and who.lost_exception


def test_a_branch_that_lost_its_condition_does_not_look_open_to_all() -> None:
    names = [{"name": n, "open_to": "관심있는 학생"} for n in ("가", "나")]
    wrong = _said("평점 3.5 이상", "평점 3.0 이상", program="가")
    who = _read("관심있는 학생 평점 3.0 이상", wrong, programs=names)
    assert [p.open_to for p in who.programs] == ["", "관심있는 학생"]


def test_pairs_of_major_and_grade_do_not_fit_the_wrong_student() -> None:
    body = "전자공학과 3학년, 경영학부 4학년 모집"
    pairs = [("전자공학과", "3"), ("경영학부", "4")]
    said = [_said(m, m, "major", m) for m, _ in pairs]
    said += [_said(f"{g}학년", f"{g}학년", "grade", g) for _, g in pairs]
    who = _read(body, *said)
    assert len(who.conditions) == 4
    crossed = {"department": "전자공학과", "college": "전자정보공과대학", "grade": 4}
    assert _fit(who, **crossed) is not Fit.YES


def test_a_course_of_another_department_is_not_an_alternative() -> None:
    course = "소프트웨어학부 전공과목 12학점 이수자"
    college = _said("공과대학 재학생", "공과대학 재학생", "major", "공과대학")
    who = _read(
        f"공과대학 재학생, {course}", college, _said(course, course, "major", "소프트웨어학부")
    )
    assert len(who.conditions) == 2
    main, second = "주전공: 소프트웨어학부", "복수전공: 경영학부"
    said = [
        _said("소프트웨어학부생", main, "major", "소프트웨어학부"),
        _said("경영학부생", second, "major", "경영학부"),
    ]
    assert len(_read(f"{main}, {second}", *said).conditions) == 2


def test_a_wrong_number_in_an_exception_is_not_excused_by_an_age() -> None:
    body = "기초·차상위는 60점 이상이면 지원 가능\n만 70세 미만"
    quote = "기초·차상위는 60점 이상이면 지원 가능"
    who = _read(body, _said("기초·차상위는 70점 이상", quote, role="exception"))
    assert who.conditions == () and who.dropped


def test_a_picture_exception_finds_its_number_in_another_quote() -> None:
    age = {"quote": "만 18세 미만인 자", "text": "만 18세 이상", "role": "must", "source": "image"}
    dance = {"quote": "※ Dance 전공 지원자는 예외", "role": "exception", "source": "image"}

    def texts(said: str) -> list[str]:
        raw = [age | {"about": "other"}, dance | {"about": "other", "text": said}]
        who = ConditionReader("장학생 모집", saw_images=True).read({"conditions": raw})
        return [c.text for c in who.conditions]

    assert texts("Dance 전공은 만 18세 미만도 가능")[-1] == "Dance 전공은 만 18세 미만도 가능"
    assert texts("Dance 전공은 만 16세부터 가능") == ["만 18세 이상"]


def test_the_year_may_stand_in_the_title() -> None:
    def kept(text: str) -> bool:
        said = _said(text, "교수학습센터 AI 프로그램 참여자")
        body = "2026학년도 공모전\n교수학습센터 AI 프로그램 참여자"
        return bool(_read(body, said).conditions)

    assert kept("2026학년도 AI 프로그램 참여자")
    assert not kept("2025학년도 AI 프로그램 참여자")
    assert not kept("AI 프로그램 2026회 참여자")


def test_a_year_or_a_day_from_elsewhere_does_not_replace_the_quoted_one() -> None:
    body = "공고일 2026년 12월\n2027학년도 신입생\n서류는 1/10까지 내면 가능\n다른 행사 1월 5일"
    assert _read(body, _said("2026학년도 신입생", "2027학년도 신입생")).conditions == ()
    quote = "서류는 1/10까지 내면 가능"
    late = _said("1/20까지 서류를 내면 가능", quote, role="exception")
    assert _read(body, late).conditions == ()
    right = _said("1/10까지 서류를 내면 가능", quote, role="exception")
    assert len(_read(body, right).conditions) == 1


def test_days_written_with_dots_are_not_decimals() -> None:
    def kept(text: str, quote: str, body: str = "") -> bool:
        return bool(_read(f"{body}\n{quote}", _said(text, quote)).conditions)

    age = "연 령 (‘27.2.28. 기준) 만 25세 이하"
    assert kept("고졸, 27.2.28. 기준 만 25세 이하", f"고졸 {age}")
    assert not kept("고졸, 27.2.28. 기준 만 35세 이하", f"고졸 {age}")
    assert not kept("고졸, 26.2.28. 기준 만 25세 이하", f"고졸 {age}")

    college, day = "인문사회과학대학 재학생", "2027. 2. 18.(목) 10:00"
    assert kept("2.18은 인문사회과학대학 재학생", college, day)
    assert not kept("2.19는 인문사회과학대학 재학생", college, day)
    assert not kept("평점 3.5는 넘어야 함", "평점 3.0은 넘어야 함")


def test_a_grade_point_is_never_taken_for_a_day() -> None:
    def kept(text: str, quote: str, body: str) -> bool:
        return bool(_read(f"{body}\n{quote}", _said(text, quote)).conditions)

    low, high = "가 유형: 평점 3.0(4.5 만점) 이상", "나 유형: 평점 3.5(4.5 만점) 이상"
    assert not kept("평점 3.5(4.5 만점) 이상", low, high)
    assert not kept(
        "직전학기 평점 3.5는 넘어야 함", "직전학기 평점 2.5 이상", "전체 평점 3.5 이상 우대"
    )
    assert not kept("3.5는 넘어야 함", "직전학기 평점 2.5 이상", "전체 평점 3.5 이상 우대")


@pytest.mark.parametrize("text", ["2027.2.28. 기준", "27년 2월 28일 기준", "27.2.28. 기준"])
def test_short_and_long_years_are_the_same_day(text: str) -> None:
    assert numbers_come_from(text, "연령(27.2.28. 기준)")


def _duties(body: str, *said: tuple[str, str], saw_images: bool = False, source: str = "body"):
    raw = [{"text": text, "quote": quote, "source": source} for text, quote in said]
    who = ConditionReader(body, saw_images=saw_images).read({"duties": raw})
    return [d.text for d in who.duties], who.dropped


def test_warnings_are_not_thrown_away_without_a_word() -> None:
    quote = "아래 지정일에 소속 학과 전공 교과목과 전체 교양 교과목만 신청할 수 있습니다."
    body = f"가. 2~4학년 학과별 수강신청\n{quote}\n16호점 사용료 3,770,550원"
    said = ("2~4학년 지정일엔 소속 전공·교양만", quote)
    rent = ("16호점 사용료 3,770,550원", "사용료 3,770,550원")
    wrong = ("9호점 사용료 3,770,550원", "사용료 3,770,550원")
    assert _duties(body, said, rent, wrong) == ([said[0], rent[0]], (wrong[0],))


def test_a_pause_written_with_dots_and_hours_is_kept() -> None:
    quote = "※ 접수중단 기간 : ‘26. 12. 31.(목) 18:00 ~ ‘27. 1. 4.(월) 09:00"
    pause, wrong = "12.31 18시~1.4 9시 접수·취소 중단", "12.30 18시~1.4 9시 접수·취소 중단"
    kept, lost = _duties("", (pause, quote), (wrong, quote), saw_images=True, source="image")
    assert (kept, lost) == ([pause], (wrong,))


@pytest.mark.parametrize(
    ("quote", "elsewhere", "right", "wrong"),
    [
        ("수강료 20만원", "장학금 30만원", "수강료 20만원", "수강료 30만원"),
        ("3회 이상 결석하면 불가", "교육은 주 2회", "3회 결석하면 불가", "2회 결석하면 불가"),
        ("중도 포기 시 50% 반환", "출석 80%", "중도 포기하면 50% 반환", "중도 포기하면 80% 반환"),
        ("2. 3.까지 방문 제출", "신청 2. 5. 시작", "2.3까지 방문 제출", "2.5까지 방문 제출"),
        ("2027. 2. 3. ~ 2. 9. 접수", "발표 2. 5.", "2월 3일부터 접수", "2월 5일부터 접수"),
    ],
)  # fmt: skip
def test_a_warning_keeps_the_number_of_its_own_line(
    quote: str, elsewhere: str, right: str, wrong: str
) -> None:
    kept, lost = _duties(f"{elsewhere}\n{quote}", (right, quote), (wrong, quote))
    assert (kept, lost) == ([right], (wrong,))


def test_numbers_side_by_side_in_a_table_are_not_joined() -> None:
    row = "65기 전기/계장 ‘26.12.22~’27.2.26 240명 집체"
    assert _duties(row, ("정원 240명", row)) == (["정원 240명"], ())


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("이메일([이메일])로 제출", "이메일로 제출"),
        ("전자우편 [이메일]로 제출", "이메일로 제출"),
        ("문의 우양재단 [이메일], 02-333-1287", "문의 우양재단, 02-333-1287"),
        ("문의: 051)503-0341 / [이메일]", "문의: 051)503-0341"),
        ("문의: 운영사무국([이메일])", "문의: 운영사무국"),
        ("문의 [이메일]", ""),
        ("이메일로 제출", "이메일로 제출"),
        ("이메일", "이메일"),
    ],
)
def test_a_hidden_mail_address_leaves_no_gap(text: str, shown: str) -> None:
    assert _short(text, 120) == shown
