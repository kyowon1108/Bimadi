"""누가 되는지: 원문에 적힌 조건만 남기고, 분명할 때만 안 된다고 한다."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from app.adapters.ai.condition_reader import ConditionReader
from app.domain.eligibility import (
    About,
    Condition,
    Duty,
    EligibilityCriteria,
    EligibilityJudge,
    Fit,
    Program,
    Role,
)
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice, NoticePurpose
from tests.support.people import student as _student

IN_TERM = date(2027, 4, 15)
WINTER = date(2026, 12, 27)


SURE = {"is_sure": True}


def _grade(*values: str, **changes: object) -> Condition:
    return Condition("학년 조건", about=About.GRADE, values=values, **(SURE | changes))  # type: ignore[arg-type]


def _status(*values: str, **changes: object) -> Condition:
    return Condition("상태 조건", about=About.STATUS, values=values, **(SURE | changes))  # type: ignore[arg-type]


def _major(*values: str, **changes: object) -> Condition:
    return Condition("학과 조건", about=About.MAJOR, values=values, **(SURE | changes))  # type: ignore[arg-type]


EXCLUDED = {"role": Role.EXCLUDE}


@pytest.mark.parametrize(
    ("condition", "student", "today", "fit"),
    [
        (_grade("2", "3"), {}, IN_TERM, Fit.YES),
        (_grade("3", "4"), {}, IN_TERM, Fit.NO),
        (_grade("3", "4"), {"grade": 0}, IN_TERM, Fit.CHECK),
        (_grade("3", "4"), {"grade": 5}, IN_TERM, Fit.CHECK),
        # 겨울의 2학년은 3월에 3학년이다. 지금 학년인지 새 학년인지 모른다
        (_grade("2"), {}, WINTER, Fit.CHECK),
        (_grade("3", "4"), {}, WINTER, Fit.CHECK),
        (_grade("4"), {"grade": 1}, WINTER, Fit.NO),
        (_grade("2", "3", "4"), {}, WINTER, Fit.YES),
        # 이번 학년도를 적었으면 겨울에도 지금 학년이다. 새 학년도거나 두 해를 적었으면 모른다
        (_grade("3", "4", quote="2026학년도 3학년/4학년 대상"), {}, WINTER, Fit.NO),
        (_grade("3", "4", quote="2026학년도 3학년/4학년 대상"), {}, date(2027, 2, 20), Fit.NO),
        (_grade("2", quote="2026학년도 2학년 대상"), {}, WINTER, Fit.YES),
        (_grade("3", "4", quote="2027학년도 3학년/4학년 대상"), {}, WINTER, Fit.CHECK),
        (_grade("3", "4", quote="2026학년도 모집, 2027학년도 3~4학년"), {}, WINTER, Fit.CHECK),
        # `새 2학년`은 지금 2학년이 아니다
        (_grade("2", is_now=False), {}, IN_TERM, Fit.CHECK),
        (_grade("4", is_now=False), {"grade": 1}, IN_TERM, Fit.NO),
        (_status("재학"), {}, WINTER, Fit.YES),
        # 휴학생도 다음 학기에 복학하면 재학생 자격으로 신청한다
        (_status("재학"), {"enrollment": "leave"}, WINTER, Fit.CHECK),
        (_status("재학", is_now=False), {}, WINTER, Fit.CHECK),
        (_status("재학"), {"enrollment": ""}, WINTER, Fit.CHECK),
        (_status("휴학", **EXCLUDED), {"enrollment": "leave"}, WINTER, Fit.NO),
        (_status("휴학", **EXCLUDED), {}, WINTER, Fit.YES),
        (_status("휴학", is_now=False, **EXCLUDED), {"enrollment": "leave"}, WINTER, Fit.CHECK),
        (_status("휴학"), {}, WINTER, Fit.NO),
        (_status("대학원"), {}, WINTER, Fit.NO),
        (_major("소프트웨어학부"), {}, WINTER, Fit.YES),
        (_major("인공지능융합대학"), {}, WINTER, Fit.YES),
        (_major("법학부"), {}, WINTER, Fit.NO),
        (_major("법학부"), {"second_department": "법학부"}, WINTER, Fit.CHECK),
        (_major("법학부"), {"department": "", "college": ""}, WINTER, Fit.CHECK),
        (Condition("직전 학기 80점 이상"), {}, WINTER, Fit.CHECK),
    ],
)
def test_no_is_said_only_when_it_is_certain(
    condition: Condition, student: dict, today: date, fit: Fit
) -> None:
    assert EligibilityJudge(_student(**student), today).condition(condition) is fit


def test_an_exception_turns_no_into_check() -> None:
    senior = _grade("4")
    judge = EligibilityJudge(_student(), IN_TERM)
    assert judge.overall(EligibilityCriteria(conditions=(senior,))) is Fit.NO
    excused = Condition("건축학과는 3학년도 가능", Role.EXCEPTION)
    who = EligibilityCriteria(conditions=(senior, excused))
    assert judge.overall(who) is Fit.CHECK
    [block] = judge.to_dict(who)["programs"]  # type: ignore[misc]
    assert block["conditions"][0]["fit"] == "check"
    assert block["exceptions"] == ["건축학과는 3학년도 가능"]


def test_one_program_does_not_close_the_whole_notice() -> None:
    who = EligibilityCriteria(
        conditions=(_grade("4", program="생활비"), _grade("2", program="기숙사"), _status("재학")),
        programs=(Program("생활비", "월 50만원"), Program("기숙사")),
    )
    judge = EligibilityJudge(_student(), IN_TERM)
    assert judge.overall(who) is Fit.YES
    shared, living, dorm = judge.to_dict(who)["programs"]  # type: ignore[misc]
    assert (shared["name"], len(shared["conditions"])) == ("", 1)  # 모두의 조건은 한 번만 적는다
    assert (living["benefit_text"], living["fit"], dorm["fit"]) == ("월 50만원", "no", "yes")


def test_an_old_analysis_never_says_no_by_grade() -> None:
    """예전 분석의 학년에는 프로그램마다 다른 학년과 진학할 학년이 섞여 있다."""
    old = EligibilityCriteria(grades=(3, 4), tags=("새 3학년", "평점 3.0 이상"))
    judge = EligibilityJudge(_student(), IN_TERM)
    assert judge.overall(old) is Fit.CHECK
    [block] = judge.to_dict(old)["programs"]  # type: ignore[misc]
    assert [(c["text"], c["fit"]) for c in block["conditions"]] == [
        ("새 3학년", "check"),
        ("평점 3.0 이상", "check"),
    ]
    assert judge.overall(EligibilityCriteria(grad_only=True)) is Fit.NO
    assert EligibilityCriteria.from_dict(old.to_dict()) == old


BODY = """지원 대상: 국내 대학 재학생 2학년 이상, 직전 학기 80점 이상
단, 기초/차상위는 70점 이상 / 휴학생은 지원 불가(현재 재학생 기준)
생활비: 새 2학년(2027년 3월 진학 기준)
장학 행사에 불참 시 선발 취소, 수여식 2027.02.17.(수)"""


def _raw(text: str, quote: str, **changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "text": text,
        "quote": quote,
        "source": "body",
        "role": "must",
        "program": "",
        "about": "other",
        "values": [],
        "when": "now",
    }
    return base | changes


def _read(*conditions: dict, saw_images: bool = False, **rest: object) -> EligibilityCriteria:
    return ConditionReader(BODY, saw_images).read({"conditions": list(conditions)} | rest)


def test_only_quoted_conditions_survive() -> None:
    who = _read(
        _raw("직전 학기 80점 이상", "직전 학기 80점 이상"),
        _raw("직전 학기 90점 이상", "직전 학기 80점 이상"),  # 숫자를 바꿔 옮겼다
        _raw("토익 800점 이상", "토익 800점 이상인 자"),  # 원문에 없다
        _raw("기초·차상위는 70점", "단, 기초/차상위는 70점 이상", role="exception"),
        _raw("포스터의 조건", "만 19세 이상", source="image"),  # 그림을 보내지 않았다
        _raw("가" * 121, "직전 학기 80점 이상"),
    )
    assert [(c.text, c.role) for c in who.conditions] == [
        ("직전 학기 80점 이상", Role.MUST),
        ("기초·차상위는 70점", Role.EXCEPTION),
    ]
    seen = _read(_raw("만 19세 이상", "만 19세 이상", source="image"), saw_images=True)
    assert [c.from_image for c in seen.conditions] == [True]


def test_values_are_compared_only_when_the_quote_says_them() -> None:
    who = _read(
        _raw("2학년 이상", "재학생 2학년 이상", about="grade", values=["2", "3", "4"]),
        _raw("2학년", "재학생 2학년 이상", about="grade", values=["1"]),
        _raw(
            "휴학생 제외",
            "휴학생은 지원 불가(현재 재학생 기준)",
            role="exclude",
            about="status",
            values=["휴학"],
        ),
        _raw("타 대학 학과", "국내 대학 재학생", about="major", values=["없는학과"]),
    )
    assert [(c.about, c.values, c.is_now) for c in who.conditions] == [
        (About.GRADE, ("2", "3", "4"), True),
        (About.OTHER, (), True),
        (About.STATUS, ("휴학",), True),
        (About.OTHER, (), True),
    ]


def test_a_grade_after_the_new_year_is_not_about_now() -> None:
    quote = "새 2학년(2027년 3월 진학 기준)"
    [found] = _read(_raw("새 2학년", quote, about="grade", values=["2"])).conditions
    assert (found.values, found.is_now) == (("2",), False)


def test_duties_and_the_end_need_the_same_proof() -> None:
    missed = {"text": "2/17 수여식 불참 시 취소", "quote": "장학 행사에 불참 시 선발 취소"}
    made_up = {"text": "2/18 수여식 불참 시 취소", "quote": "장학 행사에 불참 시 선발 취소"}
    who = _read(duties=[missed, made_up], ended_quote="모집이 종료되었습니다")
    assert who.duties == (Duty("2/17 수여식 불참 시 취소", "장학 행사에 불참 시 선발 취소"),)
    assert who.ended_quote == ""
    body = "조사 기간: 12. 8 ~ 12. 31\n설문이 종료되었습니다. 접수 종료 후 발표"
    reader = ConditionReader(body, False)
    assert reader.read({"ended_quote": "설문이 종료되었습니다."}).ended_quote
    assert not reader.read({"ended_quote": "접수 종료 후 발표"}).ended_quote


def test_a_notice_that_says_it_ended_is_closed() -> None:
    notice = Notice(
        id="n",
        source_board="b",
        board_label="",
        department="입학처",
        college="",
        title="설문조사",
        summary="",
        body_text="",
        source_url="https://www.kw.ac.kr/",
        posted_at="2026-12-08",
        updated_at="2026-12-08",
        purpose=NoticePurpose.LIFE,
        deadlines=(DeadlineSpec("신청", DeadlineKind.APPLY, "2026-12-31"),),
        eligibility=EligibilityCriteria(ended_quote="설문이 종료되었습니다."),
    )
    now = datetime(2026, 12, 27, 12, 0)
    assert notice.is_closed(now) and notice.open_deadlines(now) == []
    assert notice.to_summary_dict(now)["open_deadline_count"] == 0
    assert notice.share_text(now).startswith("마감")


def test_private_contacts_in_quotes_are_hidden() -> None:
    who = EligibilityCriteria(
        conditions=(Condition("전화 접수", quote="010-1234-5678로 접수"),),
        programs=(Program("가", "010-1234-5678"), Program("나")),
        duties=(Duty("확인 전화", quote="010-1234-5678"),),
        quoted=True,
    )
    hidden = who.map_text(lambda text: text.replace("010-1234-5678", "[연락처]"))
    assert "1234" not in str(hidden.to_dict())
    assert EligibilityCriteria.from_dict(hidden.to_dict()) == hidden
