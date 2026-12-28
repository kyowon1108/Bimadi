from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from app.adapters.ai.grounding import GroundingValidator, amount_appears_in_text
from app.domain.deadline_label import settle_steps, short_deadline_label
from app.domain.departments import departments_named
from app.domain.notice import DeadlineKind, DeadlineSpec, EligibilityCriteria, Notice, NoticePurpose
from app.domain.notice_audience import is_for_most_students
from app.domain.ranking import NoticeRanker
from tests.support.notices import make_notice

NOW = datetime(2026, 12, 26, 3)


def _deadline(label: str, day: str, kind: DeadlineKind = DeadlineKind.APPLY) -> DeadlineSpec:
    return DeadlineSpec(label=label, kind=kind, ends_at=day)


def _notice(
    notice_id: str,
    title: str,
    *deadlines: DeadlineSpec,
    benefit: str = "",
    tags: tuple[str, ...] = (),
) -> Notice:
    return make_notice(
        notice_id,
        title,
        *deadlines,
        board_label="광운대 메인 공지",
        body_text="본문",
        purpose=NoticePurpose.MONEY,
        benefit_text=benefit,
        eligibility=EligibilityCriteria(tags=tags),
    )


def test_a_notice_closes_when_its_first_step_is_over() -> None:
    steps = settle_steps(
        (_deadline("학과 제출", "2026-12-11T15:00"), _deadline("재단 우편접수", "2026-12-28"))
    )
    assert [d.kind for d in steps] == [DeadlineKind.APPLY, DeadlineKind.EVENT]
    assert _notice("1", "운해장학재단 장학생 추천", *steps).is_closed(NOW)


def test_separate_rounds_stay_open() -> None:
    rounds = (_deadline("1차 신청", "2026-12-11"), _deadline("2차 신청", "2026-12-28"))
    assert settle_steps(rounds) == rounds


def test_a_date_is_not_a_label() -> None:
    assert short_deadline_label("12/28 마감", DeadlineKind.APPLY) == "신청"


def test_only_the_same_program_becomes_one_card() -> None:
    day = _deadline("신청", "2027-01-15")

    def cards(*titles: str) -> int:
        notices = [_notice(str(i), title, day, benefit="800만원") for i, title in enumerate(titles)]
        return len(NoticeRanker().rank(notices, None, NOW))

    assert cards("2027년도 문주장학재단 장학생 선발 안내", "문주장학재단 신규장학생 모집") == 1
    assert cards("희망나눔재단 장학생 선발(대학원생)", "희망나눔재단 장학생 선발(학부생)") == 2
    assert cards("미래에셋 장학생 모집", "미래에셋 해외교환 장학생 모집") == 2
    assert cards("희망나눔재단 1유형 장학생", "희망나눔재단 2유형 장학생") == 2


def test_staff_jobs_and_foreign_only_posts_leave_the_default_feed() -> None:
    show = is_for_most_students
    assert not show(_notice("1", "기간제 계약직원 채용 공고(총무처 재무팀)"))
    assert not show(_notice("2", "2학기 외국인 유학생 성적 장학금"))
    assert show(_notice("3", "의료 AI 연구개발직 채용"))
    assert show(_notice("4", "국제행사 봉사단 모집", tags=("외국인 유학생 가능",)))


def test_choosing_email_or_post_keeps_the_later_deadline() -> None:
    either = (_deadline("이메일 접수", "2027-01-05"), _deadline("우편 접수", "2027-01-10"))
    assert settle_steps(either, "이메일 또는 우편 접수") == either
    ordered = settle_steps(either, "이메일 제출 → 재단 우편접수")
    assert [d.kind for d in ordered] == [DeadlineKind.APPLY, DeadlineKind.EVENT]


def test_a_wrong_year_or_amount_is_not_kept() -> None:
    def kept(day: str, text: str) -> bool:
        found = GroundingValidator().validate((_deadline("신청", day),), text)
        return bool(found)

    assert not kept("2026-01-15", "2027.1.15까지")
    assert kept("2027-01-15", "2027.1.15까지")
    assert kept("2027-01-15", "접수 2026. 1. 6. ~ 1. 15.")
    assert not kept("2026-07-15", "3.2. ~ 15.")
    assert kept("2026-03-15", "3.2. ~ 15.")
    assert not amount_appears_in_text("총 900만원", "90만원 지급")
    assert amount_appears_in_text("350만원", "대학생 43명 3,500천원")
    assert amount_appears_in_text("월 3,083,340원", "월급 3,083,340원")
    assert amount_appears_in_text("1,000만원", "총 1천만원")
    assert amount_appears_in_text("", "본문")


def _event(day: str, starts_at: str | None = None) -> DeadlineSpec:
    return DeadlineSpec(label="특강", kind=DeadlineKind.EVENT, ends_at=day, starts_at=starts_at)


def test_a_department_deadline_with_a_plain_name_is_the_first_step() -> None:
    steps = settle_steps(
        (
            DeadlineSpec(
                label="신청",
                kind=DeadlineKind.APPLY,
                ends_at="2026-12-11T15:00",
                evidence_quote="12월 11일(금) 오후3시까지 학과 이메일 혹은 학과 사무실로 직접 제출",
            ),
            _deadline("재단 우편접수", "2026-12-28", DeadlineKind.DOCUMENT),
        )
    )
    assert _notice("1", "운해장학재단 장학생 추천", *steps).is_closed(NOW)


def test_an_event_closes_the_day_it_ends() -> None:
    assert _notice("1", "특강 안내", _event("2026-12-17T17:00")).is_closed(NOW)
    assert (
        _notice("2", "설명회", _event("2026-12-10"), _event("2027-01-15")).is_closed(NOW) is False
    )
    assert _notice("3", "네트워크 복구 안내").is_closed(NOW) is False


def test_an_old_notice_stays_until_its_event() -> None:
    old = replace(_notice("1", "1월 설명회", _event("2027-01-15")), posted_at="2026-10-01")
    assert old.is_closed(NOW) is False
    running = _event("2027-08-11", starts_at="2026-09-28")
    assert replace(_notice("2", "교육 과정", running), posted_at="2026-09-01").is_closed(NOW)


def test_only_real_departments_count() -> None:
    assert departments_named("직전학기 15학점·평점 2.5·전공 12학점 이상") == ()
    assert departments_named("HUSS 글로벌 공생 참여학과 재학생, 코딩 경험 무관") == ()
    assert departments_named("전기공학과·로봇학부 재학생") == ("전기공학과", "로봇학부")
    assert departments_named("전자융합공학과 3학년") == ("전자융합공학과",)
    assert departments_named("법학부 우선, 타학과 신청 가능") == ()
    assert departments_named("전자공학과 등 이공계") == ()
    assert departments_named("법학부 재학생, 사전 학과 승인") == ("법학부",)
    assert departments_named("화학과목 이수자, 수학과 과학에 관심 있는 학생") == ()
    assert departments_named("법학부 재학생. 타 학과 학생은 불가능") == ("법학부",)


def test_a_direct_application_to_the_foundation_stays_open() -> None:
    first = replace(_deadline("신청", "2026-12-20"), evidence_quote="12.20까지 학과 사무실로 제출")
    direct = _deadline("재단 홈페이지 신청", "2027-01-10")
    assert settle_steps((first, direct), "학과 사무실 또는 재단 홈페이지 중 택 1") == (
        first,
        direct,
    )
    asked = replace(first, evidence_quote="~12.20 (문의: 교학팀 5785)")
    again = _deadline("재단 추가모집", "2027-01-10")
    assert settle_steps((asked, again)) == (asked, again)
    anyone = replace(first, evidence_quote="소속 학과에 관계없이 신청서 제출")
    assert settle_steps((anyone, again)) == (anyone, again)
    briefing = replace(first, evidence_quote="설명회 신청 12.20까지 학부 이메일")
    assert settle_steps((briefing, direct)) == (briefing, direct)


def test_an_event_notice_stays_while_it_is_useful() -> None:
    canteen = replace(_event("2026-12-14"), evidence_quote="중식은 12월14일(월)까지 운영하고")
    assert _notice("1", "동계방학 중 미운영 안내", canteen).is_closed(NOW) is False
    old = replace(_notice("2", "특강", _event("2026-12-26")), posted_at="2026-10-01")
    assert old.is_closed(datetime(2026, 12, 26, 10)) is False
    shuttle = replace(
        _notice("3", "셔틀버스 운행 중지", _event("2027-02-26", starts_at="2026-12-21")),
        posted_at="2026-10-01",
        purpose=NoticePurpose.LIFE,
    )
    assert shuttle.is_closed(NOW) is False
    briefing = replace(_event("2026-12-10"), label="설명회")
    assert _notice("4", "2기 교육생 모집", briefing).is_closed(NOW) is False


def test_a_cited_national_scholarship_does_not_keep_a_campus_one_open() -> None:
    own = _deadline("프론티어장학금", "2026-12-14T17:00")
    cited = _deadline("국가장학금 1차", "2027-01-07T18:00")
    campus = _notice("a", "성적우수 및 프론티어장학금 신청 안내", own, cited)
    assert campus.is_closed(NOW) and campus.actionable_deadlines() == [own]
    assert not _notice("b", "국가장학금 1차 신청 안내", own, cited).is_closed(NOW)
    spaced = _notice("d", "국가 장학금 1차 신청 안내", own, cited)
    assert not spaced.is_closed(NOW)
    only = _notice("c", "신입생 장학금 안내", cited)
    assert only.actionable_deadlines() == [cited]
