from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.domain.eligibility import About, Condition
from app.domain.notice import DeadlineKind, DeadlineSpec, EligibilityCriteria, Notice, NoticePurpose
from tests.support.notices import due, make_notice

SOON = (date.today() + timedelta(days=9)).isoformat()
PAST = (date.today() - timedelta(days=2)).isoformat()


def _notice(notice_id: str, title: str, purpose: str, topics: tuple[str, ...], **changes) -> Notice:
    usual = {
        "board_label": "공지",
        "posted_at": date.today().isoformat(),
        "updated_at": "",
        "purpose": NoticePurpose(purpose),
        "topics": topics,
        "deadlines": (due("신청", SOON),),
        "analysis_source": "anthropic",
        "detail_fetched": True,
    }
    return make_notice(notice_id, title, **(usual | changes))


NOTICES = [
    _notice("m1", "우양재단 신규 장학생 모집", "money", ("재단 장학금", "생활비 장학금")),
    _notice("m2", "고촌재단 장학생 선발", "money", ("재단 장학금", "생활비 장학금")),
    _notice(
        "m3",
        "꿈나래재단 장학생 선발",
        "money",
        ("재단 장학금",),
        deadlines=(DeadlineSpec(label="신청", kind=DeadlineKind.APPLY, ends_at=PAST),),
    ),
    _notice(
        "m4",
        "한빛재단 신입생 장학금",
        "money",
        ("재단 장학금",),
        eligibility=EligibilityCriteria(
            conditions=(Condition("1학년", about=About.GRADE, values=("1",), is_sure=True),)
        ),
    ),
    _notice("a1", "AI 부트캠프 모집", "experience", ("AI", "부트캠프"), department="SW사업단"),
    _notice("a2", "자율주행 AI 챌린지", "experience", ("AI", "경진대회"), department="로봇학부"),
    _notice("l1", "재단 장학금 창구 공사", "life", ("재단 장학금",)),
]


@pytest.fixture
def notices() -> list[Notice]:
    return NOTICES


@pytest.fixture
def app(app):
    app.state.container.feed_service._source_notices = lambda: NOTICES
    app.state.container.feed_service._notices.get_by_id = {n.id: n for n in NOTICES}.get
    return app


def _ids(items: list[dict]) -> list[str]:
    return [i["id"] for i in items]


def test_similar_notices_are_open_and_on_topic(client: TestClient) -> None:
    client.post("/api/v1/auth/quick-start", json={"grade": 3})
    related = client.get("/api/v1/notices/m1/related").json()
    assert _ids(related["similar"]) == ["m2"]
    ai = client.get("/api/v1/notices/a1/related").json()
    assert _ids(ai["similar"])[0] == "a2"
    assert client.get("/api/v1/notices/none/related").status_code == 404


def test_saved_notices_shape_the_recommendation(client: TestClient) -> None:
    assert client.get("/api/v1/notices/for-me").json() == {"items": []}
    client.post("/api/v1/auth/quick-start", json={"grade": 3})
    body = {"notice_id": "a1", "deadline_label": "신청", "ends_at": SOON}
    client.post("/api/v1/bookmarks", json=body)
    ids = _ids(client.get("/api/v1/notices/for-me").json()["items"])
    assert ids[0] == "a2" and "a1" not in ids


def test_one_deadline_goes_to_the_phone_calendar(client: TestClient) -> None:
    ics = client.get("/api/v1/notices/m1/deadline.ics", params={"ends_at": SOON})
    assert ics.status_code == 200 and "우양재단" in ics.text and SOON.replace("-", "") in ics.text
    assert client.get("/api/v1/notices/m1/deadline.ics?ends_at=2020-01-01").status_code == 404
