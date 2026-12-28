"""신청하지 않은 학생에게 마감이 아닌 날과, 원문에 없는 날을 가린다."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.ai.grounding import GroundingValidator
from app.adapters.ai.llm_analyzers import money_only
from app.api.app_factory import create_app
from app.config import AppConfig
from app.domain.benefit import amount_for_all, amounts_that_differ
from app.domain.deadline_label import distinct_labels
from app.domain.deadline_steps import keep_as_deadlines, names_only_month
from app.domain.eligibility import Condition, Duty, EligibilityCriteria, Program, Role
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice, NoticePurpose
from app.domain.notice_doubts import NoticeDoubts
from tests.support.notices import make_notice

NOW = datetime(2027, 1, 5, 9, 0)
APPLY, DOCUMENT = DeadlineKind.APPLY, DeadlineKind.DOCUMENT
RESULT, EVENT = DeadlineKind.RESULT, DeadlineKind.EVENT


def _day(label: str, kind: DeadlineKind, ends_at: str, starts_at: str = "", quote: str = ""):
    return DeadlineSpec(
        label=label, kind=kind, starts_at=starts_at or None, ends_at=ends_at, evidence_quote=quote
    )


def _notice(*days: DeadlineSpec, title: str = "모집 안내", **more) -> Notice:
    usual = {"source_board": "main", "department": "교육지원팀", "purpose": NoticePurpose.MONEY}
    return make_notice("n", title, *days, **(usual | more))


def test_registration_of_the_chosen_does_not_keep_a_notice_open() -> None:
    applied = _day("원서접수", APPLY, "2026-12-11")
    result = _day("합격자 발표", RESULT, "2027-01-19")
    enroll = _day("합격자 등록", APPLY, "2027-01-22", "2027-01-19")
    notice = _notice(applied, result, enroll)

    assert notice.is_closed(NOW)
    primary = notice.primary_deadline_for(NOW)
    assert primary is not None and primary.label == "원서접수"
    assert notice.settled_deadlines()[2].kind is EVENT  # 일정에는 그대로 남는다


def test_a_notice_for_the_chosen_keeps_their_deadline() -> None:
    enroll = _day("합격자 등록", APPLY, "2027-01-22")
    other = _day("서류 제출", DOCUMENT, "2027-01-10")
    assert not _notice(enroll, other, title="합격자 등록 안내").is_closed(datetime(2027, 1, 20))
    assert not _notice(enroll).is_closed(NOW)


def test_papers_after_the_last_result_are_for_the_chosen() -> None:
    days = (
        _day("신청", APPLY, "2026-12-24"),
        _day("면접 발표", RESULT, "2027-01-29"),
        _day("서류 업로드", DOCUMENT, "2027-02-15", "2027-02-01"),
    )
    assert _notice(*days).is_closed(NOW)
    second = _day("2차 서류 제출", DOCUMENT, "2027-02-15", "2027-02-01")
    assert not _notice(*days[:2], second).is_closed(NOW)
    second = _day("2차 신청", APPLY, "2027-02-15", "2027-02-01")
    assert not _notice(*days[:2], second).is_closed(NOW)


def test_papers_before_the_result_stay_a_deadline() -> None:
    days = (
        _day("신청", APPLY, "2027-01-04"),
        _day("서류 제출", DOCUMENT, "2027-01-08"),
        _day("발표", RESULT, "2027-01-20"),
    )
    assert not _notice(*days).is_closed(NOW)


@pytest.mark.parametrize(
    ("quote", "ends_at", "only_month"),
    [
        ("’26. 8. ~ 12. (5개월)", "2026-12-31", True),
        ("모집기간: 10월 ~ 12월", "2026-12-31", True),
        ("2026. 12. 1. ~ 12. 31.", "2026-12-31", False),
        ("12월 31일까지", "2026-12-31", False),
        ("12/31(목) 18:00", "2026-12-31", False),
        ("2027년 2월 말까지", "2027-02-28", False),
        ("~ 2월 말일", "2027-02-28", False),
        ("1월 중 12일까지", "2027-01-12", False),
        ("", "2026-12-31", False),
        ("1. 신청기간: 2027. 1. 4.(월) ~ 1. 31.(일)", "2027-01-31", False),
        ("2. 접수기간 : 2027. 2. 1.(월) ~ 2. 28.(일) 18:00까지", "2027-02-28T18:00", False),
        ("2027년 2월 졸업예정자: 2027. 2. 28.까지 신청", "2027-02-28", False),
        ("1월 31일까지 신청 (1월 중 개별 연락)", "2027-01-31", False),
        ("11월 중순 ~ 11월 30일", "2026-11-30", False),
        ("1. 접수: 2027. 1. 4. ~ 31.", "2027-01-31", False),
        ("2027년 1월 중", "2027-01-31", True),
    ],
)
def test_a_month_is_not_a_day(quote: str, ends_at: str, only_month: bool) -> None:
    assert names_only_month(_day("신청", APPLY, ends_at, quote=quote)) is only_month


def test_a_month_is_told_in_words_and_closes_when_it_is_over() -> None:
    notice = _notice(
        _day("신청", APPLY, "2027-01-31", quote="8. ~ 1. (6개월)"),
        _day("근무", EVENT, "2027-08-14", "2027-07-23"),
        eligibility=EligibilityCriteria(duties=(Duty("유니폼 반납"),)),
    )
    shown = notice.to_detail_dict(NOW)
    assert shown["primary_deadline"] is None and shown["dday"] is None
    assert [d["label"] for d in shown["deadlines"]] == ["근무"]
    assert shown["eligibility"]["duties"] == ["1월 중 신청 마감", "유니폼 반납"]
    assert not notice.is_closed(NOW)
    assert notice.is_closed(datetime(2027, 2, 1, 1))


def test_a_recruiting_month_stays_open_until_it_is_over() -> None:
    winter = _day("신청", APPLY, "2026-12-31", quote="모집기간 ’26. 8. ~ 12. (5개월)")
    long_ago = replace(_notice(winter), posted_at="2026-08-20")
    assert not long_ago.is_closed(datetime(2026, 11, 15))
    lesson = _day("1차 교육", EVENT, "2026-12-05", quote="12. 5.")
    assert not _notice(winter, lesson).is_closed(datetime(2026, 12, 10))

    first = _day("1차 신청", APPLY, "2026-11-30", quote="1차: ~11. 30.")
    second = _day("2차 신청", APPLY, "2027-01-31", quote="2차: 2027년 1월 중")
    both = _notice(first, second)
    assert not both.is_closed(datetime(2026, 12, 15))
    assert both.primary_deadline_for(datetime(2026, 12, 15)) is None
    assert both.is_closed(datetime(2027, 2, 1, 1))


def test_a_work_period_written_in_months_stays_on_the_schedule() -> None:
    work = _day("공사", EVENT, "2027-02-28", "2026-12-01", quote="공사기간: 2026. 12. ~ 2027. 2.")
    assert [d.label for d in _notice(work).settled_deadlines()] == ["공사"]


@pytest.mark.parametrize(
    ("label", "kind", "starts_at", "ends_at", "quote", "stays"),
    [
        ("미선발자 추가 신청", APPLY, "", "2027-01-08", "", True),
        ("불합격자 재시험 신청", APPLY, "", "2027-01-08", "", True),
        ("예비 합격자 신청", APPLY, "", "2027-01-08", "", True),
        ("서류 제출", DOCUMENT, "", "2027-01-08", "잔여석 모집 서류 제출", True),
        ("합격자 신청", APPLY, "2026-12-20", "2027-01-08", "", False),
        ("합격자 등록", APPLY, "2026-12-20", "2027-01-08", "", False),
        ("선발자 서약서", DOCUMENT, "", "2027-01-08", "", False),
    ],
)
def test_only_steps_of_the_chosen_are_taken_out(
    label: str, kind: DeadlineKind, starts_at: str, ends_at: str, quote: str, stays: bool
) -> None:
    applied = _day("1차 신청", APPLY, "2026-12-10")
    result = _day("1차 발표", RESULT, "2026-12-15")
    notice = _notice(applied, result, _day(label, kind, ends_at, starts_at, quote))
    assert notice.is_closed(NOW) is not stays
    # 규칙으로 닫은 공지는 관리자가 확인한다
    if not stays:
        assert NoticeDoubts(notice, NOW).found() == [f"닫았는데 남은 날: {label} 01-08"]


def test_students_chosen_elsewhere_may_still_apply() -> None:
    first = _day("재학생 신청", APPLY, "2027-01-04")
    fresh = _day("정시 합격자 신청", APPLY, "2027-02-08", "2027-02-03")
    assert not _notice(first, fresh).is_closed(datetime(2027, 1, 20))


@pytest.mark.parametrize(
    ("headline", "branches", "shown"),
    [
        ("35만원", {"대학생": "35만원", "인재": "50만원", "고등학생": "1만원"}, "35만~50만원"),
        ("월 2,500위안", {"학사": "월 2,500위안", "박사": "월 3,500위안"}, "월 2,500~3,500위안"),
        ("월 700 HUF", {"석사": "월 700 HUF", "박사": "월 최대 1,800 HUF"}, "월 700~1,800 HUF"),
        ("최대 30만원", {"가": "최대 10만원", "나": "최대 30만원"}, "최대 30만원"),
        ("학기별 50만원", {"부울경": "학기별 50만원", "건설": "학기별 50만원"}, "학기별 50만원"),
        ("100만원", {"가": "1억원", "나": "100만원"}, "100만원"),
        ("학비 + 5만원", {"가": "5만원", "나": "8만원"}, "학비 + 5만원"),
        ("", {"가": "월 50만원", "나": "월 80만원"}, ""),
        ("학비 + 2만원", {"가": "학비 + 2만원", "나": "학비 + 3만원"}, "학비 + 2만~3만원"),
    ],
)  # fmt: skip
def test_different_amounts_become_a_range(headline: str, branches: dict, shown: str) -> None:
    assert amount_for_all(headline, [Program(k, v) for k, v in branches.items()]) == shown


def test_only_the_part_that_differs_is_shown_beside_a_branch() -> None:
    def shown(**branches: str) -> list[str]:
        return list(amounts_that_differ(Program(k, v) for k, v in branches.items()).values())

    assert shown(가="등록금 + 50만원", 나="등록금 + 50만원") == ["", ""]
    assert shown(가="학비 + 월 2만원 + 기숙사", 나="학비 + 월 3만원 + 기숙사", 다="") == [
        "월 2만원",
        "월 3만원",
        "",
    ]
    assert shown(생활비="월 50만원", 기숙사="기숙사") == ["월 50만원", ""]
    assert shown(가="월 50만원", 나="") == ["월 50만원", ""]


def _doubts(*conditions: Condition, programs: tuple[Program, ...] = (), **more) -> list[str]:
    who = EligibilityCriteria(conditions=conditions, programs=programs, quoted=True)
    return NoticeDoubts(_notice(eligibility=who, **more), NOW).found()


def test_the_words_of_the_original_fill_an_open_branch() -> None:
    programs = (Program("Linux", "", "관심있는 학생"), Program("DevNet"))
    notice = _notice(eligibility=EligibilityCriteria(programs=programs, quoted=True))
    shown = notice.to_detail_dict(NOW)["eligibility"]["programs"]
    assert [(p["name"], p["open_to"]) for p in shown] == [
        ("Linux", "관심있는 학생"),
        ("DevNet", ""),
    ]
    assert _doubts(programs=programs) == ["조건이 빈 갈래: DevNet"]


def test_doubtful_values_are_found() -> None:
    late = Condition("대학원생은 미취업 전일제만", Role.EXCEPTION)
    assert _doubts(late) == ["예외에 든 필수 조건: 대학원생은 미취업 전일제만"]
    assert _doubts(Condition("기초·차상위는 성적 기준 미적용", Role.EXCEPTION)) == []
    lumped = Condition("과정별 HSK 3급 또는 4급 이상")
    names = (Program("학사", "", "고졸"), Program("석사", "", "학사 졸업자"))
    assert _doubts(lumped, programs=names) == ["뭉친 조건: 과정별 HSK 3급 또는 4급 이상"]
    tuition = "지원 내용: 등록금 전액 및 생활비 50만원"
    assert _doubts(body_text=tuition, benefit_text="학기별 50만원") == ["빠진 혜택: 등록금 전액"]
    assert _doubts(body_text=tuition, benefit_text="등록금 전액 + 학기별 50만원") == []
    assert _doubts(body_text="수강료: 300,000원") == ["빠진 비용: 수강료: 300,000원"]


def test_a_guessed_day_is_doubtful() -> None:
    guessed = _day("신청", APPLY, "2027-01-12", quote="연수 시작 14일 전까지")
    written = _day("신청", APPLY, "2027-01-12", quote="1. 12.(화)까지")
    assert NoticeDoubts(_notice(guessed), NOW).found() == ["근거에 없는 날: 신청 01-12"]
    assert NoticeDoubts(_notice(written), NOW).found() == []


def test_the_owner_sees_doubtful_open_notices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    values = {"DATA_DIR": str(tmp_path), "TESTING": "1", "ADMIN_TOKEN": "t" * 40}
    for name, value in (values | {"SYNC_ENABLED": "false"}).items():
        monkeypatch.setenv(name, value)
    app = create_app(AppConfig.from_env())
    container = app.state.container
    who = EligibilityCriteria(programs=(Program("가"), Program("나", "", "누구나")), quoted=True)
    far, past = _day("신청", APPLY, "2099-01-10"), _day("신청", APPLY, "2020-01-10")
    good = EligibilityCriteria(conditions=(Condition("재학생"),), quoted=True)
    rows = [
        _notice(far, eligibility=who),
        replace(_notice(past, eligibility=who), id="closed"),
        replace(_notice(far, eligibility=good), id="good"),
    ]
    container.notice_repo.upsert_many(rows)
    client = TestClient(app)

    assert client.get("/api/v1/admin/notices").status_code == 401
    found = client.get("/api/v1/admin/notices", headers={"X-Admin-Token": "t" * 40}).json()
    assert [(i["id"], i["reasons"]) for i in found["items"]] == [("n", ["조건이 빈 갈래: 가"])]


def test_a_result_that_picks_nobody_does_not_close_the_notice() -> None:
    applied = _day("재단 신청", APPLY, "2026-12-24")
    income = _day("소득구간 발표", RESULT, "2026-12-28")
    papers = _day("학과 서류", DOCUMENT, "2027-01-08")
    assert not _notice(applied, income, papers).is_closed(NOW)


def test_people_admitted_another_way_keep_their_own_deadline() -> None:
    days = (
        _day("재학생 신청", APPLY, "2027-01-10"),
        _day("재학생 발표", RESULT, "2027-01-20", quote="선발 결과 발표"),
        _day("정시 합격자 신청", APPLY, "2027-02-08", "2027-02-03"),
    )
    assert not _notice(*days).is_closed(datetime(2027, 1, 25))
    paid = _day("재학생 납부", APPLY, "2027-01-29")
    fresh = _day("신입학 합격자 등록금 납부", APPLY, "2027-02-12", "2027-02-10")
    assert not _notice(paid, fresh).is_closed(datetime(2027, 2, 5))
    unknown = _day("합격자 등록", APPLY, "2027-02-12")
    assert not _notice(paid, unknown).is_closed(datetime(2027, 2, 5))


@pytest.mark.parametrize(
    ("quote", "ends_at", "written_on"),
    [
        ("1월 신청기간: 4일(월) ~ 31일(일)", "2027-01-31", ""),
        ("2월 | 1일~28일", "2027-02-28", ""),
        ("1. 신청기간: 1. 4. ~ 2. 1. 00:00까지", "2027-01-31T23:59", "2027-02-01"),
    ],
)
def test_the_last_day_can_be_written_apart(quote: str, ends_at: str, written_on: str) -> None:
    day = replace(_day("신청", APPLY, ends_at, quote=quote), written_on=written_on)
    assert not names_only_month(day)


def test_a_recruiting_month_in_the_body_is_kept() -> None:
    quote = "모집기간 ’26. 8. ~ 12. (5개월)"
    months = _day("신청", APPLY, "2026-12-31", quote=quote)
    [kept] = GroundingValidator().validate((months,), f"자원봉사 안내\n{quote}")
    assert kept.ends_at == "2026-12-31"
    assert GroundingValidator().validate((months,), "자원봉사 안내") == ()


def test_an_aside_that_limits_the_money_stays() -> None:
    assert money_only("등록금(일부) + 월 5만원(식비 포함)") == "등록금(일부) + 월 5만원"
    assert money_only("최대 USD 20,000") == "최대 USD 20,000"
    limits = [Program("가", "등록금(최대 35만원)"), Program("나", "등록금(최대 50만원)")]
    assert amount_for_all("등록금(최대 35만원)", limits) == "등록금(최대 35만원)"


@pytest.mark.parametrize(
    ("label", "kind", "ends_at", "quote"),
    [
        ("합격자 발표", RESULT, "2027-01-31", "합격자 발표: 2027년 1월 중 개별 통보"),
        ("수여식", EVENT, "2027-02-28", "수여식: 2027년 2월 중순 예정"),
        ("오리엔테이션", EVENT, "2027-03-31", "오리엔테이션: 2027. 3. (추후 공지)"),
    ],
)
def test_a_month_of_an_event_does_not_become_a_day(
    label: str, kind: DeadlineKind, ends_at: str, quote: str
) -> None:
    assert GroundingValidator().validate((_day(label, kind, ends_at, quote=quote),), quote) == ()


def test_the_admitted_of_this_very_notice_are_chosen() -> None:
    days = (
        _day("원서접수", APPLY, "2026-12-10"),
        _day("합격자 발표", RESULT, "2027-01-04"),
        _day("편입 합격자 등록", APPLY, "2027-01-22", "2027-01-19"),
    )
    assert _notice(*days, title="2027학년도 편입학 모집요강").is_closed(NOW)
    assert not _notice(*days, title="생활관 입사 안내").is_closed(NOW)


@pytest.mark.parametrize(
    ("quote", "starts_at", "ends_at", "kept"),
    [
        ("합격발표: 1월 둘째 주 예정", "2027-01-11", "2027-01-17", None),
        ("활동기간: 2027년 2월 ~ 11월", "2027-02-01", "2027-11-30", None),
        ("특강: 1/18(월)부터 매주", "2027-01-18T10:00", "2027-02-18T13:00", "2027-01-18T10:00"),
        ("교육: 2027. 1. 11. ~ 1. 13.", "2027-01-11", "2027-01-13", "2027-01-13"),
        ("발표 | 25일(월)", "", "2027-01-25", "2027-01-25"),
        ("", "", "2027-01-25", "2027-01-25"),
    ],
)  # fmt: skip
def test_days_counted_by_the_reader_are_not_shown(
    quote: str, starts_at: str, ends_at: str, kept: str | None
) -> None:
    day = replace(_day("행사", EVENT, ends_at, starts_at, quote), from_image=True)
    found = GroundingValidator().validate((day,), "")
    assert [d.ends_at for d in found] == ([kept] if kept else [])


def test_a_weekly_class_without_an_end_does_not_close_the_notice() -> None:
    weekly = _day("수업", EVENT, "2027-01-19", "2027-01-19", "매주 화요일 진행: 1/19(화)부터")
    assert not _notice(weekly).is_closed(datetime(2027, 1, 25))
    for hours in ("14시부터 16시까지", "14:00부터", "14시부터"):
        once = _day("특강", EVENT, "2027-01-19", "2027-01-19", f"일시: 1/19(화) {hours}")
        assert _notice(once).is_closed(datetime(2027, 1, 25))


def test_a_deadline_is_not_lowered_to_an_event_by_a_second_reading() -> None:
    old = (_day("교육 이수", APPLY, "2026-12-31"), _day("발표", RESULT, "2027-01-20"))
    term = "교육 기간: 2026년 5월 1일 ~ 12월 31일"
    lowered = (
        _day("교육 기간", EVENT, "2026-12-31", quote=term),
        _day("발표", RESULT, "2027-01-20"),
    )
    kept = keep_as_deadlines(lowered, old)
    assert [(d.label, d.kind) for d in kept] == [("교육 기간", APPLY), ("발표", RESULT)]
    # 같은 날에 마감이 따로 있으면 행사는 행사다
    party = (_day("신청", APPLY, "2026-12-31"), _day("송년회", EVENT, "2026-12-31"))
    assert keep_as_deadlines(party, old) == party
    assert keep_as_deadlines(lowered, ()) == lowered
    # 언제까지라는 말이 없으면 행사를 마감으로 잘못 읽었던 것이다
    talk = (_day("특강", EVENT, "2026-12-31", quote="12월 31일 특강"),)
    assert keep_as_deadlines(talk, old) == talk


def test_papers_of_a_notice_for_the_accepted_stay_a_deadline() -> None:
    title = "단기 현장실습 최종제출서류 안내 (최종합격자 대상)"
    report = _day("최종 서류 제출", DOCUMENT, "2027-02-28")
    before = _day("사전신고", APPLY, "2026-12-18")
    result = _day("합격 발표", RESULT, "2026-12-20")
    assert not _notice(before, result, report, title=title).is_closed(NOW)


def test_dates_with_the_same_name_say_whose_they_are() -> None:
    said = [
        "1차 발표(동반입대·연고지·직계가족병)",
        "1차 발표(기술행정병·해군·해병대·공군)",
        "최종 발표(33경호병)",
        "신청(1/5 에이전틱AI 초급반)",
        "신청(1/12 학생상담 기법)",
    ]
    kinds = [RESULT, RESULT, RESULT, APPLY, APPLY]
    assert distinct_labels(said, kinds) == [
        "동반입대·연고지·직계가족병 1차 발표",
        "기술행정병·해군·해병대·공군 1차 발표",
        "최종 발표(33경호병)",
        "에이전틱AI 초급반 신청",
        "학생상담 기법 신청",
    ]
    but = [
        "1차 발표(육군 전문특기병, 유해발굴기록병·의장병 제외)",
        "1차 발표(동반입대·연고지·직계가족병)",
    ]
    assert distinct_labels(but, [RESULT, RESULT]) == [but[0], "동반입대·연고지·직계가족병 1차 발표"]
    # 겹치지 않으면 전처럼 짧게 둔다
    assert distinct_labels(["신청 기간", "서류 제출 마감"], [APPLY, DOCUMENT]) == [
        "신청",
        "서류 제출",
    ]


def _due(label: str, ends_at: str, kind: str = "apply") -> DeadlineSpec:
    return DeadlineSpec(label, DeadlineKind(kind), ends_at)


def test_taking_an_application_back_is_not_a_deadline() -> None:
    title = "2026학년도 전기 졸업연기 및 조기졸업 신청 안내"
    days = (_due("졸업연기 신청", "2026-10-12"), _due("졸업연기 취소", "2026-12-28"))
    notice = _notice(*days, title=title)
    assert [d.label for d in notice.actionable_deadlines()] == ["졸업연기 신청"]
    assert notice.is_closed(datetime(2026, 12, 28, 9))
    only = _notice(_due("수강 철회", "2027-04-02"), title="수강 철회 안내")
    assert not only.is_closed(datetime(2027, 4, 1))


def test_a_step_of_another_procedure_does_not_keep_the_notice_open() -> None:
    applying = _due("1차 신청", "2027-01-07T18:00")
    others = (_due("우선감면 희망 복학생 복학 신청", "2027-02-01"), _due("최신화", "2027-04-28"))
    notice = _notice(applying, *others, title="2027학년도 1학기 국가장학금 1차 신청 안내")
    assert notice.primary_deadline_for(datetime(2027, 1, 2)) == applying
    assert notice.is_closed(datetime(2027, 1, 8, 9))
    returning = _notice(_due("복학 신청", "2027-02-26"), title="복학 일정 및 절차 안내")
    assert not returning.is_closed(datetime(2027, 1, 8))


def test_more_seats_in_a_course_are_deadlines_of_their_own() -> None:
    """제목에 `수강`이 없어도 과목을 더 여는 날이다(공지 dept-ee-640)."""
    first = _due("수강신청 변경기간 여석 증원", "2026-09-07T10:00")
    last = _due("마지막 수강정정기간 여석 증원", "2026-09-08T10:00")
    notice = _notice(first, last, title="여석 증원과목 추가(9/8 10시 증원예정 4과목)")
    assert notice.actionable_deadlines() == [first, last]
    assert notice.primary_deadline_for(datetime(2026, 9, 6)) == first


def test_getting_money_back_does_not_keep_the_notice_open() -> None:
    paying = _due("수강료 납부", "2026-12-11")
    back = (_due("전액 환불 마감", "2026-12-21"), _due("15일 수업 1/2 환불 마감", "2027-01-04"))
    notice = _notice(_due("수강신청", "2026-11-20"), paying, *back, title="동계 계절수업 안내")
    assert notice.primary_deadline_for(datetime(2026, 12, 1)) == paying
    assert notice.is_closed(datetime(2026, 12, 12))
    only = _notice(_due("등록금 환불 신청", "2027-03-15"), title="등록금 환불 신청 안내")
    assert not only.is_closed(datetime(2027, 3, 1))


def test_papers_and_plain_names_stay_deadlines() -> None:
    """가구원 동의를 놓치면 떨어진다. 신청이 끝나도 서류 마감까지는 보인다."""
    papers = _due("서류제출 및 가구원 동의", "2027-01-14T18:00", "document")
    notice = _notice(_due("1차 신청", "2027-01-07T18:00"), papers, title="국가장학금 1차 신청 안내")
    assert notice.primary_deadline_for(datetime(2027, 1, 8)) == papers
    late = _due("성적증명서 이메일 보완", "2027-01-18", "document")
    assert not _notice(_due("신청", "2027-01-04"), late).is_closed(datetime(2027, 1, 10))
    grades = (_due("1학년", "2027-02-22"), _due("추가 신청", "2027-02-20"))
    assert not _notice(*grades).is_closed(datetime(2027, 2, 21))
    assert not _notice(_due("출석 인정", "2027-01-08")).is_closed(datetime(2027, 1, 2))


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        (
            "등록금 전액 + 생활비 월 50만원 + 해외연수 지원(최대 300만원, 1회)",
            "등록금 전액 + 생활비 월 50만원",
        ),
        (
            "학기당 등록금 범위 안에서 전액 지원(국립대 평균 등록금 한도, 사립대는 차액 본인 부담, "
            "계절학기와 재수강은 제외)",
            "학기당 등록금 범위 안에서 전액 지원",
        ),
    ],
)
def test_the_card_amount_is_cut_only_between_parts(given: str, shown: str) -> None:
    assert money_only(given) == shown


def test_whose_day_it_is_survives_when_there_are_many() -> None:
    said = [
        "2~4학년(인공지능융합·공과·인문사회과학·경영대) 수강신청",
        "2~4학년(전자정보공과·자연과학·정책법학·참빛인재대) 수강신청",
        "폐강 공고",
    ]
    assert distinct_labels(said, [APPLY, APPLY, RESULT]) == said
    # 하나뿐이면 짧은 이름으로 충분하다
    assert distinct_labels(said[:1], [APPLY]) == ["신청"]
    # 이름에 날짜가 섞였으면 날짜 칸과 겹친다
    long_day = "12월 18일 17시까지 학부 사무실에 내는 신청서"
    assert distinct_labels([long_day, "2차 신청"], [APPLY, APPLY]) == ["신청", "2차 신청"]


def test_a_day_inside_the_name_does_not_erase_the_name() -> None:
    said = ["온라인 설명회(12월 22일 선택)", "온라인 설명회(12월 23일, 양일 중 선택)"]
    assert distinct_labels(said, [EVENT, EVENT]) == ["온라인 설명회", "온라인 설명회"]


def test_the_hours_of_every_day_stay_with_a_long_name() -> None:
    """날마다 여는 시각이 사라지면 첫날부터 끝날까지 이어지는 것으로 읽힌다."""
    said = [
        "전체 재학생 수강 정정 (매일 10~17시)",
        "2.23. 이후 복학·미신청 재학생 수강신청 (매일 10~15시)",
        "수강포기 신청 (매일 09~17시)",
        "학과 사무실 업무시간 변경(월~금 10:00~16:00)",
    ]
    assert distinct_labels(said, [APPLY, APPLY, APPLY, EVENT]) == [
        "전체 재학생 수강 정정(매일 10~17시)",
        "2.23. 이후 복학·미신청 재학생 수강신청(매일 10~15시)",
        "수강포기 신청(매일 09~17시)",
        "학과 사무실 업무시간 변경(월~금 10:00~16:00)",
    ]
    # 줄인 이름을 다시 줄여도 같다
    assert distinct_labels(["수강 정정(매일 10~17시)"], [APPLY]) == ["수강 정정(매일 10~17시)"]


@pytest.mark.parametrize(
    ("said", "kind", "shown"),
    [
        (
            ["수강신청(1학년 2.10)", "수강신청(2학년 2.11)", "수강신청(3학년 2월 12일)"],
            APPLY,
            ["수강신청(1학년)", "수강신청(2학년)", "수강신청(3학년)"],
        ),
        (
            ["면접(공과대학 12.22(화))", "면접(인문대학 12.23(수))"],
            EVENT,
            ["면접(공과대학)", "면접(인문대학)"],
        ),
        (
            ["1차 신청(재학생, 1.5~1.9)", "1차 신청(신입생, 2.1~5)"],
            APPLY,
            ["1차 신청(재학생)", "1차 신청(신입생)"],
        ),
        (
            ["서류 제출(공과대학 12.22)", "서류 제출(인문대학 12.23)"],
            DOCUMENT,
            ["서류 제출(공과대학)", "서류 제출(인문대학)"],
        ),
        (["신청(초급반 1/5 18시까지)"], APPLY, ["초급반 신청"]),
        (["설명회(12.22 오후 2시)", "설명회(12.23 오후 2시)"], EVENT, ["설명회", "설명회"]),
        (["합격자 발표(2.5배수)"], RESULT, ["합격자 발표(2.5배수)"]),
        (
            ["수강신청(2.23. 이후 복학생)", "수강신청(전체)"],
            APPLY,
            ["수강신청(2.23. 이후 복학생)", "수강신청(전체)"],
        ),
    ],
)
def test_a_day_leaves_the_name_but_whose_day_it_is_stays(
    said: list[str], kind: DeadlineKind, shown: list[str]
) -> None:
    assert distinct_labels(said, [kind] * len(said)) == shown


def test_a_share_of_the_fee_is_not_a_day() -> None:
    """`2/3 환불`의 2/3을 2월 3일로 보면 이름이 `신청`이 되어 끝난 공지가 열린 것으로 보인다."""
    said = ["10일 수업 2/3 환불 포기", "15일 수업 1/2 환불 포기", "수강신청"]
    assert distinct_labels(said, [APPLY] * 3) == said


def test_days_to_get_money_back_do_not_keep_an_application_open() -> None:
    apply = _day("수강신청", APPLY, "2026-11-20")
    row = "개강 후 6일~8일 | 1/2 환불 | 12. 30.(수) ~ 1. 4.(월) | 수업 1/2 경과 전"
    back = replace(_day("신청", APPLY, "2027-01-04"), evidence_quote=row)
    notice = _notice(apply, back, title="동계 계절수업 수강신청 안내")
    assert [(d.label, d.kind) for d in notice.settled_deadlines()] == [
        ("수강신청", APPLY),
        ("1/2 환불", EVENT),
    ]
    assert notice.is_closed(datetime(2026, 12, 29))
    # 신청과 환불을 함께 말하는 줄은 신청하는 날이다. 환불을 알리는 공지에서는 그날이 마감이다
    for quote in (
        "신청 및 환불 기간: ~ 1. 4.(월)",
        "참가비 30만원(불참 시 환불 불가) | 1. 4.(월)까지",
        "참가비 3만원(중도 포기 시 1/2 환불) | 1. 4.(월)까지",
        "취소하면 전액 환불 | 1. 4.(월)까지",
    ):
        still = _notice(apply, replace(back, evidence_quote=quote), title="동계 계절수업 안내")
        assert still.settled_deadlines()[1].label == "신청"
        assert not still.is_closed(datetime(2026, 12, 29))
    assert not _notice(apply, back, title="수강료 환불 안내").is_closed(datetime(2026, 12, 29))


def test_an_event_is_never_left_without_a_name() -> None:
    said = "Adobe Creative Cloud 서비스 계약 기간"
    assert distinct_labels([said], [EVENT]) == [said]
