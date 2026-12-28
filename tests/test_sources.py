from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.domain.notice import EligibilityCriteria, Notice, NoticePurpose
from app.domain.series import PastNotice
from tests.support.notices import make_notice

GRAD = EligibilityCriteria(grad_only=True)


def _notice(notice_id: str, department: str, title: str, **changes) -> Notice:
    usual = {
        "source_board": "board",
        "department": department,
        "board_label": "공지",
        "posted_at": date.today().isoformat(),
        "updated_at": "",
        "analysis_source": "anthropic",
        "detail_fetched": True,
    }
    return make_notice(notice_id, title, **(usual | changes))


NOTICES = [
    _notice("biz", "경영학부", "경영학부 졸업시험 일정"),
    _notice("grad", "경영학부", "경영학부 대학원 세미나", eligibility=GRAD),
    _notice("tagged", "경영대학", "[경영학부] 전공 설명회"),
    _notice("college", "경영대학", "경영대학 학생회비 안내"),
    _notice("law", "법학부", "법학부 모의재판"),
    _notice("hq", "교육지원팀", "휴학 신청 안내", body_text="휴학 신청 기간은 1월 22일까지입니다."),
]


@pytest.fixture
def notices() -> list[Notice]:
    return NOTICES


def _ids(client: TestClient, **params: str) -> set[str]:
    items = client.get("/api/v1/notices", params=params).json()["items"]
    return {n["id"] for n in items} & {n.id for n in NOTICES}


def test_a_department_shows_everything_it_posted(client: TestClient) -> None:
    client.post("/api/v1/auth/quick-start", json={"department": "소프트웨어학부", "grade": 2})
    assert _ids(client, scope="dept", department="경영학부") == {"biz", "grad", "tagged"}
    assert "grad" not in _ids(client)


def test_a_college_includes_its_departments_and_the_rest_is_headquarters(
    client: TestClient,
) -> None:
    assert _ids(client, scope="college", department="경영대학") == {
        "biz",
        "grad",
        "tagged",
        "college",
    }
    assert _ids(client, scope="hq") == {"hq"}


def test_without_a_name_the_scope_means_mine(client: TestClient) -> None:
    assert _ids(client, scope="dept") == set()
    client.post("/api/v1/auth/quick-start", json={"department": "경영학부", "grade": 2})
    assert _ids(client, scope="dept") == {"biz", "grad", "tagged"}
    assert _ids(client, scope="college") == {"biz", "grad", "tagged", "college"}
    assert client.get("/api/v1/notices", params={"scope": "none"}).status_code == 422


def test_sources_are_counted_per_office(client: TestClient) -> None:
    before = client.get("/api/v1/notices/sources").json()
    assert before["mine"] is None
    client.post("/api/v1/auth/quick-start", json={"department": "경영학부", "grade": 2})
    found = client.get("/api/v1/notices/sources").json()
    assert found["mine"] == {"departments": ["경영학부"], "total": 3}
    assert found["my_college"] == {"colleges": ["경영대학"], "total": 4}
    business = next(c for c in found["colleges"] if c["college"] == "경영대학")
    counts = {d["name"]: d["total"] for d in business["departments"]}
    assert counts["경영학부"] == 3
    assert counts["국제통상학부"] == 0


def test_the_feed_corrects_typos_and_can_be_told_not_to(client: TestClient) -> None:
    fixed = client.get("/api/v1/notices", params={"q": "gbgkr"}).json()
    assert (fixed["corrected"], fixed["sort"]) == ("휴학", "match")
    assert [n["id"] for n in fixed["items"]][0] == "hq"
    as_typed = client.get("/api/v1/notices", params={"q": "gbgkr", "exact": "true"}).json()
    assert (as_typed["corrected"], as_typed["items"]) == ("", [])
    past = client.get("/api/v1/notices/past", params={"q": "gbgkr"}).json()
    assert past["corrected"] == "휴학"


def test_autocomplete_can_be_limited_to_some_kinds(client: TestClient) -> None:
    def kinds(**params: str) -> set[str]:
        found = client.get("/api/v1/search/suggest", params=params).json()["items"]
        return {i["kind"] for i in found}

    assert {"department", "notice"} <= kinds(q="경영")
    assert kinds(q="경영", kinds="notice,none") == {"notice"}
    assert kinds(q="") == set()
    assert kinds(q="졸업시헝") == {"notice"}


def test_the_card_line_comes_from_the_body(client: TestClient) -> None:
    items = client.get("/api/v1/notices", params={"scope": "hq"}).json()["items"]
    line = next(n["summary"] for n in items if n["id"] == "hq")
    assert line == "휴학 신청 기간은 1월 22일까지입니다."


def test_a_college_name_opens_everything_its_departments_posted(client: TestClient) -> None:
    picked = _ids(client, scope="dept", department="경영대학")
    assert (
        picked
        == _ids(client, scope="college", department="경영대학")
        == {
            "biz",
            "grad",
            "tagged",
            "college",
        }
    )


def test_the_total_is_what_the_list_shows(client: TestClient) -> None:
    client.app.state.container.notice_repo.upsert_many(
        [_notice("old", "교육지원팀", "예전 안내", posted_at="2020-01-01")]
    )
    shown = client.get("/api/v1/notices").json()["total"]
    assert client.get("/api/v1/notices/sources").json()["total"] == shown


def test_the_same_title_is_suggested_once(client: TestClient) -> None:
    again = _notice("hq2", "학생복지팀", "휴학 신청 안내", posted_at="2026-01-02")
    client.app.state.container.notice_repo.upsert_many([again])
    found = client.get("/api/v1/search/suggest", params={"q": "휴학 신", "kinds": "notice"})
    assert [s["text"] for s in found.json()["items"]] == ["휴학 신청 안내"]


def test_a_department_without_current_notices_can_read_its_past_notices(
    client: TestClient,
) -> None:
    past_repo = SqlitePastNoticeRepository(client.app.state.container.db)
    past_repo.add_all(
        [
            (
                "chemeng",
                PastNotice(
                    "p-chem", "2025 화공 학술제 안내", "화학공학과", "https://x/1", "2025-11-10", ""
                ),
            ),
            (
                "biz",
                PastNotice(
                    "p-intl",
                    "[학사] [국제통상학부] 졸업시험 안내",
                    "경영대학",
                    "https://x/2",
                    "2025-10-15",
                    "",
                ),
            ),
            (
                "biz",
                PastNotice(
                    "biz", "경영학부 졸업시험 일정", "경영학부", "https://x/3", "2025-09-01", ""
                ),
            ),
        ]
    )
    assert client.get("/api/v1/notices/past").status_code == 422

    chem = client.get(
        "/api/v1/notices/past", params={"scope": "dept", "department": "화학공학과"}
    ).json()
    assert [n["id"] for n in chem["items"]] == ["p-chem"]

    intl = client.get(
        "/api/v1/notices/past", params={"scope": "dept", "department": "국제통상학부"}
    ).json()
    assert [n["id"] for n in intl["items"]] == ["p-intl"]

    # 지금 목록에 이미 있는 공지는 지난 공지에 다시 나오지 않는다
    biz_college = client.get(
        "/api/v1/notices/past", params={"scope": "college", "department": "경영대학"}
    ).json()
    assert [n["id"] for n in biz_college["items"]] == ["p-intl"]

    client.post("/api/v1/auth/quick-start", json={"department": "화학공학과", "grade": 3})
    mine = client.get("/api/v1/notices/past", params={"scope": "dept"}).json()
    assert [n["id"] for n in mine["items"]] == ["p-chem"]


def test_no_category_shows_a_notice_that_hires_staff(client: TestClient) -> None:
    """`생활`에는 어디에도 들지 않는 글이 모인다. 직원과 교수를 뽑는 글까지 딸려 오면 안 된다."""
    main = {"source_board": "kw-notice", "purpose": NoticePurpose.LIFE}
    hiring = _notice("hiring", "총무팀", "기간제 계약직원 채용 공고", **main)
    shuttle = _notice("shuttle", "총무팀", "셔틀버스 운행 안내", **main)
    client.app.state.container.notice_repo.upsert_many([hiring, shuttle])
    shown = {n["id"] for n in client.get("/api/v1/notices?purpose=life").json()["items"]}
    assert "shuttle" in shown and "hiring" not in shown
