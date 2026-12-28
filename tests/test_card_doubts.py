"""학생이 보는 상황 카드가 틀린 때를 말하면 운영자에게 올라온다."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from app.domain.campus import AcademicEvent
from app.domain.notice import Notice
from app.domain.periods import PeriodFinder
from app.seed.guide import journeys
from app.services.guide_service import GuideService
from tests.support.notices import due, read_notice

FIRST = read_notice(
    "first",
    "2027학년도 1학기 국가장학금 1차 신청 안내",
    due("1차 신청", "2027-01-07T18:00", "2026-11-24T09:00"),
    due("가구원 동의", "2027-01-14T18:00", kind="document"),
    posted="2026-11-20",
)
SECOND = read_notice(
    "second",
    "2027학년도 1학기 국가장학금 2차 신청 안내",
    due("2차 신청", "2027-03-16T18:00", "2027-02-03T09:00"),
    posted="2027-01-28",
)
NEED = "2027학년도 1학기 화도 및 동해장학금 1차 신청 안내"
ENROLL = read_notice(
    "enroll",
    "2027학년도 1학기 수강신청 공고",
    due("공과대 2~4학년 수강신청", "2027-02-18T15:00", "2027-02-18T10:00"),
    due("자연과학대 2~4학년 수강신청", "2027-02-19T15:00", "2027-02-19T10:00"),
    due("1학년 수강신청", "2027-02-22T15:00", "2027-02-22T10:00"),
    due("전체 학생 수강신청", "2027-02-23T15:00", "2027-02-23T10:00"),
    due("추가 신청", "2027-02-26T15:00", "2027-02-24T10:00"),
    due("수강정정", "2027-03-08T17:00", "2027-03-02T10:00"),
    due("폐강과목 수강정정", "2027-03-12T17:00", "2027-03-11T13:00"),
    due("수강포기", "2027-03-22T17:00", "2027-03-16T09:00"),
    posted="2026-12-21",
)
CALENDAR = [
    AcademicEvent("2027-02-18", "2027-02-23", "2027학년도 1학기 수강신청"),
    AcademicEvent("2027-08-17", "2027-08-20", "2학기 수강신청"),
]


class _Feed:
    """그때까지 올라온 공지만 있다."""

    def __init__(self, *notices: Notice) -> None:
        self.notices, self.today = notices, "9999"

    def for_students(self) -> list[Notice]:
        return [n for n in self.notices if n.posted_at <= self.today]


class _Campus:
    def list_calendar(self, start: str, end: str) -> list[AcademicEvent]:
        return [e for e in CALENDAR if e.end >= start and e.start <= end]


class _Stored:
    def get_by_id(self, _notice_id: str) -> None:
        return None


def _guide(*notices: Notice) -> GuideService:
    return GuideService(journeys(), _Feed(*notices), None, _Campus(), _Stored())  # type: ignore[arg-type]


def _found(guide: GuideService, at: str) -> list[tuple[str, str]]:
    return [(d.kind, d.id) for d in guide.doubts(datetime.fromisoformat(at))]


def test_a_card_that_asks_to_apply_after_the_end_is_found(monkeypatch) -> None:
    guide = _guide(FIRST)
    assert _found(guide, "2027-01-07T12:00") == []  # 아직 신청하는 중이다
    assert _found(guide, "2027-01-20T09:00") == []  # `1차 마감`이라고 보인다
    assert _found(_guide(FIRST, SECOND), "2027-02-10T09:00") == []  # 2차 날짜가 보인다
    monkeypatch.setattr(PeriodFinder, "just_closed", lambda *_: None)  # 카드가 `마감`을 잃었다
    [doubt] = guide.doubts(datetime(2027, 2, 10, 9))
    assert (doubt.id, doubt.day) == ("ended/tuition/national/2027-01-07", "2027-01-07")
    assert doubt.why == "1.7 마감"


def test_a_result_notice_does_not_hide_the_end(monkeypatch) -> None:
    monkeypatch.setattr(PeriodFinder, "just_closed", lambda *_: None)
    work = read_notice(
        "work",
        "2027년도 1학기 국가근로장학금(사업) 학생 신청기간 안내",
        due("신청", "2027-01-07T18:00", "2026-11-24T09:00"),
        posted="2026-11-24",
    )
    title = "2027학년도 1학기 국가근로장학금(사업) 장학생 선발 확정 안내"
    chosen = read_notice("chosen", title, posted="2027-02-24")
    found = _found(_guide(work, chosen), "2027-03-01T09:00")
    assert found == [("ended", "ended/earn/work/2027-01-07")]


def test_a_second_reminder_of_the_same_application_is_not_the_next_one(monkeypatch) -> None:
    monkeypatch.setattr(PeriodFinder, "just_closed", lambda *_: None)
    title = "2027학년도 1학기 국가장학금 1차 신청 재안내"
    again = read_notice("again", title, due("1차 신청", "2026-12-26"), posted="2026-12-10")
    found = _found(_guide(FIRST, again), "2027-02-10T09:00")
    assert found == [("ended", "ended/tuition/national/2027-01-07")]
    unread = read_notice("second", SECOND.title, posted="2027-01-28")
    kinds = {kind for kind, _ in _found(_guide(FIRST, unread), "2027-02-10T09:00")}
    assert kinds == {"dayless"}


def test_a_card_led_by_its_steps_is_looked_at_too(monkeypatch) -> None:
    monkeypatch.setattr(PeriodFinder, "just_closed", lambda *_: None)
    title = "2027학년도 1학기 성적우수 및 프론티어장학금 신청 안내"
    merit = read_notice("merit", title, due("신청", "2026-12-14T17:00"), posted="2026-11-23")
    need = read_notice("need", NEED, due("신청", "2027-01-15T17:00"), posted="2026-12-31")
    guide = _guide(merit, need)
    turns = guide.turns(date(2027, 1, 31), datetime(2027, 1, 4, 9))
    assert [t.id for t in turns] == ["turn/tuition/campus/2027-01-15"]
    assert _found(guide, "2027-01-10T09:00") == []
    assert _found(guide, "2027-01-20T09:00") == [("ended", "ended/tuition/campus/2027-01-15")]


def test_an_old_ending_waits_for_the_next_term() -> None:
    assert _found(_guide(FIRST), "2027-08-10T09:00") == []


def test_a_notice_that_came_without_a_day_is_found() -> None:
    blank = read_notice("need", NEED, posted="2026-12-31")
    guide = _guide(blank)
    assert _found(guide, "2026-12-31T20:00") == []  # 아직 읽는 중일 수 있다
    [doubt] = guide.doubts(datetime(2027, 1, 1, 9))
    assert (doubt.kind, doubt.url) == ("dayless", "/notice/?id=need")
    assert doubt.why == "화도·동해장학금 신청"
    assert _found(guide, "2027-03-15T09:00") == []  # 두 달이 지나면 손쓸 때가 아니다


def test_a_deadline_with_an_unknown_name_is_a_missing_day_too() -> None:
    odd = read_notice("need", NEED, due("서류 도착", "2027-01-15"), posted="2026-12-31")
    known = read_notice("need", NEED, due("신청", "2027-01-15"), posted="2026-12-31")
    assert _found(_guide(odd), "2027-01-02T09:00") == [("dayless", "dayless/tuition/campus/need")]
    assert _found(_guide(known), "2027-01-02T09:00") == []


def test_a_day_the_school_only_planned_is_a_known_day() -> None:
    """복학 공고의 `수강신청 기간(예정)`은 신청 마감이 아니라 일정이다. 날은 학사일정이 보인다."""
    back = read_notice(
        "back",
        "2027학년도 1학기 복학 일정 및 절차 안내 공고",
        due("복학 신청", "2027-02-26", "2027-02-01"),
        due("수강신청 기간(예정)", "2027-02-23", "2027-02-18", "event"),
        due("복학생 등록금 납부(예정)", "2027-02-26", "2027-02-15", "event"),
        due("예비군 편성 신고", "2027-03-08", "2027-02-01"),
        posted="2026-12-14",
    )
    assert _found(_guide(back), "2026-12-30T09:00") == []


def test_the_term_in_the_title_decides_when_an_application_is_over(monkeypatch) -> None:
    """2학기 2차는 11월에 끝나도 2학기의 신청이다. 새 학기에는 다음 공지를 기다린다."""
    monkeypatch.setattr(PeriodFinder, "just_closed", lambda *_: None)
    title = "2026학년도 2학기 화도 및 동해장학금 2차 신청 안내"
    late = read_notice("late", title, due("신청", "2026-11-18T17:00"), posted="2026-10-27")
    assert _found(_guide(late), "2026-12-20T09:00") == []


def test_results_and_paid_notices_need_no_day() -> None:
    paid = read_notice("p", "2027학년도 1학기 국가장학금 1차 신청 결과 안내", posted="2027-01-20")
    assert _found(_guide(paid), "2027-01-22T09:00") == []


def test_the_days_a_card_turns_are_listed_once_a_day() -> None:
    turns = _guide(FIRST, ENROLL).turns(date(2027, 3, 1), datetime(2027, 1, 7, 9))
    assert [t.day for t in turns if t.id.startswith("turn/tuition/national/")] == ["2027-01-07"]
    enroll = [t.day for t in turns if t.id.startswith("turn/enroll/apply/")]
    assert enroll == ["2027-02-18", "2027-02-19", "2027-02-22", "2027-02-23", "2027-02-26"]
    assert _guide(FIRST).turns(date(2027, 3, 1), datetime(2027, 1, 7, 18, 1)) == []


def test_crowded_days_are_read_from_the_enrollment_notice() -> None:
    days = _guide(ENROLL).crowded_days(datetime(2027, 1, 4, 9))
    opening = ["02-18", "02-19", "02-22", "02-23", "02-24", "03-02"]
    assert sorted(days) == [f"2027-{d}" for d in opening]
    assert sorted(_guide(ENROLL).crowded_days(datetime(2027, 2, 23, 9)))[0] == "2027-02-23"


def test_a_crowded_day_without_an_opening_hour_is_still_a_day() -> None:
    only_end = read_notice(
        "e", "2027학년도 1학기 수강신청 공고", due("2~4학년 수강신청", "2027-02-17T15:00")
    )
    assert list(_guide(only_end).crowded_days(datetime(2027, 1, 4, 9))) == ["2027-02-17"]


def _next(notice: Notice, **changes: object) -> Notice:
    """같은 공지가 여섯 달 뒤 2학기에 올라온 것."""

    def later(raw: str) -> str:
        moved = datetime.fromisoformat(raw) + timedelta(days=182)
        return moved.isoformat(timespec="minutes")[: len(raw)]

    days = [
        due(d.label, later(d.ends_at), later(d.starts_at) if d.starts_at else None, d.kind)
        for d in notice.deadlines
    ]
    return read_notice(
        f"{notice.id}-2",
        str(changes.get("title", notice.title.replace("1학기", "2학기"))),
        *(days if changes.get("has_days", True) else ()),
        posted=later(notice.posted_at),
    )


def _year(*notices: Notice) -> dict[str, tuple[str, str]]:
    """2027년 1월부터 9월까지 날마다 본다. 걸린 것마다 처음 날과 마지막 날."""
    guide = _guide(*notices)
    seen: dict[str, tuple[str, str]] = {}
    day = datetime(2027, 1, 1, 9)
    while day < datetime(2027, 10, 1):
        today = day.date().isoformat()
        guide._feed.today = today  # type: ignore[attr-defined]
        for doubt in guide.doubts(day):
            seen[doubt.id] = (seen.get(doubt.id, (today,))[0], today)
        day += timedelta(days=1)
    return seen


def test_nine_months_pass_and_only_what_is_wrong_comes_up() -> None:
    usual = _year(FIRST, SECOND, ENROLL, _next(FIRST), _next(SECOND), _next(ENROLL))
    # 카드의 `마감`이 학기가 끝나기 전에 풀렸을 때만 나온다
    assert {i.split("/2027")[0] for i in usual} <= {
        "ended/tuition/national",
        "ended/enroll/change",
    }
    assert all(last[5:] in {"04-30", "09-30"} for _, last in usual.values())

    blank = _year(FIRST, SECOND, ENROLL, _next(FIRST, has_days=False))
    assert blank["dayless/tuition/national/first-2"][0] == "2027-05-22"
