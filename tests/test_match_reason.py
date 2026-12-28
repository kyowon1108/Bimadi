"""나에게 맞는 이유, 복수전공, 검색에서 내 학과 먼저."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.connection import SqliteManager
from app.adapters.db.repositories import SqliteStudentRepository
from app.domain.eligibility import EligibilityJudge, Fit
from app.domain.notice import EligibilityCriteria, Notice
from app.domain.ranking import NoticeRanker
from app.domain.student import StudentProfile
from tests.fixtures import build_sample_notices
from tests.support.notices import make_notice

pytestmark = pytest.mark.today("2026-12-28")

IN_TERM = date(2027, 4, 15)  # 겨울에는 새 학년일 수도 있어 학년으로 단정하지 않는다
ME = StudentProfile(
    id="s",
    college="인공지능융합대학",
    department="소프트웨어학부",
    second_college="경영대학",
    second_department="경영학부",
    grade=3,
)


def _notice(
    department: str, title: str = "졸업사정 안내", notice_id: str = "n", **elig: object
) -> Notice:
    who = EligibilityCriteria(**elig)  # type: ignore[arg-type]
    where = {"source_board": "b", "board_label": department, "department": department}
    return make_notice(notice_id, title, **where, eligibility=who)


@pytest.mark.parametrize(
    ("notice", "reason"),
    [
        (_notice("소프트웨어학부"), "우리 학과"),
        (_notice("인공지능융합대학"), "우리 단과대"),
        (_notice("경영대학", "[학사] [경영학부] 졸업사정"), "다전공"),
        (_notice("경영대학", "[학사] [국제통상학부] 졸업사정"), ""),
        (_notice("경영대학", "[경영학부/국제통상학부] 졸업사정"), "다전공"),
        (_notice("경영대학", "[경영대학 경영학부, 국제통상학부] 졸업사정"), "다전공"),
        (_notice("학생복지팀", departments=("경영학부",)), "다전공 대상"),
        (_notice("학생복지팀", colleges=("경영대학",)), "다전공 대상"),
        (_notice("학생복지팀", grades=(3, 4)), "3학년 대상"),
        (_notice("학생복지팀", grades=(1, 2, 3, 4)), ""),
        (_notice("학생복지팀", grades=(1,)), ""),
        (_notice("소프트웨어학부", grades=(1,)), "우리 학과"),  # 예전 분석의 학년은 섞여 있다
        (_notice("로봇학부"), ""),
        (_notice("학생복지팀"), ""),
    ],
)
def test_reason_is_one_short_true_phrase(notice: Notice, reason: str) -> None:
    kind = {"": "", "3학년 대상": "grade"}.get(reason, "mine")
    assert notice.match(ME, IN_TERM) == (kind, reason)
    assert notice.match(None, IN_TERM) == ("", "")


def test_second_major_opens_notices_for_that_department() -> None:
    only_business = EligibilityCriteria(departments=("경영학부",))
    other = StudentProfile(id="s", department="소프트웨어학부")
    assert EligibilityJudge(ME, IN_TERM).overall(only_business) is not Fit.NO
    assert EligibilityJudge(other, IN_TERM).overall(only_business) is Fit.NO


def test_search_puts_my_departments_first() -> None:
    notices = [
        _notice("법학부", "법학부 졸업사정 1차", "law"),
        _notice("경영대학", "[경영학부] 졸업사정 결과", "biz"),
        _notice("소프트웨어학부", "소프트웨어학부 졸업사정 접수", "sw"),
    ]
    now = datetime(2026, 12, 26, 12, 0)
    found = NoticeRanker().rank(
        notices, ME, now, found={"law": 1.0, "biz": 0.9, "sw": 0.9}, sort_by="match"
    )
    assert {r.notice.id for r in found[:2]} == {"biz", "sw"}
    assert found[2].notice.id == "law"


@pytest.fixture
def notices() -> list[Notice]:
    return build_sample_notices()


def test_second_major_is_saved_kept_and_removed(client: TestClient) -> None:
    start = {"nickname": "광운 학우", "department": "소프트웨어학부", "grade": 3}
    client.post("/api/v1/auth/quick-start", json=start)

    def put(**patch: object) -> dict[str, object]:
        return client.put("/api/v1/me/profile", json=patch).json()["student"]

    assert put(second_department="경영학부")["second_department"] == "경영학부"
    assert put(grade=4)["second_department"] == "경영학부"
    again = client.post("/api/v1/auth/quick-start", json=start).json()["student"]
    assert again["second_department"] == "경영학부"
    assert put(department="경영학부")["second_department"] == ""  # 같은 학과를 두 번 두지 않는다
    assert put(second_department="법학부")["second_department"] == "법학부"
    assert put(second_department="")["second_department"] == ""


def test_empty_quick_start_keeps_what_the_student_chose(client: TestClient) -> None:
    """옆 창이 아직 손님인 줄 알고 빈 값으로 다시 불러도 고른 정보가 남는다."""
    mine = {"department": "소프트웨어학부", "grade": 3, "enrollment": "enrolled"}
    first = client.post("/api/v1/auth/quick-start", json={**mine, "purposes": ["money"]}).json()
    empty = {"nickname": "광운 학우", "department": "", "grade": 0, "purposes": []}
    again = client.post("/api/v1/auth/quick-start", json=empty).json()["student"]
    first["student"].pop("updated_at", None)  # 초가 바뀌는 사이에 부르면 이 값만 다르다
    again.pop("updated_at", None)
    assert again == first["student"]
    changed = client.post("/api/v1/auth/quick-start", json={"department": "경영학부"}).json()
    assert (changed["student"]["department"], changed["student"]["grade"]) == ("경영학부", 3)


def test_similar_notices_say_why(client: TestClient) -> None:
    client.post("/api/v1/auth/quick-start", json={"department": "", "grade": 0})
    saved = client.get("/api/v1/notices").json()["items"][0]["id"]
    client.post("/api/v1/bookmarks", json={"notice_id": saved})
    items = client.get("/api/v1/notices/for-me").json()["items"]
    assert items and all(n["match_kind"] == "similar" and n["match_reason"] for n in items)


def test_answer_api_is_quiet_until_the_rules_are_read(client: TestClient) -> None:
    for query in ("B0 재수강", "장학금"):
        res = client.get("/api/v1/answers", params={"q": query})
        assert res.status_code == 200 and res.json()["item"] is None


def test_database_from_before_second_major_still_opens(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE students (id TEXT PRIMARY KEY, kakao_id TEXT UNIQUE, nickname TEXT NOT NULL,"
        " auth_mode TEXT NOT NULL DEFAULT 'guest', college TEXT NOT NULL DEFAULT '',"
        " department TEXT NOT NULL DEFAULT '', enrollment TEXT NOT NULL DEFAULT '',"
        " grade INTEGER NOT NULL DEFAULT 0, purposes_json TEXT NOT NULL DEFAULT '[]',"
        " phone_number TEXT NOT NULL DEFAULT '', alimtalk_opt_in INTEGER NOT NULL DEFAULT 0,"
        " created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    old.execute(
        "INSERT INTO students (id, nickname, department, created_at, updated_at)"
        " VALUES ('s1', '광운 학우', '법학부', '2026-12-01', '2026-12-01')"
    )
    old.commit()
    old.close()
    student = SqliteStudentRepository(SqliteManager(path)).get_by_id("s1")
    assert student is not None and student.departments == ("법학부",)


@pytest.mark.parametrize(
    ("title", "major", "found"),
    [
        ("[지능형로봇 혁신융합대학] 겨울 캠프 모집", "지능형로봇학과", True),
        ("[지능형로봇 혁신융합대학] 겨울 캠프 모집", "지능형로봇 마이크로전공", True),
        ("사물 인터넷 연계전공 설명회", "사물인터넷 연계전공", True),
        ("번역 마이크로전공 설명회", "번역 마이크로전공", True),
        ("2026 경기 스타트업 서밋", "스타트업 연계전공", False),
        ("인공지능반도체·시스템반도체 연계전공 추가 모집", "인공지능반도체 연계전공", True),
        ("인공지능반도체 ·시스템반도체 연계전공 예비 신청", "시스템반도체 연계전공", True),
        ("인공지능반도체 학술제와 시스템반도체 연계전공 안내", "인공지능반도체 연계전공", False),
        ("사회복지연계전공과목 수강신청 안내", "사회복지학 연계전공", True),
        ("미디어콘텐츠 연계전공 모집", "미디어콘텐츠 마이크로전공", False),
        ("미디어콘텐츠 마이크로전공 모집", "미디어콘텐츠 마이크로전공", True),
        ("보훈 공공데이터 활용 및 데이터 분석 공모전", "데이터분석 마이크로전공", False),
        ("문화콘텐츠개발전공 졸업전시", "문화콘텐츠 마이크로전공", False),
        ("빅데이터 특강", "소프트웨어학부", False),
        ("아무 공지", "", False),
    ],
)
def test_a_second_major_without_a_board_is_found_in_the_title(
    title: str, major: str, found: bool
) -> None:
    from app.domain.majors import names_major

    assert names_major(title, major) is found


def test_second_majors_hold_everything_the_school_lists() -> None:
    from app.domain.majors import LINKED, MICRO, TRACKS, second_majors

    both, linked, micro = second_majors()
    departments = [d for group in both["groups"].values() for d in group]
    assert {"지능형로봇학과", "글로벌지속가능융합학과", "소프트웨어학부"} <= set(departments)
    assert (len(LINKED), len(MICRO)) == (26, 52)
    names = [n for k in (both, linked, micro) for g in k["groups"].values() for n in g]
    assert len(names) == len(set(names))  # 연계전공과 마이크로전공에 같은 이름(미디어콘텐츠)이 있다
    assert max(map(len, names)) <= 60 and set(TRACKS) <= set(departments)


@pytest.mark.parametrize(
    ("board", "major", "mine"),
    [
        ("반도체특성화대학사업단", "시스템반도체 연계전공", True),
        ("로봇특성화대학사업단", "휴머노이드 연계전공", True),
        ("로봇특성화대학사업단", "시스템반도체 연계전공", False),
        ("대학혁신사업단", "빅데이터 연계전공", False),
        ("반도체특성화대학사업단", "", False),
    ],
)
def test_the_office_running_my_linked_major_is_mine(board: str, major: str, mine: bool) -> None:
    from app.domain.notice import posted_for

    student = StudentProfile(id="s", nickname="", department="전자공학과", second_department=major)
    assert posted_for(board, "연구실 인턴십 모집 안내", student) is mine
