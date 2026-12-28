"""상황별 순서가 지금 날짜를 찾고, 답이 바뀌면 옮긴 모양을 쓰지 않는다."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.app_factory import create_app
from app.config import AppConfig
from app.domain.campus import AcademicEvent
from app.domain.journeys import Case, Journey, Step
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice
from app.domain.periods import Mention, Period, PeriodFinder, When
from app.domain.student import StudentProfile
from app.domain.themes import BY_ID, MORE_BY_ID
from app.seed.guide import _read, journeys, shape_of
from app.services.guide_service import GuideService
from tests.fixtures import build_sample_notices

NOW = datetime(2026, 12, 27, 9)
EVENTS = [
    AcademicEvent("2026-08-03", "2026-08-31", "2026학년도 2학기 복학신청"),
    AcademicEvent("2027-02-01", "2027-02-26", "2027학년도 1학기 복학신청"),
    AcademicEvent("2027-02-15", "2027-02-26", "2027학년도 1학기 등록"),
    AcademicEvent("2027-02-18", "2027-02-23", "2027학년도 1학기 수강신청"),
    AcademicEvent("2027-08-02", "2027-08-31", "2학기 복학신청"),
    AcademicEvent("2027-08-17", "2027-08-20", "2학기 수강신청"),
]
ALL = [j for theme in (*BY_ID, *MORE_BY_ID) for j in journeys().of_theme(theme)]


def _notice(title: str, *deadlines: DeadlineSpec) -> Notice:
    base = build_sample_notices()[0]
    return replace(base, id=title, title=title, apply_method="", deadlines=deadlines)


def _apply(label: str, start: str | None, end: str, quote: str = "") -> DeadlineSpec:
    return DeadlineSpec(label, DeadlineKind.APPLY, end, start, evidence_quote=quote)


# 2027학년도 1학기 수강신청 공고에 적힌 그대로다
ENROLL = _notice(
    "2027학년도 1학기 수강신청 공고",
    _apply(
        "2~4학년(AI·공대·인문·경영)",
        "2027-02-18T10:00",
        "2027-02-18T15:00",
        "인공지능융합대학, 공과대학, 인문사회과학대학, 경영대학",
    ),
    _apply(
        "2~4학년(전자·자연·정법·참빛)",
        "2027-02-19T10:00",
        "2027-02-19T15:00",
        "전자정보공과대학, 자연과학대학, 정책법학대학, 참빛인재대학",
    ),
    _apply("1학년", "2027-02-22T10:00", "2027-02-22T15:00"),
    _apply("전체 학생·편입생", "2027-02-23T10:00", "2027-02-23T15:00"),
    _apply("추가 신청(복학·미신청자)", "2027-02-24T10:00", "2027-02-26T15:00"),
    _apply("수강 정정", "2027-03-02T10:00", "2027-03-08T17:00"),
    _apply("폐강과목 수강정정", "2027-03-11T13:00", "2027-03-12T17:00"),
)


def _find(
    when: When | None, *notices: Notice, now: datetime = NOW, college: str = "", grade: int = 0
) -> Period | None:
    return PeriodFinder(notices, EVENTS, now, college, grade).find(when)


def _hero(key: str) -> When | None:
    found = journeys().get(key)
    assert found is not None
    return found.when


def _step(key: str, title: str) -> When | None:
    found = journeys().get(key)
    assert found is not None
    return next(s.when for s in found.steps if s.title == title)


def test_the_next_term_is_found_not_the_past_one() -> None:
    found = _find(When(calendar="복학신청"))
    assert found is not None
    assert (found.starts_at, found.ends_at) == ("2027-02-01", "2027-02-26")


def test_the_calendar_fills_in_the_opening_day_only_when_the_end_agrees() -> None:
    when = When(notice="복학 일정", deadline="복학 신청", calendar="복학신청")
    same = _find(when, _notice("복학 일정 안내", _apply("복학신청", None, "2027-02-26")))
    other = _find(when, _notice("복학 일정 안내", _apply("복학신청", None, "2027-02-20")))
    assert same is not None and same.starts_at == "2027-02-01"
    assert other is not None and (other.starts_at, other.ends_at) == ("", "2027-02-20")


def test_the_same_name_wins_and_other_notices_are_not_joined() -> None:
    one = _notice(
        "휴학 안내 하나",
        _apply("추가 신청", "2027-01-02", "2027-01-03"),
        _apply("신청", "2027-02-01", "2027-02-05"),
    )
    other = _notice("휴학 안내 둘", _apply("추가 신청", "2027-03-01", "2027-03-05"))
    named = _find(When(notice="휴학 안내", deadline="신청"), one, other)
    assert named is not None and named.starts_at == "2027-02-01"
    added = _find(When(notice="휴학 안내", deadline="추가신청"), one, other)
    assert added is not None and (added.ends_at, added.parts) == ("2027-01-03", ())


def test_each_college_keeps_its_own_registration_day() -> None:
    """하루씩 갈린 날을 이틀로 합치면 공대 학생이 내일도 된다고 읽는다."""
    split = _find(_hero("enroll/apply"), ENROLL)
    assert split is not None
    assert [(p.name, p.ends_at[:10]) for p in split.parts] == [
        ("AI·공대·인문·경영", "2027-02-18"),
        ("전자·자연·정법·참빛", "2027-02-19"),
    ]
    assert split.deadline == ""  # 어느 학과의 마감인지는 학생이 고른다

    fresh = _find(_hero("enroll/apply"), ENROLL, college="공과대학", grade=1)
    assert fresh is not None and fresh.ends_at == "2027-02-22T15:00"  # 선배의 날이 아니라 제 날

    mine = _find(_hero("enroll/apply"), ENROLL, college="공과대학", grade=2)
    assert mine is not None and mine.parts == () and mine.deadline.startswith("2~4학년(AI")
    assert (mine.starts_at, mine.ends_at) == ("2027-02-18T10:00", "2027-02-18T15:00")

    left = _find(_hero("enroll/apply"), ENROLL, now=datetime(2027, 2, 18, 16))
    assert left is not None and left.ends_at[:10] == "2027-02-19"
    assert left.note == "전자·자연·정법·참빛"


@pytest.mark.parametrize(
    ("now", "day", "note"),
    [
        (datetime(2027, 2, 20), "2027-02-22", "1학년"),
        (datetime(2027, 2, 22, 16), "2027-02-23", "전체 학생·편입생"),
        (datetime(2027, 2, 24), "2027-02-26", "추가 신청"),
        (datetime(2027, 3, 13), "2027-08-20", ""),
    ],
)
def test_after_one_day_the_next_one_is_shown(now: datetime, day: str, note: str) -> None:
    """이번 학기에 남은 날이 있는데 다음 학기로 건너뛰면 추가 신청을 놓친다."""
    found = _find(_hero("enroll/apply"), ENROLL, now=now)
    assert found is not None and (found.ends_at[:10], found.note) == (day, note)


def test_an_unknown_name_leaves_a_blank_not_the_next_term() -> None:
    """추가 신청의 이름은 공지마다 다르다. 못 알아보면 틀린 날 대신 비운다."""
    odd = _notice(
        "수강신청 공고",
        _apply("2~4학년", "2027-02-18", "2027-02-19"),
        _apply("늦은 사람", "2027-02-24", "2027-02-26"),
    )
    assert _find(_hero("enroll/apply"), odd, now=datetime(2027, 2, 24)) is None


def test_split_days_of_another_notice_are_not_joined() -> None:
    other = replace(ENROLL, id="학과 공지")
    split = _find(_hero("enroll/apply"), ENROLL, other)
    assert split is not None and len(split.parts) == 2


def test_a_finished_day_does_not_return_from_the_calendar() -> None:
    """학사일정은 2월 18~23일을 `수강신청` 하나로 적는다."""
    step = _step("enroll/apply", "2~4학년 신청")
    assert _find(step, ENROLL, now=datetime(2027, 2, 19, 16)) is None
    assert _find(step, now=datetime(2027, 2, 19, 16)) is not None


def test_other_departments_have_their_own_day() -> None:
    fresh = _find(_step("enroll/apply", "1학년 신청"), ENROLL)
    others = _find(_step("enroll/apply", "타 학과 과목 신청"), ENROLL)
    assert fresh is not None and fresh.ends_at[:10] == "2027-02-22"
    assert others is not None and others.ends_at[:10] == "2027-02-23"


def test_a_closed_class_is_not_the_change_period() -> None:
    change = _hero("enroll/change")
    found = _find(change, ENROLL)
    assert found is not None and found.deadline == "수강 정정"
    renamed = _notice(
        "수강신청 공고",
        _apply("수강신청 변경", "2027-03-02", "2027-03-08"),
        _apply("폐강과목 수강정정", "2027-03-11", "2027-03-12"),
    )
    again = _find(change, renamed)
    assert again is not None and again.deadline == "수강신청 변경"


def test_choosing_a_workplace_is_not_applying_for_the_scholarship() -> None:
    workplace = _notice(
        "국가근로장학금(사업) 신청자 대상 희망근로기관(근로지) 신청 안내",
        _apply("신청", "2027-02-04", "2027-02-10"),
    )
    assert _find(_hero("earn/work"), workplace) is None
    found = _find(_step("earn/work", "근로지 신청"), workplace)
    assert found is not None and found.ends_at == "2027-02-10"


def test_a_date_for_a_few_does_not_replace_the_one_for_everyone() -> None:
    """복학생만의 날과 합쳐 `11.24 ~ 2.1`, `오늘`로 보이던 것(공지 53720)."""
    title = "2027학년도 1학기 국가장학금 1차 신청 안내"
    notice = _notice(
        title,
        _apply("1차 신청", "2026-11-24T09:00", "2027-01-07T18:00"),
        _apply("우선감면 희망 복학생 복학 신청", None, "2027-02-01"),
    )
    for when in (_hero("tuition/national"), _step("tuition/national", "1차 신청")):
        found = _find(when, notice)
        assert found is not None
        assert (found.starts_at, found.ends_at) == ("2026-11-24T09:00", "2027-01-07T18:00")
        assert found.parts == ()


def test_the_second_round_is_named() -> None:
    second = _notice("국가장학금 2차 신청 안내", _apply("신청", "2027-02-03", "2027-03-17"))
    found = _find(_hero("tuition/national"), second)
    assert found is not None and found.note == "2차"


HWADO, HWADO_STEP = "화도 및 동해장학금", "화도·동해장학금 신청"


@pytest.mark.parametrize("label", ["신청", "1차 신청", "화도·동해장학금 1차 신청"])
@pytest.mark.parametrize(
    "title", [f"{HWADO} 1차 신청 안내", "화도/동해장학금 1차 신청 안내", f"{HWADO} 신청 안내"]
)
def test_the_school_scholarship_opens_when_its_first_notice_comes(title: str, label: str) -> None:
    """지난 5년의 제목은 모두 `화도 및 동해장학금 1차 신청 안내`였다."""
    notice = _notice(f"2026학년도 1학기 {title}", _apply(label, "2026-01-05T09:00", "2026-02-02"))
    found = _find(_step("tuition/campus", HWADO_STEP), notice, now=datetime(2025, 12, 31, 10))
    assert found is not None
    assert (found.starts_at, found.ends_at, found.note) == (
        "2026-01-05T09:00",
        "2026-02-02",
        "화도·동해",
    )


@pytest.mark.parametrize(
    ("title", "note"),
    [
        (f"2026학년도 1학기 {HWADO} 2차 신청 안내", "화도·동해 2차"),
        (f"2024학년도 2학기 {HWADO} 2차 신청기간 연장 안내", "화도·동해 2차"),
        (f"2025학년도 1학기 {HWADO} 추가 신청 안내", "화도·동해 추가"),
        ("2026학년도 2학기 화도/동해/대응 장학금 지급 (예정)안내", None),
        ("2026학년도 1학기 성적우수 및 프론티어장학금 신청 안내", None),
        ("2026학년도 1학기 제2차 주거안정장학금 신청 및 우선지원/지급제외 기준 안내", None),
        ("2026학년도 교비근로장학(교내아르바이트)사업 신청 안내", None),
    ],
)
def test_a_later_round_is_named_and_other_scholarships_are_left_out(
    title: str, note: str | None
) -> None:
    notice = _notice(title, _apply("신청", "2026-05-01", "2026-05-18"))
    found = _find(_step("tuition/campus", HWADO_STEP), notice, now=datetime(2026, 5, 1))
    assert (found.note if found else None) == note


def test_the_first_round_comes_before_the_second() -> None:
    step = _step("tuition/campus", HWADO_STEP)
    first = _notice(f"{HWADO} 1차 신청 안내", _apply("신청", "2027-01-04", "2027-02-01"))
    second = _notice(f"{HWADO} 2차 신청 안내", _apply("신청", "2026-12-28", "2027-01-10"))
    found = _find(step, second, first)
    assert found is not None and (found.ends_at, found.note) == ("2027-02-01", "화도·동해")


def test_a_deadline_ends_at_its_hour() -> None:
    first = _notice("국가장학금 1차 신청 안내", _apply("신청", None, "2027-01-07T18:00"))
    hero = _hero("tuition/national")
    assert _find(hero, first, now=datetime(2027, 1, 7, 17)) is not None
    assert _find(hero, first, now=datetime(2027, 1, 7, 19)) is None


def test_the_day_to_take_it_back_is_not_the_day_to_apply() -> None:
    notice = _notice("졸업연기 안내", _apply("졸업연기 취소", None, "2026-12-28"))
    assert _find(When(notice="졸업연기", deadline="졸업연기"), notice) is None
    undo = _find(When(notice="졸업연기", deadline="졸업연기 취소"), notice)
    assert undo is not None and undo.ends_at == "2026-12-28"


def test_no_date_is_invented() -> None:
    assert _find(None) is None
    assert _find(When(notice="국가장학금", deadline="신청")) is None


def test_a_finished_step_does_not_borrow_the_next_term() -> None:
    """복학은 2월 26일까지인데 다음 단계인 수강신청이 8월로 나오면 두 학기가 섞인다."""
    returning = journeys().get("leave/return")
    assert returning is not None
    step = next(s for s in returning.steps if s.title == "수강신청")
    finder = PeriodFinder([], EVENTS, datetime(2027, 2, 24))
    lead = Period("2027-02-01", "2027-02-26", "n1")
    assert finder.find(step.when) is not None
    assert GuideService._step_period(step, finder, lead) is None
    assert GuideService._step_period(step, finder, None) is not None


def test_every_theme_has_situations_and_links_lead_somewhere() -> None:
    assert {j.theme for j in ALL} >= set(BY_ID)
    assert len({j.key for j in ALL}) == len(ALL)
    for j in ALL:
        assert 2 <= len(j.steps) <= 5, j.key
        assert j.big, j.key  # 날짜를 못 찾는 때에도 카드가 비지 않는다
        for step in j.steps:
            assert not step.guide or journeys().get(step.guide), (j.key, step.guide)


def test_situations_never_write_a_date() -> None:
    """해마다 쓰는 글이다. 날짜는 공지와 학사일정에서만 온다."""
    dated = re.compile(r"20\d\d|\d{1,2}월\s*\d{1,2}일|[12]학기")
    for j in ALL:
        said = [j.label, j.big, j.small, *j.warn, *(s.text for s in j.steps)]
        said += [c.then for c in j.cases]
        assert not [t for t in said if dated.search(t)], j.key


@pytest.mark.parametrize(
    ("title", "key"),
    [
        ("2027학년도 1학기 복학 일정 및 절차 안내 공고", "leave/return"),
        ("2027학년도 1학기 국가장학금 1차 신청 안내", "tuition/national"),
        ("2027학년도 1학기 국가근로장학금(사업) 장학생 선발 확정 안내", "earn/work"),
        ("모우먼트 기자단 2기 모집", ""),
    ],
)
def test_a_notice_opens_its_situation(title: str, key: str) -> None:
    found = journeys().for_notice(title)
    assert (found.key if found else "") == key


def test_a_changed_answer_goes_back_to_the_original_text() -> None:
    shapes = _read("answer_shapes.json")
    question_id, shape = next(iter(shapes.items()))
    assert shape_of(question_id, shape["of"]) is not None
    assert shape_of(question_id, "다른 글") is None


def test_every_shape_was_made_from_the_answer_it_goes_with() -> None:
    """답만 고치고 지문을 잊으면 한눈에 보는 모양이 조용히 사라진다."""
    shapes, answers = _read("answer_shapes.json"), _read("checked_answers.json")
    for question_id in shapes.keys() & answers.keys():
        a = answers[question_id]
        said = [a["conclusion"], *a["paragraphs"], *a["conditions"], a["how_to"], a["differs"]]
        mark = hashlib.sha256("\n".join(said).encode()).hexdigest()[:16]
        assert shapes[question_id]["of"] == mark, question_id


def test_the_words_to_ask_with_go_with_the_answer_too() -> None:
    """전화나 메일로 물을 글도 답의 지문을 갖고 있다. 답만 고치면 글이 조용히 사라진다."""
    asks, shapes = _read("asks.json"), _read("answer_shapes.json")
    assert asks
    assert [i for i, ask in asks.items() if ask["of"] != shapes[i]["of"]] == []


@pytest.mark.parametrize("name", ["answer_shapes.json", "checked_answers.json", "journeys.json"])
def test_the_guide_does_not_show_mail_addresses(name: str) -> None:
    """학교는 메일 주소를 자동으로 모으는 것을 거부한다. 주소가 적힌 쪽을 링크로 연다."""
    said = json.dumps(_read(name), ensure_ascii=False)
    assert re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", said) == []


def test_a_step_leads_to_the_next_one() -> None:
    book = journeys()
    leave = book.get("leave/return")
    assert leave is not None
    assert [leave.step_of(s.question) for s in leave.steps][:2] == [0, 1]
    assert leave.step_of("없는 질문") == -1


def test_shapes_keep_to_the_agreed_forms() -> None:
    for question_id, s in _read("answer_shapes.json").items():
        assert s["short"], question_id
        assert s["figure"] is None or s["figure"]["kind"] in {"table", "scale", "facts"}
        assert "AI" not in s["short"], question_id


def test_the_theme_answers_with_situations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {"DATA_DIR": str(tmp_path), "TESTING": "1", "SYNC_ENABLED": "false"}.items():
        monkeypatch.setenv(name, value)
    with TestClient(create_app(AppConfig.from_env())) as client:
        found = client.get("/api/v1/themes/leave").json()
        assert [s["id"] for s in found["situations"]] == [
            "return",
            "leave",
            "army",
            "other",
            "readmit",
        ]
        first = found["situations"][0]
        assert first["steps"][0]["title"] and json.dumps(first)
        assert client.get("/api/v1/themes/campus").json()["situations"] == []


def test_each_situation_shows_its_own_notices_and_none_is_lost() -> None:
    titles = {
        "a": "2027학년도 1학기 국가장학금 1차 신청 안내",
        "b": "2027년 우양재단 신규 장학생 모집 안내",
        "c": "2027-1학기 재학생 등록금 분할 납부 안내",
        "d": "2027학년도 1학기 화도 및 동해장학금 1차 신청 안내",
    }
    shared = journeys().share("tuition", titles)
    assert shared == {
        "national": ["a"],
        "campus": ["d"],
        "outside": ["b"],
        "pay": ["c"],
        "refund": [],
    }
    for theme in BY_ID:
        assert sum(j.rest for j in journeys().of_theme(theme)) == 1, theme


class _Feed:
    """공지와, 카드를 누구에게 만들었는지 적는다."""

    def __init__(self, *notices: Notice) -> None:
        self._notices = notices
        self.asked: list[object] = []

    def for_students(self) -> list[Notice]:
        return list(self._notices)

    def card(
        self, notice_id: str, profile: StudentProfile | None, **_: object
    ) -> dict[str, object]:
        self.asked.append(profile)
        return {"id": notice_id}


class _Questions:
    def office(self, question_id: str) -> dict[str, str]:
        return {"name": question_id}

    def rows(self, ids: object) -> list[object]:
        return []


class _Campus:
    def list_calendar(self, **_: str) -> list[AcademicEvent]:
        return EVENTS


class _Stored:
    def __init__(self, *notices: Notice) -> None:
        self._by_id = {n.id: n for n in notices}

    def get_by_id(self, notice_id: str) -> Notice | None:
        return self._by_id.get(notice_id)


def _service(*notices: Notice) -> tuple[GuideService, _Feed]:
    feed = _Feed(*notices)
    return GuideService(journeys(), feed, _Questions(), _Campus(), _Stored(*notices)), feed  # type: ignore[arg-type]


def test_a_student_sees_the_day_of_their_own_college() -> None:
    board = replace(ENROLL, source_board="kw-notice")
    student = StudentProfile("s", college="공과대학", department="화학공학과", grade=3)
    service, feed = _service(board)
    mine = service.situations("enroll", student, NOW)[0]
    everyone = service.situations("enroll", None, NOW)[0]
    assert mine["when"]["ends_at"] == "2027-02-18T15:00" and mine["when"]["parts"] == []  # type: ignore[index]
    assert len(everyone["when"]["parts"]) == 2  # type: ignore[index]
    assert student in feed.asked and None in feed.asked


def test_a_department_deadline_is_only_for_that_department() -> None:
    merit = "2027학년도 1학기 성적우수 및 프론티어장학금 신청 안내"
    school = replace(
        _notice(merit, _apply("신청", None, "2026-12-28T17:00")), source_board="kw-notice"
    )
    own = replace(
        _notice(merit, _apply("신청", None, "2026-12-31T17:00")),
        id="own",
        source_board="aicon",
        department="컴퓨터정보공학부",
    )
    later = datetime(2026, 12, 29)
    service, _ = _service(school, own)

    def campus(profile: StudentProfile | None) -> object:
        return next(s for s in service.situations("tuition", profile, later) if s["id"] == "campus")

    computer = StudentProfile("c", college="인공지능융합대학", department="컴퓨터정보공학부")
    chemistry = StudentProfile("h", college="공과대학", department="화학공학과")
    assert campus(None)["when"] is None  # type: ignore[index]
    assert campus(chemistry)["when"] is None  # type: ignore[index]
    assert campus(computer)["when"]["ends_at"] == "2026-12-31T17:00"  # type: ignore[index]


NATIONAL_TITLE = "2027학년도 1학기 국가장학금 1차 신청 안내"
NEED_TITLE = "2027학년도 1학기 화도 및 동해장학금 1차 신청 안내"
SAID = "각각 신청하여야 함\n(화도/동해장학금 신청 : 2027년 1월 예정)\n\n신청기간"


def _scholarships(now: datetime, *notices: Notice) -> dict:
    board = [replace(n, source_board="kw-notice") for n in notices]
    service, _ = _service(*board)
    merit = AcademicEvent("2027-06-01", "2027-06-14", "2학기 장학금 신청기간")
    service._campus.list_calendar = lambda **_: [merit]  # type: ignore[attr-defined]
    return next(s for s in service.situations("tuition", None, now) if s["id"] == "campus")


def _titled(situation: dict, title: str) -> dict:
    return next(s for s in situation["steps"] if s["title"] == title)


def test_a_month_the_school_told_in_advance_comes_before_a_later_date() -> None:
    told = replace(
        _notice(NATIONAL_TITLE, _apply("신청", None, "2027-01-07T18:00")), body_text=SAID
    )
    now = _scholarships(NOW, told)
    assert (now["when"], now["big"], now["small"]) == (None, "1월 예정", "화도·동해")
    need, merit = _titled(now, "화도·동해장학금 신청"), _titled(now, "성적장학 신청")
    assert (need["when"], need["when_text"]) == (None, "1월 예정")
    assert need["guide"]["id"] == "national"  # 국가장학금 1차를 먼저 신청해야 한다
    assert merit["when"]["starts_on"] == "2027-06-01"


def test_the_real_date_takes_over_when_the_notice_comes() -> None:
    told = replace(
        _notice(NATIONAL_TITLE, _apply("신청", None, "2027-01-07T18:00")), body_text=SAID
    )
    came = _notice(NEED_TITLE, _apply("신청", "2027-01-04", "2027-01-20T17:00"))
    now = _scholarships(datetime(2027, 1, 2), told, came)
    assert (now["when"]["ends_at"], now["when"]["note"]) == ("2027-01-20T17:00", "화도·동해")
    assert _titled(now, "화도·동해장학금 신청")["when"]["notice_id"] == NEED_TITLE
    assert _titled(now, "성적장학 신청")["when"]["starts_on"] == "2027-06-01"


def _national(now: datetime, *deadlines: DeadlineSpec) -> dict:
    board = replace(_notice(NATIONAL_TITLE, *deadlines), source_board="kw-notice")
    service, _ = _service(board)
    service._campus.list_calendar = lambda **_: []  # type: ignore[attr-defined]
    found = service.situations("tuition", None, now)
    card = next(s for s in found if s["id"] == "national")
    row = service.situation_dates(["tuition/national"], None, now)["tuition/national"]
    assert (row["big"], row["small"]) == (card["big"], card["small"])  # 검색의 줄도 같은 말이다
    return card


def test_an_application_that_just_ended_says_so() -> None:
    """1월 7일 18시가 지나도 `1차에 신청해요`라고 하면 아직 되는 줄 안다."""
    first = _apply("1차 신청", "2026-11-24T09:00", "2027-01-07T18:00")
    papers = DeadlineSpec("서류제출 및 가구원 동의", DeadlineKind.DOCUMENT, "2027-01-14T18:00")
    before = _national(datetime(2027, 1, 7, 17), first, papers)
    assert before["when"]["ends_at"] == "2027-01-07T18:00"
    after = _national(datetime(2027, 1, 8, 10), first, papers)
    assert (after["when"], after["big"], after["small"]) == (None, "1차 마감", "1.7 (목) 18시")
    for later in (datetime(2027, 2, 7), datetime(2027, 4, 30, 23)):  # 학기가 끝날 때까지 그대로다
        assert _national(later, first, papers)["big"] == "1차 마감"
    assert _national(datetime(2027, 5, 1), first, papers)["big"] == "1차에 신청해요"


def _card(key: str, now: datetime, *notices: Notice) -> dict:
    theme, case = key.split("/")
    service, _ = _service(*(replace(n, source_board="kw-notice") for n in notices))
    service._campus.list_calendar = lambda **_: []  # type: ignore[attr-defined]
    return next(s for s in service.situations(theme, None, now) if s["id"] == case)


def _posted(day: str, title: str, *deadlines: DeadlineSpec) -> Notice:
    return replace(_notice(title, *deadlines), posted_at=day)


READMIT = _posted(
    "2026-12-08", "2027학년도 1학기 재입학 전형 안내", _apply("신청", None, "2026-12-30T16:00")
)
WORK = _posted(
    "2026-11-24",
    "2027년도 1학기 국가근로장학금(사업) 학생 신청기간 안내",
    _apply("신청", "2026-11-24T09:00", "2027-01-07T18:00"),
)


@pytest.mark.parametrize(
    ("key", "notice", "first"),
    [
        ("leave/readmit", READMIT, date(2026, 12, 31)),
        ("earn/work", WORK, date(2027, 1, 8)),
        ("enroll/change", ENROLL, date(2027, 3, 9)),
    ],
)
def test_a_closed_application_does_not_open_again_in_the_same_term(
    key: str, notice: Notice, first: date
) -> None:
    """하루씩 넘겨도 학기가 끝날 때까지 `마감`이다."""
    days = [first + timedelta(days=n) for n in range((date(2027, 4, 30) - first).days + 1)]
    said = {_card(key, datetime(d.year, d.month, d.day, 9), notice)["big"] for d in days}
    assert said == {"마감"}


def test_a_closed_application_near_the_end_of_a_term_stays_closed_for_a_month() -> None:
    late = _posted("2027-04-01", WORK.title, _apply("신청", "2027-04-01T09:00", "2027-04-28T18:00"))
    assert _card("earn/work", datetime(2027, 5, 20), late)["big"] == "마감"
    assert _card("earn/work", datetime(2027, 6, 1), late)["big"] == "1차에만 받아요"


def test_a_notice_about_the_chosen_students_does_not_open_the_application_again() -> None:
    """해마다 2월 하순에 선발 확정과 사전교육 공지가 올라온다. 새로 신청을 받는 글이 아니다."""
    chosen = _posted("2027-02-24", "2027학년도 1학기 국가근로장학금(사업) 장학생 선발 확정 안내")
    lesson = _posted("2027-03-02", "2027학년도 1학기 국가근로장학금(사업) 사전교육자료 공지")
    after = _card("earn/work", datetime(2027, 3, 3), WORK, chosen, lesson)
    assert (after["big"], after["small"]) == ("마감", "1.7 (목) 18시")


def test_the_next_round_takes_the_place_of_a_closed_one() -> None:
    first = _posted("2026-11-20", NATIONAL_TITLE, _apply("1차 신청", None, "2027-01-07T18:00"))
    second = _posted(
        "2027-01-29",
        "2027학년도 1학기 국가장학금 2차 신청 안내",
        _apply("2차 신청", "2027-02-02T09:00", "2027-03-16T18:00"),
    )
    during = _card("tuition/national", datetime(2027, 2, 7), first, second)
    assert during["when"]["ends_at"] == "2027-03-16T18:00"
    for day in (datetime(2027, 3, 17), datetime(2027, 4, 30)):
        assert _card("tuition/national", day, first, second)["big"] == "2차 마감"


def test_a_newer_notice_without_a_day_is_not_called_closed() -> None:
    """2차 공지가 올라왔는데 날을 읽지 못했으면 끝났다고 하지 않는다."""
    first = _notice(NATIONAL_TITLE, _apply("1차 신청", None, "2027-01-07T18:00"))
    second = replace(_notice("2027학년도 1학기 국가장학금 2차 신청 안내"), posted_at="2027-01-29")
    finder = PeriodFinder(
        [replace(first, posted_at="2026-11-20"), second], [], datetime(2027, 2, 1)
    )
    assert finder.just_closed(_hero("tuition/national")) is None


def test_the_change_period_closes_before_the_days_of_other_steps() -> None:
    """수강포기가 3월 22일까지여도 수강정정은 3월 8일에 끝난다."""
    drop = _apply("수강포기 신청", "2027-03-16T09:00", "2027-03-22T17:00")
    board = replace(ENROLL, source_board="kw-notice", deadlines=(*ENROLL.deadlines, drop))
    service, _ = _service(board)
    service._campus.list_calendar = lambda **_: []  # type: ignore[attr-defined]
    found = service.situations("enroll", None, datetime(2027, 3, 8, 17, 1))
    card = next(s for s in found if s["id"] == "change")
    assert (card["big"], card["small"]) == ("마감", "3.8 (월) 17시")


def test_a_fifth_year_is_not_told_it_is_for_others() -> None:
    mine = _find(_hero("enroll/apply"), SPLIT_IN_FRONT, college="공과대학", grade=5)
    assert mine is not None and (mine.ends_at[:10], mine.note) == ("2027-02-18", "")


def test_an_unknown_day_left_to_apply_is_not_called_closed() -> None:
    first = _apply("1차 신청", None, "2027-01-07")
    more = _apply("늦은 사람 접수", None, "2027-01-20")
    assert _national(datetime(2027, 1, 8), first, more)["big"] == "1차에 신청해요"
    assert _national(datetime(2027, 1, 8), first)["small"] == "1.7 (목)"


def test_a_told_month_is_dropped_once_it_has_passed() -> None:
    told = replace(
        _notice(NATIONAL_TITLE, _apply("신청", None, "2027-01-07T18:00")), body_text=SAID
    )
    assert _scholarships(datetime(2027, 1, 31), told)["big"] == "1월 예정"
    later = _scholarships(datetime(2027, 2, 1), told)
    assert (later["when"]["starts_on"], later["when"]["note"]) == ("2027-06-01", "성적, 프론티어")
    assert _titled(later, "화도·동해장학금 신청")["when_text"] == "매 학기"


def test_a_told_month_does_not_come_back_after_the_application_ended() -> None:
    told = replace(
        _notice(NATIONAL_TITLE, _apply("신청", None, "2027-01-07T18:00")),
        body_text=SAID,
        posted_at="2026-11-23",
    )
    came = replace(
        _notice(NEED_TITLE, _apply("신청", "2027-01-04", "2027-01-15T17:00")),
        posted_at="2026-12-31",
    )
    after = _scholarships(datetime(2027, 1, 17), told, came)
    assert (after["when"]["starts_on"], after["when"]["note"]) == ("2027-06-01", "성적, 프론티어")


def test_a_month_far_away_is_a_mistake_of_the_writer() -> None:
    body = SAID.replace("2027년", "2028년")
    told = replace(
        _notice(NATIONAL_TITLE, _apply("신청", None, "2027-01-07T18:00")), body_text=body
    )
    assert _scholarships(NOW, told)["when"]["starts_on"] == "2027-06-01"


def test_a_month_written_deep_in_a_long_notice_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """목록에서 꺼낸 공지의 본문은 앞부분뿐이다. 저장된 글을 끝까지 읽어야 한다."""
    for name, value in {"DATA_DIR": str(tmp_path), "TESTING": "1", "SYNC_ENABLED": "false"}.items():
        monkeypatch.setenv(name, value)
    now = datetime.now()
    year, month = (now.year, now.month + 1) if now.month < 12 else (now.year + 1, 1)
    long_body = "가" * 1400 + f"\n(화도/동해장학금 신청 : {year}년 {month}월 예정)\n"
    ends = f"{year}-{month:02}-07T18:00"
    with TestClient(create_app(AppConfig.from_env())) as client:
        repo = client.app.state.container.notice_repo
        told = replace(
            _notice(NATIONAL_TITLE, _apply("신청", None, ends)),
            source_board="kw-notice",
            is_sample=False,
            body_text=long_body,
            posted_at=now.date().isoformat(),
        )
        repo.upsert_many([told])
        found = client.get("/api/v1/themes/tuition").json()["situations"]
    campus = next(s for s in found if s["id"] == "campus")
    assert f"{month}월 예정" in (
        campus["big"],
        _titled(campus, "화도·동해장학금 신청")["when_text"],
    )


@pytest.mark.parametrize(
    ("body", "found"),
    [
        ("화도/동해장학금 신청 : 2027년 1월 예정", (2027, 1)),
        ("화도/동해 장학금 신청: 2027년 1월 중 예정", (2027, 1)),
        ("화도/동해장학금 신청 : 1월 예정", None),  # 어느 해인지 모른다
        ("화도/동해장학금 신청은 국가장학금 뒤\n결과 발표 : 2027년 3월 예정", None),
    ],
)
def test_only_a_month_written_next_to_the_name_is_read(body: str, found: object) -> None:
    assert Mention("국가장학금", "화도/동해장학금 신청").month_in(body) == found


def test_an_answer_tells_its_place_in_the_order() -> None:
    leave = journeys().get("leave/return")
    assert leave is not None
    found = _service()[0].for_question(leave.steps[1].question)
    assert found is not None and (found["step"], found["steps"]) == (2, len(leave.steps))
    assert found["next"]["title"] == leave.steps[2].title  # type: ignore[index]


def test_the_next_step_never_leads_back_to_the_same_answer() -> None:
    service = _service()[0]
    for asked in {q for j in ALL for q in j.asked() if q}:
        found = service.for_question(asked)
        assert found is not None
        after = found["next"]
        assert after is None or after["question"] != asked, asked  # type: ignore[index]


THEME_IDS = ["tuition", "enroll", "leave", "major", "grad", "earn"]
NATIONAL = replace(
    _notice("국가장학금 1차 신청 안내", _apply("신청", "2026-11-24T09:00", "2027-01-07T18:00")),
    source_board="kw-notice",
)
LEAVES = replace(
    _notice(
        "휴학 일정 및 절차 안내",
        _apply("창업휴학", "2027-01-18", "2027-01-22"),
        _apply("일반휴학", "2027-02-10", "2027-02-26"),
        _apply("군입휴학 인터넷", "2026-12-22", "2027-03-22"),
    ),
    source_board="kw-notice",
)


@pytest.mark.parametrize(
    ("now", "enrollment", "lead"),
    [
        (datetime(2027, 1, 7, 17), "", "national"),
        (datetime(2027, 1, 7, 19), "", "return"),  # 창업휴학과 군휴학은 세우지 않는다
        (datetime(2027, 1, 7, 19), "enrolled", "leave"),  # 재학생에게 복학을 세우지 않는다
        (datetime(2027, 1, 7, 19), "leave", "return"),
        (datetime(2027, 4, 1), "", None),  # 45일 안에 할 일이 없다
    ],
)
def test_the_lead_card_fits_most_students(now: datetime, enrollment: str, lead: str | None) -> None:
    student = StudentProfile("s", enrollment=enrollment)
    found = _service(NATIONAL, LEAVES)[0].lead(THEME_IDS, student, now)
    assert (found["id"] if found else None) == lead


@pytest.mark.parametrize(
    ("now", "student", "lead"),
    [
        (datetime(2027, 2, 17, 22), StudentProfile("a"), "apply"),
        (datetime(2027, 2, 18, 9, 30), StudentProfile("a"), "apply"),  # 10시에 연다
        (datetime(2027, 2, 18, 16), StudentProfile("a"), "apply"),  # 내일은 다른 단과대학의 날이다
        (datetime(2027, 2, 20), StudentProfile("a", enrollment="leave"), "return"),
        (datetime(2027, 3, 1), StudentProfile("a", enrollment="leave"), None),
        # 내 날이 끝났으면 남의 날을 세우지 않는다
        (datetime(2027, 2, 19, 9), StudentProfile("a", college="공과대학", grade=3), "pay"),
    ],
)
def test_the_lead_card_on_registration_days(
    now: datetime, student: StudentProfile, lead: str | None
) -> None:
    returning = replace(
        _notice("복학 일정 안내", _apply("복학 신청", "2027-02-01", "2027-02-26")),
        source_board="kw-notice",
    )
    board = replace(ENROLL, source_board="kw-notice")
    found = _service(board, returning)[0].lead(THEME_IDS, student, now)
    assert (found["id"] if found else None) == lead


def test_after_my_college_the_day_for_everyone_comes_next() -> None:
    after = datetime(2027, 2, 19, 9)
    hero = _find(_hero("enroll/apply"), ENROLL, now=after, college="공과대학", grade=3)
    assert hero is not None and hero.note == "전체 학생·편입생"
    fresh = _find(_step("enroll/apply", "1학년 신청"), ENROLL, now=after, grade=3)
    assert fresh is not None  # 순서에는 1학년의 날도 그대로 보인다


def _journey(steps: str, cases: str = "", questions: str = "") -> Journey:
    base = journeys().get("leave/return")
    assert base is not None
    return replace(
        base,
        steps=tuple(Step("", "", None, "", "", "", q, "") for q in steps.split(",")),
        cases=tuple(Case("", "", q) for q in cases.split(",") if q),
        questions=tuple(q for q in questions.split(",") if q),
    )


@pytest.mark.parametrize(
    ("asked", "near"),
    [
        ("s2", ["s3", "s4", "s1", "c1", "c2", "q1", "q2"]),
        ("s4", ["s3", "s2", "s1", "c1", "c2", "q1", "q2"]),
        ("c2", ["c1", "s1", "s2", "s3", "s4", "q1", "q2"]),
        ("q1", ["q2", "s1", "s2", "s3", "s4", "c1", "c2"]),
    ],
)
def test_the_nearest_questions_come_first(asked: str, near: list[str]) -> None:
    assert _journey("s1,s2,s3,s4", "c1,c2", "q1,q2").near(asked) == near


def test_near_questions_are_neither_blank_nor_repeated() -> None:
    assert _journey("a,,b,a", "b,c", "c,a,d").near("a") == ["b", "c", "d"]


def test_the_same_situation_is_the_one_shown_above_the_answer() -> None:
    service = _service()[0]
    for asked in {q for j in ALL for q in j.asked() if q}:
        found = service.for_question(asked)
        assert found is not None
        j = journeys().get(f"{found['theme']}/{found['id']}")
        assert j is not None
        near = service.same_situation(asked)
        assert near == j.near(asked)
        assert asked not in near and "" not in near and len(near) == len(set(near))
        assert set(near) == j.asked() - {asked, ""}
    assert service.same_situation("없는 질문") == []


SPLIT_BY_QUOTE = _notice(
    "2027학년도 1학기 수강신청 공고",
    _apply(
        "2~4·건축5학년 신청",
        "2027-02-18T10:00",
        "2027-02-18T15:00",
        "2~4·건축5학년 | 인공지능융합대학, 공과대학, 인문사회과학대학, 경영대학",
    ),
    _apply(
        "2~4학년 신청",
        "2027-02-19T10:00",
        "2027-02-19T15:00",
        "2~4학년 | 전자정보공과대학, 자연과학대학, 정책법학대학, 참빛인재대학",
    ),
    _apply("1학년 수강신청", "2027-02-22T10:00", "2027-02-22T15:00"),
    _apply("전체·편입·재입학생 수강신청", "2027-02-23T10:00", "2027-02-23T15:00"),
    _apply("추가 수강신청(이후 복학·미신청자)", "2027-02-24T10:00", "2027-02-26T15:00"),
)


# 같은 공고를 2026-12-29에 다시 읽은 이름이다. 단과대학이 앞에 오고 괄호에는 학년이 있다
SPLIT_IN_FRONT = _notice(
    "2027학년도 1학기 수강신청 공고",
    _apply(
        "인공지능융합·공과·인문사회과학·경영대 2~4학년(건축학과 5학년) 수강신청",
        "2027-02-18T10:00",
        "2027-02-18T15:00",
        "2. 18.(목) 10:00~15:00 | 인공지능융합대학, 공과대학, 인문사회과학대학, 경영대학"
        " | 인공지능융합대학, 공과대학, 인문사회과학대학, 경영대학 소속 학과(부)를 주전공으로"
        " 선택한 학생",
    ),
    _apply(
        "전자정보공과·자연과학·정책법학·참빛인재대 2~4학년(건축학과 5학년) 수강신청",
        "2027-02-19T10:00",
        "2027-02-19T15:00",
        "2. 19.(금) 10:00~15:00 | 전자정보공과대학, 자연과학대학, 정책법학대학, 참빛인재대학"
        " | 전자정보공과대학, 자연과학대학, 정책법학대학, 참빛인재대학 소속 학과(부)를 주전공으로"
        " 선택한 학생",
    ),
    _apply(
        "1학년(신입생·재학생·복학생) 수강신청",
        "2027-02-22T10:00",
        "2027-02-22T15:00",
        "2. 22.(월) 10:00~15:00 | 1학년(신입생, 재학생, 복학생)",
    ),
    _apply(
        "전체 학생·편입생·타 학과 교과목 수강신청",
        "2027-02-23T10:00",
        "2027-02-23T15:00",
        "2. 23.(화) 10:00~15:00 | 전체 학생 및 편입생 타 학과 개설 교과목(다전공 포함) 신청 가능",
    ),
    _apply(
        "매일 10~15시 2.23. 이후 복학·미신청 재학생 수강신청",
        "2027-02-24T10:00",
        "2027-02-26T15:00",
        "2. 23.(화) 이후 복학한 학생, 한 과목도 신청하지 못한 재학생(기간 중 1일만 가능)",
    ),
)
READINGS = [SPLIT_BY_QUOTE, SPLIT_IN_FRONT]


@pytest.mark.parametrize("enroll", READINGS)
def test_a_guest_sees_whose_day_each_one_is(enroll: Notice) -> None:
    """한 날만 보이면 나머지 네 단과대학은 하루 이르거나 늦은 날을 제 날로 읽는다."""
    split = _find(_hero("enroll/apply"), enroll)
    assert split is not None and split.deadline == ""
    assert [(p.name, p.ends_at[:10]) for p in split.parts] == [
        ("인공지능융합대학, 공과대학, 인문사회과학대학, 경영대학", "2027-02-18"),
        ("전자정보공과대학, 자연과학대학, 정책법학대학, 참빛인재대학", "2027-02-19"),
    ]
    left = _find(_hero("enroll/apply"), enroll, now=datetime(2027, 2, 18, 16))
    assert left is not None and left.note == split.parts[1].name


def test_my_own_day_is_named_by_the_grade_alone() -> None:
    mine = _find(_hero("enroll/apply"), SPLIT_IN_FRONT, college="공과대학", grade=3)
    assert mine is not None and (mine.note, mine.parts) == ("2~4학년", ())


BEFORE_ALL, FIRST_DAY_OVER = NOW, datetime(2027, 2, 18, 16)
BOTH_DAYS_OVER, FRESH_DAY_OVER = datetime(2027, 2, 19, 16), datetime(2027, 2, 22, 16)


@pytest.mark.parametrize("enroll", READINGS)
@pytest.mark.parametrize(
    ("now", "college", "grade", "day"),
    [
        (BEFORE_ALL, "공과대학", 3, "02-18"),
        (BEFORE_ALL, "공과대학", 5, "02-18"),
        (BEFORE_ALL, "전자정보공과대학", 3, "02-19"),
        (BEFORE_ALL, "공과대학", 1, "02-22"),
        # 내 날이 지나면 남의 단과대학 날(2.19)이 아니라 모두의 날이다
        (FIRST_DAY_OVER, "공과대학", 3, "02-23"),
        (FIRST_DAY_OVER, "공과대학", 5, "02-23"),
        (FIRST_DAY_OVER, "공과대학", 1, "02-22"),
        (FIRST_DAY_OVER, "전자정보공과대학", 3, "02-19"),
        (BOTH_DAYS_OVER, "전자정보공과대학", 5, "02-23"),
        (FRESH_DAY_OVER, "공과대학", 1, "02-23"),
    ],
)
def test_the_list_the_guide_and_the_retake_step_pick_the_same_day(
    enroll: Notice, now: datetime, college: str, grade: int, day: str
) -> None:
    """이름이 `2~4·건축5학년`이라 못 알아보고 네 단과대학에 남의 날을 보이던 것(공지 53891)."""
    whens = (_hero("enroll/apply"), _step("enroll/retake", "재수강 신청"))
    guide = [_find(w, enroll, now=now, college=college, grade=grade) for w in whens]
    student = StudentProfile(id="s", college=college, grade=grade)
    card = enroll.primary_deadline_for(now, student)
    found = [d.ends_at for d in (*guide, card) if d is not None]
    assert found == [f"2027-{day}T15:00"] * 3


@pytest.mark.parametrize("enroll", READINGS)
@pytest.mark.parametrize(
    ("now", "main", "second", "day"),
    [
        (BEFORE_ALL, "전자정보공과대학", "경영대학", "02-19"),
        (datetime(2027, 2, 18, 9), "전자정보공과대학", "경영대학", "02-19"),
        (FIRST_DAY_OVER, "공과대학", "자연과학대학", "02-23"),
    ],
)
def test_a_double_major_follows_the_main_major(
    enroll: Notice, now: datetime, main: str, second: str, day: str
) -> None:
    """원문은 `주전공으로 선택한 학생`의 날이라고 적었다."""
    student = StudentProfile(id="s", college=main, second_college=second, grade=3)
    card = enroll.primary_deadline_for(now, student)
    guide = _find(_hero("enroll/apply"), enroll, now=now, college=main, grade=3)
    assert card is not None and guide is not None
    assert (card.ends_at, guide.ends_at) == (f"2027-{day}T15:00", f"2027-{day}T15:00")


def test_days_for_returning_students_too_are_not_put_behind() -> None:
    """지난 읽기의 이름이다. `복학생`만 보고 미루면 1학년에게 2.23을, 그 뒤에는 3.8을 보인다."""
    notice = _notice(
        "2027학년도 1학기 수강신청 공고",
        _apply("1학년(신입·재학·복학생)", "2027-02-22T10:00", "2027-02-22T15:00"),
        _apply("전체·편입생·타학과 신청", "2027-02-23T10:00", "2027-02-23T15:00"),
        _apply("추가 수강신청(기간 후 복학생·미신청자)", "2027-02-24T10:00", "2027-02-26T15:00"),
        _apply("수강 정정", "2027-03-02T10:00", "2027-03-08T17:00"),
    )
    fresh = StudentProfile(id="s", college="공과대학", grade=1)
    first = notice.primary_deadline_for(NOW, fresh)
    later = notice.primary_deadline_for(datetime(2027, 2, 23, 16), fresh)
    assert first is not None and first.ends_at == "2027-02-22T15:00"
    assert later is not None and later.ends_at == "2027-02-26T15:00"


def test_only_days_of_one_application_are_joined() -> None:
    """이름이 다르면 하루짜리여도 갈린 날이 아니고, 여러 날이면 첫 마감 하나로 본다."""
    mixed = _notice(
        "봉사단 신청 안내",
        _apply("서류 신청", "2027-02-01T10:00", "2027-02-01T15:00"),
        _apply("면접 신청", "2027-02-03T10:00", "2027-02-03T15:00"),
    )
    found = _find(When(notice="봉사단", deadline="신청"), mixed)
    assert found is not None and found.parts == ()
    assert (found.ends_at, found.deadline) == ("2027-02-01T15:00", "서류 신청")
    long = _notice(
        "봉사단 신청 안내",
        _apply("신청(서울)", "2027-02-01", "2027-02-05"),
        _apply("신청(지방)", "2027-02-01", "2027-02-09"),
    )
    found = _find(When(notice="봉사단", deadline="^신청"), long)
    assert found is not None and found.parts == ()
    assert (found.ends_at, found.deadline) == ("2027-02-05", "신청(서울)")


def test_no_day_is_shown_when_only_other_colleges_are_left() -> None:
    notice = replace(SPLIT_BY_QUOTE, deadlines=SPLIT_BY_QUOTE.deadlines[:2])
    mine = StudentProfile(id="s", college="공과대학", grade=3)
    assert notice.primary_deadline_for(FIRST_DAY_OVER, mine) is None
    guest = notice.primary_deadline_for(FIRST_DAY_OVER)
    assert guest is not None and guest.ends_at == "2027-02-19T15:00"


def test_a_grade_in_brackets_does_not_hide_the_split_days() -> None:
    """지난 학기 공고의 이름이다(공지 dept-ee-638)."""
    notice = _notice(
        "2026학년도 2학기 수강신청 공고",
        _apply(
            "2~4(5)학년 수강신청(인융·공·인사·경영)",
            "2026-08-18T10:00",
            "2026-08-18T15:00",
            "인공지능융합대학, 공과대학",
        ),
        _apply(
            "2~4(5)학년 수강신청(전정·자과·정법·참빛)",
            "2026-08-19T10:00",
            "2026-08-19T15:00",
            "전자정보공과대학, 자연과학대학",
        ),
    )
    now = datetime(2026, 8, 15)
    guest = _find(_hero("enroll/apply"), notice, now=now)
    assert guest is not None
    assert [p.name for p in guest.parts] == ["인융·공·인사·경영", "전정·자과·정법·참빛"]
    mine = _find(_hero("enroll/apply"), notice, now=now, college="공과대학", grade=3)
    assert mine is not None and (mine.ends_at, mine.note) == ("2026-08-18T15:00", "2~4(5)학년")


def test_a_guest_sees_both_days_with_the_colleges() -> None:
    found = _find(_hero("enroll/apply"), SPLIT_BY_QUOTE)
    assert found is not None and found.deadline == ""
    assert [p.name.split(", ")[0] for p in found.parts] == ["인공지능융합대학", "전자정보공과대학"]


def test_days_with_different_names_are_never_shown_as_split_days() -> None:
    notice = _notice(
        "장학금 신청 안내",
        _apply("1차 신청", "2026-11-24T09:00", "2027-01-07T18:00"),
        _apply("추가 신청", None, "2027-02-01"),
    )
    found = _find(When(notice="장학금", deadline="신청"), notice)
    assert found is not None and found.parts == ()
    assert (found.ends_at, found.deadline) == ("2027-01-07T18:00", "1차 신청")


def test_two_days_of_one_window_are_one_period() -> None:
    notice = _notice(
        "수강신청 공고",
        _apply("폐강 교과목 정정(1일차)", "2027-03-11T13:00", "2027-03-11T17:00"),
        _apply("폐강 교과목 정정(2일차)", "2027-03-12T10:00", "2027-03-12T17:00"),
    )
    found = _find(When(notice="수강신청", deadline="폐강"), notice)
    assert found is not None and found.parts == ()
    assert (found.starts_at, found.ends_at) == ("2027-03-11T13:00", "2027-03-12T17:00")


def test_a_bracket_in_the_name_is_not_a_note() -> None:
    notice = _notice("휴학 안내", _apply("일반휴학(연기) 신청", "2027-02-10", "2027-02-26"))
    found = _find(When(notice="휴학", deadline="일반휴학"), notice)
    assert found is not None and found.note == ""


NAMES = json.loads((Path(__file__).parent / "fixtures" / "deadline_names.json").read_text())


@pytest.mark.parametrize("row", NAMES, ids=lambda r: r["place"])
def test_every_rule_matches_the_names_kept_from_real_notices(row: dict) -> None:
    """새 꼴의 이름을 보면 묶음에 더한다. 이름이 조금 바뀌어 날짜가 사라지는 일을 막는다."""
    rules = [w for place, w in journeys().rules() if place == row["place"]]
    assert rules
    for label in row["labels"]:
        assert any(w.in_notice(row["title"]) and w.names(label) for w in rules), label
    for label in row["not"]:
        assert not any(w.in_notice(row["title"]) and w.names(label) for w in rules), label


def test_a_rule_that_finds_nothing_in_its_own_notice_is_reported() -> None:
    title = "2027학년도 1학기 휴학 일정 및 절차 안내 공고"
    assert journeys().misses(title, ["일반휴학 신청", "군입휴학 인터넷", "창업휴학"]) == []
    assert journeys().misses(title, ["쉬는 학기 접수"])
    assert journeys().misses(title, []) == []  # 날짜가 아예 없는 공지는 따로 알린다


def test_a_question_covering_several_steps_points_to_the_immediately_next_step() -> None:
    """한 질문이 여러 단계를 맡아도 가운데 단계를 건너뛰지 않고 바로 다음 단계로 보낸다."""
    service = _service()[0]
    readmit = service.for_question("status-readmission")
    assert readmit is not None
    assert (readmit["id"], readmit["step"], readmit["steps"]) == ("readmit", 1, 4)
    assert readmit["next"] == {"title": "재입학 신청", "question": ""}

    pay = service.for_question("tuition-bill-payment-method")
    assert pay is not None
    assert (pay["id"], pay["step"], pay["steps"]) == ("pay", 2, 4)
    assert pay["next"] == {"title": "등록금 납부", "question": ""}

    early = service.for_question("grad-early-eligibility")
    assert early is not None
    assert early["next"] == {"title": "신청서 제출", "question": "grad-early-application"}


def test_course_registration_credit_table_puts_student_year_first() -> None:
    apply_journey = journeys().get("enroll/apply")
    assert apply_journey is not None and apply_journey.figure is not None
    rows = apply_journey.figure["rows"]
    assert rows[0] == ["17학번부터", "최대", "19학점"]
    assert rows[1] == ["16학번까지", "최대", "21학점"]


def test_default_case_fits_student_enrollment_and_nearest_deadline() -> None:
    leave_earlier = _notice(
        "2027학년도 1학기 휴학 일정 안내",
        _apply("일반휴학", "2027-02-01", "2027-02-20"),
    )
    return_later = _notice(
        "2027학년도 1학기 복학 일정 안내",
        _apply("복학 신청", "2027-02-01", "2027-02-26"),
    )
    service = _service(
        replace(leave_earlier, source_board="kw-notice"),
        replace(return_later, source_board="kw-notice"),
    )[0]
    enrolled = StudentProfile(id="s1", enrollment="enrolled")
    on_leave = StudentProfile(id="s2", enrollment="leave")

    assert service.default_case("leave", enrolled, NOW) == "leave"
    assert service.default_case("leave", on_leave, NOW) == "return"
    assert service.default_case("leave", None, NOW) == "leave"


def test_leads_returns_up_to_three_unique_situations() -> None:
    board = replace(ENROLL, source_board="kw-notice")
    leave_notice = replace(
        _notice(
            "2027학년도 1학기 휴학 일정 안내",
            _apply("일반휴학", "2027-02-01", "2027-02-20"),
        ),
        source_board="kw-notice",
    )
    service = _service(board, leave_notice)[0]
    found = service.leads(["enroll", "leave", "tuition"], None, datetime(2027, 1, 25, 9), limit=3)
    assert 1 <= len(found) <= 3
    assert len({item["id"] for item in found}) == len(found)
    assert found[0] == service.lead(["enroll", "leave", "tuition"], None, datetime(2027, 1, 25, 9))


def test_situations_split_first_warn_and_remove_middle_dots() -> None:
    board = replace(ENROLL, source_board="kw-notice")
    service = _service(board)[0]
    leave_return = service.situations("leave", None, NOW)[0]
    assert leave_return["first_warn"]
    tuition_pay = next(s for s in service.situations("tuition", None, NOW) if s["id"] == "pay")
    assert tuition_pay["first_warn"]
    assert tuition_pay["warn"]
    enroll_apply = service.situations("enroll", None, NOW)[0]
    parts = enroll_apply["when"]["parts"]  # type: ignore[index]
    assert parts and all("·" not in part["name"] for part in parts)


def test_passed_first_split_part_is_skipped_by_default_case_and_leads() -> None:
    from app.domain.periods import Part

    # REVIEW #4: 2027-02-15 기준 복학의 첫 갈린 날(2.01)이 이미 지났고 둘째(2.25)는 남았다
    class _SplitDates:
        def soonest(self, whens: list[When]) -> Period | None:
            first_notice = whens[0].notice if whens else ""
            if "복학" in first_notice:
                return Period(
                    "2027-02-01",
                    "2027-02-25",
                    "r",
                    parts=(
                        Part("공과대학", "2027-02-01", "2027-02-01"),
                        Part("경영대학", "2027-02-25", "2027-02-25"),
                    ),
                )
            if "휴학" in first_notice:
                return Period("2027-02-01", "2027-02-20", "l")
            if first_notice == "수강신청 공고":
                return Period(
                    "2027-01-01",
                    "2027-01-15",
                    "e",
                    parts=(
                        Part("4학년", "2027-01-01", "2027-01-01"),
                        Part("3학년", "2027-01-15", "2027-01-15"),
                    ),
                )
            if first_notice == "국가장학금 1차 신청":
                return Period("2027-01-01", "2027-01-10", "n")
            return None

    service = _service()[0]
    service._dates = lambda *_args, **_kwargs: _SplitDates()  # type: ignore[method-assign]
    assert service.default_case("leave", None, datetime(2027, 2, 15, 9)) == "leave"
    leads = service.leads(["enroll", "tuition"], None, datetime(2027, 1, 5, 9), limit=3)
    assert [item["id"] for item in leads[:2]] == ["national", "apply"]


def test_enrolled_default_case_keeps_apply_and_national_first() -> None:
    service = _service()[0]
    service._campus.list_calendar = lambda **_: []  # type: ignore[attr-defined]
    enrolled = StudentProfile(id="s1", enrollment="enrolled")
    assert service.default_case("enroll", enrolled, NOW) == "apply"
    assert service.default_case("tuition", enrolled, NOW) == "national"


def test_irreversible_warn_includes_expulsion_and_cancelled_selection() -> None:
    from app.domain.journeys import is_irreversible_warn

    assert is_irreversible_warn("총동문회와 해동은 수여식에 불참하면 선발이 취소돼요.")
    assert is_irreversible_warn("기간 안에 수강신청과 납부를 안 하면 미등록제적 대상이 돼요.")
    assert is_irreversible_warn("제대 후 해당 학기에 복학하지 않으면 제적돼요.")
    assert is_irreversible_warn("재학생이 끝내 안 내면 제적될 수 있어요.")
    assert is_irreversible_warn("일반휴학한 학기의 성적은 인정되지 않아요.")
