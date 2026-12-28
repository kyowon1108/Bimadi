from __future__ import annotations

from datetime import datetime

import pytest

from app.adapters.ai.grounding import GroundingValidator
from app.adapters.ai.rule_analyzer import RuleBasedNoticeAnalyzer
from app.domain.notice import (
    DeadlineKind,
    DeadlineSpec,
    EligibilityCriteria,
    Notice,
    NoticePurpose,
)
from app.domain.ranking import NoticeDeduplicator, NoticeRanker, normalize_title_key
from app.domain.student import BookmarkItem, StudentProfile
from app.services.campus_services import _ics_deadline
from tests.support.notices import make_notice


def test_rule_analyzer_extracts_multiple_deadlines():
    analyzer = RuleBasedNoticeAnalyzer()
    res = analyzer.analyze(
        title="2027학년도 1학기 휴학 일정 안내",
        body_text=(
            "창업휴학 신청 마감: 2027년 1월 22일(금) 17:00\n"
            "일반휴학 신청 기간: 2027년 2월 10일 ~ 2027년 2월 26일\n"
            "최종 결과 발표: 2027년 3월 5일"
        ),
        board_label="광운대 메인 공지 [학사]",
        department="학사지원팀",
        posted_at="2026-12-20",
    )
    assert res.purpose == NoticePurpose.ACADEMIC
    actionable = [d for d in res.deadlines if d.kind.is_actionable]
    assert len(actionable) == 2
    assert actionable[0].ends_at.startswith("2027-01-22")
    assert actionable[1].ends_at.startswith("2027-02-26")
    assert any(d.kind == DeadlineKind.RESULT for d in res.deadlines)


def test_grounding_validator_drops_hallucinated_dates_and_downgrades_non_apply():
    validator = GroundingValidator()
    raw = (
        DeadlineSpec(
            label="환각 마감",
            kind=DeadlineKind.APPLY,
            ends_at="2027-08-19",
            evidence_quote="없는 날짜",
        ),
        DeadlineSpec(
            label="OT 참석 안내",
            kind=DeadlineKind.APPLY,
            ends_at="2027-02-25",
            evidence_quote="오리엔테이션 2월 25일 기념관",
        ),
    )
    checked = validator.validate(raw, "오리엔테이션 2월 25일 기념관")
    assert len(checked) == 1
    assert checked[0].ends_at == "2027-02-25"
    assert checked[0].kind == DeadlineKind.EVENT


def test_deduplicator_prefers_student_department_and_ranker_filters_grad_only():
    n_main = Notice(
        id="main-1",
        source_board="kw-notice",
        board_label="메인 공지",
        department="장학팀",
        college="",
        title="[장학] 2027년 운해장학금 신규 장학생 모집",
        summary="",
        body_text="",
        source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=1",
        posted_at="2026-12-22",
        updated_at="2026-12-22",
        purpose=NoticePurpose.MONEY,
        deadlines=(DeadlineSpec(label="재단 접수", kind=DeadlineKind.APPLY, ends_at="2027-01-05"),),
    )
    n_dept = Notice(
        id="dept-1",
        source_board="aicon",
        board_label="소프트웨어학부",
        department="소프트웨어학부",
        college="인공지능융합대학",
        title="[장학] 2027년 운해장학금 신규 장학생 모집",
        summary="",
        body_text="",
        source_url="https://aicon.kw.ac.kr/administration/notice.php?admin_mode=read&no=1",
        posted_at="2026-12-22",
        updated_at="2026-12-22",
        purpose=NoticePurpose.MONEY,
        deadlines=(
            DeadlineSpec(
                label="학과 서류 제출",
                kind=DeadlineKind.DOCUMENT,
                ends_at="2026-12-29",
                is_dept_priority=True,
            ),
        ),
    )
    n_grad = Notice(
        id="grad-1",
        source_board="dept-grad",
        board_label="일반대학원",
        department="일반대학원",
        college="",
        title="일반대학원 석사 논문 심사 일정",
        summary="",
        body_text="",
        source_url="https://grad.kw.ac.kr/notice/news.php?BoardMode=view&UID=1",
        posted_at="2026-12-22",
        updated_at="2026-12-22",
        purpose=NoticePurpose.ACADEMIC,
        eligibility=EligibilityCriteria(grad_only=True),
    )

    merged = NoticeDeduplicator().merge(
        [n_main, n_dept], StudentProfile(id="s", department="소프트웨어학부")
    )
    assert len(merged) == 1
    assert merged[0].id == "dept-1"
    assert len(merged[0].merged_sources) == 1

    student = StudentProfile(
        id="s1",
        college="인공지능융합대학",
        department="소프트웨어학부",
        grade=3,
        purposes=(NoticePurpose.MONEY,),
    )
    ranked = NoticeRanker().rank(
        [n_main, n_dept, n_grad],
        student,
        now=datetime(2026, 12, 25, 12, 0),
    )
    assert len(ranked) == 1
    assert ranked[0].notice.id == "dept-1"


NOW = datetime(2026, 12, 26, 12, 0)


def _deadline(label: str, ends_at: str, dept_priority: bool = False) -> DeadlineSpec:
    return DeadlineSpec(
        label=label, kind=DeadlineKind.APPLY, ends_at=ends_at, is_dept_priority=dept_priority
    )


def _notice(*deadlines: DeadlineSpec) -> Notice:
    where = {"source_board": "kw-main", "board_label": "광운대 메인 공지"}
    return make_notice("n1", "2027학년도 1학기 휴학", *deadlines, department="학사지원팀", **where)


def _student(grade: int) -> StudentProfile:
    return StudentProfile(id="s1", nickname="학우", grade=grade)


def _saved(label: str, ends_at: str) -> BookmarkItem:
    return BookmarkItem(
        student_id="s1",
        notice_id="n1",
        selected_deadline_label=label,
        selected_ends_at=ends_at,
        memo="",
        created_at="2026-12-20T00:00:00",
    )


def test_a_deadline_for_everyone_comes_before_one_for_a_few():
    notice = _notice(
        _deadline("일반휴학", "2027-02-26", dept_priority=True), _deadline("창업휴학", "2027-01-22")
    )
    assert notice.primary_deadline_for(NOW).label == "일반휴학"


def test_primary_deadline_skips_other_grades():
    notice = _notice(
        _deadline("2~4학년", "2027-02-19T15:00"), _deadline("1학년", "2027-02-22T15:00")
    )
    assert notice.primary_deadline_for(NOW, _student(1)).label == "1학년"
    assert notice.primary_deadline_for(NOW, _student(3)).label == "2~4학년"
    assert notice.primary_deadline_for(NOW, _student(0)).label == "2~4학년"


def test_summary_shows_the_saved_deadline():
    notice = _notice(_deadline("창업휴학", "2027-01-22"), _deadline("일반휴학", "2027-02-26"))
    card = notice.to_summary_dict(NOW, saved=_saved("일반휴학", "2027-02-26"))
    assert card["bookmarked"] is True
    assert card["primary_deadline"]["label"] == "일반휴학"


def test_a_saved_notice_whose_deadline_passed_shows_the_next_one():
    notice = _notice(_deadline("창업휴학", "2026-12-20"), _deadline("일반휴학", "2027-02-26"))
    past = notice.to_summary_dict(NOW, saved=_saved("창업휴학", "2026-12-20"))
    assert (past["bookmarked"], past["primary_deadline"]["label"]) == (True, "일반휴학")


def test_a_moved_deadline_stays_saved():
    notice = _notice(_deadline("창업휴학", "2027-01-22"), _deadline("일반휴학", "2027-02-26"))
    moved = notice.to_summary_dict(NOW, saved=_saved("일반휴학", "2027-02-20"))
    assert (moved["bookmarked"], moved["primary_deadline"]["ends_at"]) == (True, "2027-02-26")


def test_calendar_file_keeps_the_deadline_time():
    def shown(ends_at: str) -> tuple[list[str], str]:
        return _ics_deadline(DeadlineSpec("신청", DeadlineKind.APPLY, ends_at))[:2]

    assert shown("2027-01-04T15:00") == (["DTSTART:20270104T060000Z"], " (15:00까지)")
    assert shown("2027-01-04") == (["DTSTART;VALUE=DATE:20270104"], "")


def test_share_text_uses_the_card_format():
    many = _notice(_deadline("창업휴학", "2027-01-22"), _deadline("일반휴학", "2027-02-26"))
    assert many.share_text(NOW) == "일반휴학 ~2.26 (금) 외 1개, 학사지원팀"
    one = _notice(_deadline("신청", "2027-01-04T15:00"))
    assert one.share_text(NOW) == "~1.4 (월) 15:00, 학사지원팀"
    assert _notice(_deadline("신청", "2026-12-01")).share_text(NOW) == "마감, 학사지원팀"


def test_deduplicator_keeps_notices_with_different_parentheses_separate():
    n_company_a = Notice(
        id="intern-a",
        source_board="kw-job",
        board_label="광운대 취업게시판",
        department="경력개발팀",
        college="",
        title="[경력개발팀] 2027학년도 동계 현장실습 참여학생 모집 (A기업)",
        summary="",
        body_text="",
        source_url="https://www.kw.ac.kr/ko/life/job.jsp?BoardMode=view&DUID=101",
        posted_at="2026-12-22",
        updated_at="2026-12-22",
        purpose=NoticePurpose.CAREER,
    )
    n_company_b = Notice(
        id="intern-b",
        source_board="kw-job",
        board_label="광운대 취업게시판",
        department="경력개발팀",
        college="",
        title="[경력개발팀] 2027학년도 동계 현장실습 참여학생 모집 (B기업)",
        summary="",
        body_text="",
        source_url="https://www.kw.ac.kr/ko/life/job.jsp?BoardMode=view&DUID=102",
        posted_at="2026-12-22",
        updated_at="2026-12-22",
        purpose=NoticePurpose.CAREER,
    )
    assert normalize_title_key(n_company_a.title) != normalize_title_key(n_company_b.title)
    assert normalize_title_key("[1차] 동계 해외연수 참가자 모집") != normalize_title_key(
        "[2차] 동계 해외연수 참가자 모집"
    )
    merged = NoticeDeduplicator().merge([n_company_a, n_company_b])
    assert [n.id for n in merged] == ["intern-a", "intern-b"]


def test_deduplicator_merges_same_notice_across_boards_with_different_dept_prefixes():
    n_welfare = Notice(
        id="sch-main",
        source_board="kw-notice",
        board_label="광운대 메인 공지",
        department="학생복지팀",
        college="",
        title="[학생복지팀] 2027년 운해장학금 신규 장학생 선발 안내 (학부)",
        summary="",
        body_text="",
        source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=301",
        posted_at="2026-12-21",
        updated_at="2026-12-21",
        purpose=NoticePurpose.MONEY,
    )
    n_sw = Notice(
        id="sch-sw",
        source_board="aicon",
        board_label="소프트웨어학부",
        department="소프트웨어학부",
        college="인공지능융합대학",
        title="[소프트웨어학부] 2027년 운해장학금 신규 장학생 선발 안내 (학부)",
        summary="",
        body_text="",
        source_url="https://aicon.kw.ac.kr/administration/notice.php?admin_mode=read&no=302",
        posted_at="2026-12-22",
        updated_at="2026-12-22",
        purpose=NoticePurpose.MONEY,
    )
    assert normalize_title_key(n_welfare.title) == normalize_title_key(n_sw.title)
    merged = NoticeDeduplicator().merge(
        [n_welfare, n_sw], StudentProfile(id="s", department="소프트웨어학부")
    )
    assert len(merged) == 1
    assert merged[0].id == "sch-sw"
    assert len(merged[0].merged_sources) == 1
    assert merged[0].merged_sources[0].notice_id == "sch-main"


def _copy(nid: str, title: str, posted: str, dept: str = "학생복지팀", ends: str = "") -> Notice:
    return Notice(
        id=nid,
        source_board="kw-notice",
        board_label=dept,
        department=dept,
        college="",
        title=title,
        summary="",
        body_text="",
        source_url=f"https://www.kw.ac.kr/ko/life/notice.jsp?DUID={nid}",
        posted_at=posted,
        updated_at=posted,
        purpose=NoticePurpose.CAREER,
        deadlines=(DeadlineSpec(label="신청", kind=DeadlineKind.APPLY, ends_at=ends),)
        if ends
        else (),
    )


def test_copies_that_differ_only_by_the_date_in_the_title_are_merged():
    main = _copy(
        "1", "[공학교육혁신센터]AI 실무 웹앱 챌린지(~12/29)", "2026-12-07", ends="2026-12-29"
    )
    dept = _copy("2", "[공학교육혁신센터] AI 실무 웹앱 챌린지", "2026-12-08", "전기공학과")
    merged = NoticeDeduplicator().merge(
        [dept, main], StudentProfile(id="s", department="전기공학과")
    )
    assert [n.id for n in merged] == ["1"]  # 마감이 있는 쪽을 보인다
    assert [s.notice_id for s in merged[0].merged_sources] == ["2"]

    held = [
        _copy("1", "벤처파크 강연 행사 안내 (11/26, 목)", "2026-11-23"),
        _copy("2", "벤처파크 강연 행사 안내 (11/26)", "2026-11-23", "경영대학"),
        _copy("3", "벤처파크 강연 행사 안내 (12/3)", "2026-11-24"),
    ]
    assert [len(n.merged_sources) for n in NoticeDeduplicator().merge(held)] == [1, 0]
    rooms = [
        _copy("1", "장소사용 신청 안내(2027년 1월)", "2026-12-23"),
        _copy("2", "장소사용 신청 안내(2026년 12월)", "2026-12-20"),
    ]
    assert len(NoticeDeduplicator().merge(rooms)) == 2


def test_a_later_copy_does_not_hide_an_earlier_pair():
    title = "2027학년도 1학기 성적우수 장학금 신청 안내"
    posts = [
        _copy("late", title, "2026-12-14"),
        _copy("main", title, "2026-11-23"),
        _copy("dept", title, "2026-11-24", "전자융합공학과"),
    ]
    merged = NoticeDeduplicator().merge(posts)
    assert [(n.id, len(n.merged_sources)) for n in merged] == [("late", 0), ("main", 1)]


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("(~12/27, 학부생)", "(~12/27, 대학원생)"),
        ("(~12/27, 1차)", "(~12/27, 2차)"),
        ("(11/26 10:00)", "(11/26 14:00)"),
        ("(12/21~12/24)", "(12/24~12/28)"),
        (" 안내 (월)", " 안내 (화)"),
        ("(~12/27, 장학금 100만원)", "(~12/27, 장학금 200만원)"),
    ],
)
def test_brackets_that_tell_notices_apart_keep_them_apart(one: str, other: str) -> None:
    pair = [
        _copy(str(i), f"2026 겨울 진로 캠프 참가자 모집{x}", "2026-12-08")
        for i, x in enumerate((one, other))
    ]
    assert len(NoticeDeduplicator().merge(pair)) == 2


@pytest.mark.parametrize("tail", ["(~12/27)", "(~12. 27(일), 총상금180만원)", "(12/27, 일)"])
def test_a_date_in_brackets_does_not_split_one_notice(tail: str) -> None:
    pair = [
        _copy("a", "2026 학생 AI 활용사례 공모전", "2026-12-08"),
        _copy("b", f"2026 학생 AI 활용사례 공모전{tail}", "2026-12-08"),
    ]
    assert len(NoticeDeduplicator().merge(pair)) == 1


def test_an_objection_after_selection_is_not_an_application_deadline() -> None:
    from app.domain.deadline_label import settle_steps

    apply = DeadlineSpec(label="신청", kind=DeadlineKind.APPLY, ends_at="2026-12-14T17:00")
    objection = DeadlineSpec(label="이의신청", kind=DeadlineKind.APPLY, ends_at="2027-02-15T17:00")
    assert [d.kind for d in settle_steps((apply, objection))] == [
        DeadlineKind.APPLY,
        DeadlineKind.EVENT,
    ]
    assert settle_steps((objection,)) == (objection,)  # 성적 이의신청 공지


def test_search_puts_what_can_be_applied_for_first() -> None:
    from app.domain.ranking import _aside

    assert _aside("2027학년도 1학기 국가장학금 1차 신청 안내") == 0
    assert _aside("2026학년도 2학기 화도/동해/대응 장학금 지급 (예정)안내") == 2
    assert _aside("근로장학금 지급 신청 안내") == 0
    assert _aside("외국인 유학생 성적 장학금 TOPIK 성적표 제출 안내") == 1
    assert _aside("장학생 선발 안내 (유학생 포함)") == 0
