"""주제마다 공지, 질문, 날짜를 묶고 학사일정에 맞춰 앞세운다."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domain.frequent_questions import (
    ALL_FREQUENT_CANDIDATES,
    ENROLLED_ONLY_QUESTIONS,
    LEAVE_ONLY_QUESTIONS,
    frequent_candidates,
)
from app.domain.questions import GROUPS
from app.domain.related_notices import notice_suits_question, question_notice_queries
from app.domain.themes import BY_ID, MORE, THEMES, ThemeDate, in_order
from app.services.past_service import calendar_name
from tests.fixtures import build_sample_notices

pytestmark = pytest.mark.today("2026-12-28")

LEAVE = ThemeDate("복학신청", "2027-02-01", "2027-02-26")
MAJOR = ThemeDate("[다전공] 신청", "2027-02-10", "2027-02-12")
ENROLL = ThemeDate("수강 신청", "2027-02-18", "2027-02-23")
DATES = {"leave": [LEAVE], "major": [MAJOR], "enroll": [ENROLL]}
COUNTS = {"tuition": 18, "earn": 6, "leave": 4}


@pytest.mark.parametrize(
    ("today", "lead"),
    [
        (date(2026, 12, 27), "tuition"),  # 가까운 학사일정이 없으면 신청할 공지가 많은 것
        (date(2027, 1, 20), "leave"),
        (date(2027, 2, 5), "major"),  # 먼저 끝나는 것이 급하다
        (date(2027, 2, 13), "enroll"),
        (date(2027, 2, 25), "leave"),
        (date(2027, 2, 27), "tuition"),
    ],
)
def test_the_calendar_picks_the_lead(today: date, lead: str) -> None:
    ordered = in_order(DATES, COUNTS, today)
    assert ordered[0].id == lead
    assert {t.id for t in ordered} == set(BY_ID)


@pytest.mark.parametrize(
    ("title", "themes"),
    [
        ("2027년 협성장학생 선발계획 알림", {"tuition"}),
        ("2027년도 1학기 국가근로장학금(사업) 학생 신청기간 안내", {"tuition", "earn"}),
        ("2027학년도 1학기 재입학 전형 안내", {"leave"}),
        ("2026학년도 전기 졸업연기 및 조기졸업 신청 안내", {"grad"}),
        ("화학공학과 관련 전공 졸업생 124명 취업 교육", set()),
        ("K-MOOC 피지컬 AI 로봇 신규강좌 수강신청 안내", set()),
        ("연구실인턴십 결과보고서 작성 및 제출 안내", set()),
        ("2027학년도 1학기 [다전공] 신청 안내", {"major"}),
        ("모우먼트 기자단 2기 모집", set()),
        ("2026학년도 2학기 화도/동해/대응 장학금 지급 (예정)안내", set()),
        ("국가장학금 1차 신청 기간 연장 안내", {"tuition"}),
        ("2026학년도 전기 졸업 1차 사정 결과 안내", set()),
        ("다전공 수기 공모전 수상자 발표", set()),
        ("전자공학과 졸업작품전시회 안내", set()),
        ("2027-2028 헝가리 정부초청 장학생 모집 안내", set()),
        ("전기 대학원 정시모집 합격자 발표 및 입학금, 등록금 납부", set()),
    ],
)
def test_titles_go_to_their_themes(title: str, themes: set[str]) -> None:
    assert {t.id for t in THEMES if t.takes(title)} == themes


@pytest.mark.parametrize(
    ("title", "theme"),
    [
        ("2027학년도 1학기 수강신청", "enroll"),
        ("2027학년도 1학기 [다전공] 신청", "major"),
        ("2027학년도 1학기 복학신청", "leave"),
        ("2027학년도 1학기 등록", "tuition"),
        ("졸업종합시험", "grad"),
    ],
)
def test_calendar_titles_reach_their_theme(title: str, theme: str) -> None:
    """학사일정의 이름을 다듬은 뒤에도 알아본다."""
    name = calendar_name(title)
    assert [t.id for t in THEMES if t.takes_date(name)] == [theme]


def test_advice_without_a_deadline_is_not_something_to_apply_for() -> None:
    grad = BY_ID["grad"]
    assert not grad.can_apply("[졸업] 연구논문의 올바른 저자표시에 관한 권고사항", False)
    assert grad.can_apply("2027년 2월 2차 졸업사정 안내", True)
    assert BY_ID["earn"].can_apply("인턴 채용 안내(당근/카카오뱅크)", False)


def test_every_question_category_has_exactly_one_home() -> None:
    homes = [c for t in (*THEMES, *MORE) for c in t.categories]
    assert sorted(homes) == sorted(c for _key, _title, names in GROUPS for c in names)


def test_every_question_exists_in_the_polite_titles() -> None:
    known = json.loads(Path("app/seed/question_titles.json").read_text())
    ids = known if isinstance(known, dict) else {q["id"] for q in known}
    assert [q for t in THEMES for q in t.questions if q not in ids] == []


def test_overview_and_detail(client: TestClient) -> None:
    repo = client.app.state.container.notice_repo
    base = build_sample_notices()[0]
    repo.upsert_many([replace(base, id="t-1", title="2027년 협성장학생 선발 안내")])
    found = client.get("/api/v1/themes").json()
    assert {i["id"] for i in found["items"]} == set(BY_ID)
    assert [m["id"] for m in found["more"]] == ["exchange", "campus", "office"]
    for row in (*found["items"], *found["more"]):
        groups = client.get(f"/api/v1/themes/{row['id']}").json()["questions"]
        assert row["question_count"] == sum(len(g["items"]) for g in groups)
    tuition = client.get("/api/v1/themes/tuition").json()
    assert "t-1" in {n["id"] for n in tuition["notices"]}
    assert tuition["notices_first"] is True
    assert client.get("/api/v1/themes/campus").json()["notices"] == []
    row = next(i for i in found["items"] if i["id"] == "tuition")
    assert row["notice_count"] == len(tuition["notices"])
    assert client.get("/api/v1/themes/none").status_code == 404
    assert "leads" in found and len(found["leads"]) <= 3
    if found["leads"]:
        assert found["leads"][0] == found["lead"]
    assert all(m["summary"] and "·" not in m["summary"] for m in found["more"])
    assert "asked" in found and "questions" not in found
    assert all(set(item) == {"id", "question"} for item in found["asked"])
    assert "default_case" in tuition


def test_frequent_candidates_fit_enrollment_and_exist() -> None:
    known = json.loads(Path("app/seed/question_titles.json").read_text())
    ids = set(known if isinstance(known, dict) else (q["id"] for q in known))
    assert sorted(ALL_FREQUENT_CANDIDATES - ids) == []

    for month in (1, 3, 5, 12):
        leave = frequent_candidates("leave", 2, month)
        enrolled = frequent_candidates("enrolled", 2, month)
        guest = frequent_candidates("", 0, month)
        assert not (set(leave) & ENROLLED_ONLY_QUESTIONS)
        assert not (set(enrolled) & LEAVE_ONLY_QUESTIONS)
        assert leave[0] == "status-after-return"
        assert len(leave) >= 5 and len(enrolled) >= 5 and len(guest) >= 5


@pytest.mark.parametrize(
    ("category", "q_title", "default_links", "notice_title", "expected"),
    [
        (
            "학적변동",
            "전역 후 복학할 때 어떤 서류를 내야 하나요?",
            [{"q": "휴학"}],
            "2027학년도 1학기 복학 일정 및 절차 안내 공고",
            True,
        ),
        (
            "학적변동",
            "전역 후 복학할 때 어떤 서류를 내야 하나요?",
            [{"q": "휴학"}],
            "2027학년도 1학기 휴학 일정 및 절차 안내 공고",
            False,
        ),
        (
            "학적변동",
            "제적 사유에는 어떤 것이 있나요?",
            [{"q": "휴학"}],
            "2027학년도 1학기 휴학 일정 및 절차 안내 공고",
            False,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2027년도 (재)운해장학재단 장학생 선발 안내",
            True,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2026학년도 2학기 대학 교직원 직계자녀 장학금 신청 안내",
            False,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2026학년도 2학기 외국인 유학생 성적 장학금 안내",
            False,
        ),
        (
            "장학",
            "장학생도 등록금을 분할납부할 수 있나요?",
            [{"category": "장학"}],
            "2027학년도 1학기 국가장학금 1차 신청 안내",
            False,
        ),
        (
            "계절학기",
            "2026 겨울 학점교류 신청은 언제까지인가요?",
            [{"q": "계절"}],
            "2026학년도 동계 계절수업 수강신청 안내",
            False,
        ),
        (
            "계절학기",
            "2026 겨울 학점교류 신청은 언제까지인가요?",
            [{"q": "계절"}],
            "2026학년도 동계계절수업 타대학 학점교류 안내",
            True,
        ),
        (
            "등록·등록금",
            "재입학하면 입학금을 또 내야 하나요?",
            [{"q": "등록금"}],
            "2026학년도 2학기 재학생 등록금 납부 및 분할납부 안내",
            False,
        ),
        (
            "기숙사",
            "기숙사 신청은 언제 하나요?",
            [{"q": "기숙사"}],
            "2026학년도 2학기 주거안정장학금 신청 안내",
            False,
        ),
        (
            "학점교류·교환학생",
            "교환학생 선발 기준은 무엇인가요?",
            [{"q": "교환학생"}],
            "2027년 정부초청 장학생 모집 안내",
            False,
        ),
        (
            "졸업",
            "졸업 요건은 무엇인가요?",
            [{"q": "졸업"}],
            "2026학년도 전기 졸업연기 및 조기졸업 신청 안내",
            False,
        ),
        (
            "졸업",
            "졸업 요건은 무엇인가요?",
            [{"q": "졸업"}],
            "2026학년도 전기 졸업 1차 사정 결과 안내",
            False,
        ),
        # REVIEW #1: 진로·취업, 병무·예비군, 학적변동 정상 공지를 주제 정규식이 자르지 않는다
        (
            "진로·취업",
            "취업박람회는 언제 하나요?",
            [{"q": "취업"}],
            "2027 상반기 취업박람회 안내",
            True,
        ),
        (
            "진로·취업",
            "취업박람회는 언제 하나요?",
            [{"q": "취업"}],
            "2027 상반기 채용박람회 안내",
            True,
        ),
        (
            "진로·취업",
            "국민취업지원제도를 학교에서 신청할 수 있나요?",
            [{"q": "취업"}],
            "2027 국민취업지원제도 참여자 모집",
            True,
        ),
        (
            "진로·취업",
            "졸업생도 취업상담을 받을 수 있나요?",
            [{"q": "취업"}],
            "2027-1학기 취업상담 및 진로상담 안내",
            True,
        ),
        (
            "병무·예비군",
            "군대에서 들은 이러닝도 학점으로 인정되나요?",
            [{"q": "예비군"}],
            "2027-1학기 군 이러닝 학점인정 안내",
            True,
        ),
        (
            "병무·예비군",
            "재학생 입영연기는 따로 신청해야 하나요?",
            [{"q": "예비군"}],
            "2027-1학기 입영연기 신청 안내",
            True,
        ),
        (
            "병무·예비군",
            "1학기에 예비군을 다녀왔는데 2학기에 또 가야 하나요?",
            [{"q": "예비군"}],
            "2027-1학기 예비군 훈련 일정 안내",
            True,
        ),
        (
            "학적변동",
            "자퇴는 어떻게 하나요?",
            [{"q": "휴학"}],
            "2027-1학기 자퇴 신청 안내",
            True,
        ),
        (
            "학적변동",
            "유급을 신청할 수 있나요?",
            [{"q": "휴학"}],
            "2027-1학기 유급 신청 안내",
            True,
        ),
        # REVIEW #2: 외부장학 오제외/오통과
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2027-1학기 장애인 대상 외부장학재단 장학생 선발",
            True,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2027-1학기 신입생 대상 송파장학재단 장학생 선발",
            True,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2027-1학기 외국인 유학생 외부장학재단 장학생 선발",
            True,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "한국장학재단 학자금 지원구간 경곗값 확인",
            False,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2027-1학기 지역인재장학금 신청 안내",
            False,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2027-1학기 국가우수장학금(이공계) 선발 안내",
            False,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2027-1학기 다자녀장학금 신청 안내",
            False,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2027-1학기 광운대 재학생 장학금 안내",
            False,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2027-1학기 생활비장학금 신청 안내",
            False,
        ),
        (
            "장학",
            "외부장학금 공고는 어디서 보나요?",
            [{"category": "장학"}],
            "2027학년도 해동과학문화재단 해동장학생 모집 안내(생활비성)",
            True,
        ),
        # REVIEW #5: 분납, 다자녀, 겨울 학점교류, 여름/겨울학기, 등록금 납부/이월
        (
            "등록·등록금",
            "등록금을 나눠서 낼 수 있나요?",
            [{"q": "등록금"}],
            "2027-1학기 등록금 분납 신청 안내",
            True,
        ),
        (
            "장학",
            "장학생도 등록금을 분할납부할 수 있나요?",
            [{"category": "장학"}],
            "2027-1학기 등록금 분납 신청 안내",
            True,
        ),
        (
            "장학",
            "다자녀 장학금 기준은 어떻게 되나요?",
            [{"category": "장학"}],
            "2027-1학기 다자녀장학금 신청 안내",
            True,
        ),
        (
            "계절학기",
            "2026 겨울 학점교류 신청은 언제까지인가요?",
            [{"q": "계절"}],
            "2026 겨울방학 국내 대학 학점교류 안내",
            True,
        ),
        (
            "계절학기",
            "2026 겨울 학점교류 신청은 언제까지인가요?",
            [{"q": "계절"}],
            "2026학년도 겨울 학점교류 안내",
            True,
        ),
        (
            "계절학기",
            "계절학기는 최대 몇 학점인가요?",
            [{"q": "계절"}],
            "2026 여름학기 수강신청 안내",
            True,
        ),
        (
            "계절학기",
            "계절학기는 최대 몇 학점인가요?",
            [{"q": "계절"}],
            "2026 겨울학기 수강신청 안내",
            True,
        ),
        (
            "등록·등록금",
            "휴학을 신청하면 등록금을 안 내도 되나요?",
            [{"q": "등록금"}],
            "2027-1학기 등록금 납부 안내",
            True,
        ),
        (
            "등록·등록금",
            "휴학을 신청하면 등록금을 안 내도 되나요?",
            [{"q": "등록금"}],
            "2027-1학기 등록금 반환 안내",
            False,
        ),
        (
            "등록·등록금",
            "군휴학하면 이미 낸 등록금은 어떻게 되나요?",
            [{"q": "등록금"}],
            "2027-1학기 군휴학 등록금 이월 안내",
            True,
        ),
        (
            "등록·등록금",
            "군휴학하면 이미 낸 등록금은 어떻게 되나요?",
            [{"q": "등록금"}],
            "2027-1학기 등록금 반환 안내",
            False,
        ),
    ],
)
def test_related_notice_rules_match_question_situation(
    category: str,
    q_title: str,
    default_links: list[dict[str, str]],
    notice_title: str,
    expected: bool,
) -> None:
    links = question_notice_queries(category, q_title, default_links, [], has_links=True)
    words = [link["q"] for link in links if link.get("q")]
    has_match = any(
        (link.get("q") and "".join(link["q"].split()) in "".join(notice_title.split()))
        or (link.get("category") == "장학" and "장학" in notice_title)
        for link in links
    )
    verdict = (
        has_match and notice_suits_question(category, q_title, notice_title, words) is not False
    )
    assert verdict is expected


def test_empty_search_words_never_suit_any_notice() -> None:
    assert (
        notice_suits_question(
            "등록·등록금",
            "재입학하면 입학금을 또 내야 하나요?",
            "2027-1학기 등록금 납부 안내",
            [],
        )
        is False
    )
    assert (
        notice_suits_question(
            "등록·등록금",
            "재입학하면 입학금을 또 내야 하나요?",
            "2027-1학기 학식 식단 안내",
            [],
        )
        is False
    )
    assert (
        notice_suits_question(
            "학적변동",
            "제적 사유에는 어떤 것이 있나요?",
            "2027-1학기 학식 식단 안내",
            [],
        )
        is False
    )


def test_enrollment_rule_excludes_seasonal_and_mooc_directly() -> None:
    assert (
        notice_suits_question(
            "수강신청",
            "수강신청은 언제 하나요?",
            "2027학년도 1학기 수강신청 공고",
            ["수강"],
        )
        is True
    )
    assert (
        notice_suits_question(
            "수강신청",
            "수강신청은 언제 하나요?",
            "2027학년도 동계 계절수업 수강신청 안내",
            ["수강"],
        )
        is False
    )
    assert (
        notice_suits_question(
            "수강신청",
            "수강신청은 언제 하나요?",
            "K-MOOC 피지컬 AI 로봇 신규강좌 수강신청 안내",
            ["수강"],
        )
        is False
    )


def test_frequent_questions_limit_two_per_topic_and_skip_past_or_unsure() -> None:
    from types import SimpleNamespace

    from app.services.theme_service import ThemeService

    fake_questions = {
        "scholar-national-type1-income": SimpleNamespace(
            category="장학", sure=True, is_past=False, title="국가장학금 소득기준"
        ),
        "scholar-merit-criteria": SimpleNamespace(
            category="장학", sure=True, is_past=False, title="성적장학금 기준"
        ),
        "tuition-installment": SimpleNamespace(
            category="등록·등록금", sure=True, is_past=False, title="분할납부 신청"
        ),
        "enroll-max-credits": SimpleNamespace(
            category="수강신청", sure=False, is_past=False, title="최대 학점"
        ),
        "multi-apply-eligibility": SimpleNamespace(
            category="다전공", sure=True, is_past=True, title="다전공 신청 자격"
        ),
        "grade-retake-eligibility": SimpleNamespace(
            category="재수강·성적", sure=True, is_past=False, title="재수강 기준"
        ),
        "dorm-apply-how": SimpleNamespace(
            category="기숙사", sure=True, is_past=False, title="기숙사 신청"
        ),
        "library-loan-limit": SimpleNamespace(
            category="도서관", sure=True, is_past=False, title="도서 대출 권수"
        ),
        "grad-requirements-overview": SimpleNamespace(
            category="졸업", sure=True, is_past=False, title="졸업 요건"
        ),
    }

    class _FakeQuestionBook:
        def index(self) -> object:
            by_id = {
                qid: SimpleNamespace(
                    id=qid,
                    category=meta.category,
                    sure=meta.sure,
                    past=lambda _today, flag=meta.is_past: flag,
                )
                for qid, meta in fake_questions.items()
            }
            return SimpleNamespace(by_id=by_id)

        def rows(self, ids: list[str]) -> list[dict[str, object]]:
            return [
                {
                    "id": qid,
                    "question": fake_questions[qid].title,
                    "past": fake_questions[qid].is_past,
                }
                for qid in ids
                if qid in fake_questions
            ]

    service = ThemeService(
        feed=None,  # type: ignore[arg-type]
        questions=_FakeQuestionBook(),  # type: ignore[arg-type]
        past=None,  # type: ignore[arg-type]
        campus=None,  # type: ignore[arg-type]
        guide=None,  # type: ignore[arg-type]
    )
    picked = service._frequent_questions(None, date(2027, 1, 10))
    ids = [item["id"] for item in picked]
    assert len(ids) == 3
    assert "enroll-max-credits" not in ids  # unsure 제외
    assert "multi-apply-eligibility" not in ids  # past 제외
    assert "tuition-installment" in ids
    assert "scholar-national-type1-income" in ids
    tuition_count = sum(1 for qid in ids if fake_questions[qid].category in ("장학", "등록·등록금"))
    assert tuition_count <= 2
    assert all(set(item) == {"id", "question"} for item in picked)


def test_notice_rule_holds_only_include_and_exclude_and_empty_never_matches() -> None:
    from dataclasses import fields

    from app.domain.related_notice_rules import NoticeRule

    assert [f.name for f in fields(NoticeRule)] == ["include", "exclude"]
    empty = NoticeRule()
    assert empty.queries() == []
    assert empty.matches("2027-1학기 등록금 납부 안내") is False
    rule = NoticeRule(include=("복학",), exclude=("휴학", "결과"))
    assert rule.queries() == [{"q": "복학"}]
    assert rule.matches("2027-1학기 복학 신청 안내") is True
    assert rule.matches("2027-1학기 휴학 신청 안내") is False
    assert rule.matches("2027-1학기 복학 결과 안내") is False
