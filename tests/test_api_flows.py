from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.connection import SqliteManager
from app.api.app_factory import create_app
from app.config import AppConfig
from tests.fixtures import build_sample_notices

pytestmark = pytest.mark.today("2026-12-28")


def test_fresh_app_does_not_expose_fabricated_seed_data(client: TestClient) -> None:
    feed = client.get("/api/v1/notices")
    assert feed.status_code == 200
    assert feed.json()["items"] == []
    assert not any(d["corners"] for d in client.get("/api/v1/meals").json()["days"])
    assert client.get("/api/v1/calendar").json()["academic_events"] == []
    assert all(
        x["url"].startswith("https://") for x in client.get("/api/v1/booking-links").json()["items"]
    )


def test_full_student_workflow_bookmark_ics_and_attachment_redirect(tmp_path, monkeypatch):
    for name, value in {
        "DATA_DIR": str(tmp_path),
        "TESTING": "1",
        "SYNC_ENABLED": "false",
    }.items():
        monkeypatch.setenv(name, value)
    client = TestClient(create_app(AppConfig.from_env()))
    client.app.state.container.notice_repo.upsert_many(build_sample_notices())

    # 1) Quick start onboarding
    qs = client.post(
        "/api/v1/auth/quick-start",
        json={
            "nickname": "교원",
            "department": "소프트웨어학부",
            "grade": 3,
            "purposes": ["money", "academic"],
        },
    )
    assert qs.status_code == 200
    assert qs.json()["student"]["college"] == "인공지능융합대학"

    # 2) Feed shows ranked seed notices
    feed = client.get("/api/v1/notices")
    assert feed.status_code == 200
    items = feed.json()["items"]
    assert len(items) >= 3

    # 3) Bookmark specific deadline
    bm = client.post(
        "/api/v1/bookmarks",
        json={
            "notice_id": "seed-53853",
            "deadline_label": "일반휴학 신청",
            "ends_at": "2027-02-26T17:00",
        },
    )
    assert bm.status_code == 200

    # 4) Export .ics calendar contains bookmarked item
    ics = client.get("/api/v1/calendar.ics")
    assert ics.status_code == 200
    assert "text/calendar" in ics.headers["content-type"]
    assert "일반휴학 신청" in ics.text

    # 5) Attachment redirect goes safely to kw.ac.kr with 302
    att = client.get(
        "/api/v1/notices/seed-53853/attachments/att-seed-1/open",
        follow_redirects=False,
    )
    assert att.status_code == 302
    assert att.headers["location"].startswith("https://www.kw.ac.kr/")

    # 6) Meals & booking links respond cleanly
    assert client.get("/api/v1/meals").status_code == 200
    assert all(
        x["url"].startswith("https://") for x in client.get("/api/v1/booking-links").json()["items"]
    )


def test_enrollment_and_grade_are_saved_separately(client: TestClient) -> None:
    created = client.post(
        "/api/v1/auth/quick-start", json={"grade": 3, "enrollment": "leave"}
    ).json()["student"]
    assert (created["enrollment"], created["grade"], created["purposes"]) == ("leave", 3, [])

    client.put("/api/v1/me/profile", json={"enrollment": "enrolled"})
    student = client.get("/api/v1/me").json()["student"]
    assert (student["enrollment"], student["grade"], student["purposes"]) == ("enrolled", 3, [])


def test_old_leave_grade_moves_to_enrollment(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE students (id TEXT PRIMARY KEY, kakao_id TEXT UNIQUE, nickname TEXT,"
        " auth_mode TEXT, college TEXT, department TEXT, grade INTEGER, purposes_json TEXT,"
        " phone_number TEXT, alimtalk_opt_in INTEGER, created_at TEXT, updated_at TEXT)"
    )
    old.execute("INSERT INTO students (id, grade) VALUES ('a', 5), ('b', 2)")
    old.commit()
    old.close()

    for _ in range(2):
        SqliteManager(path).initialize()
    rows = sqlite3.connect(path).execute("SELECT id, enrollment, grade FROM students ORDER BY id")
    assert rows.fetchall() == [("a", "leave", 0), ("b", "", 2)]


def test_interest_order_is_the_rank_and_can_be_cleared(client: TestClient) -> None:
    client.post(
        "/api/v1/auth/quick-start",
        json={"nickname": "학생", "department": "", "grade": 0, "purposes": ["career", "money"]},
    )
    order = ["academic", "career", "money"]
    saved = client.put("/api/v1/me/profile", json={"purposes": order}).json()["student"]
    assert saved["purposes"] == order
    assert (
        client.put("/api/v1/me/profile", json={"purposes": []}).json()["student"]["purposes"] == []
    )


def test_meals_endpoint_hides_stale_previous_week_menu_while_keeping_db_row(
    client: TestClient,
) -> None:
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from app.domain.campus import DailyCafeteriaMenu, MealCorner

    campus_repo = client.app.state.container.campus_repo
    db = client.app.state.container.db
    today_kst = datetime.now(ZoneInfo("Asia/Seoul")).date()
    this_monday = today_kst - timedelta(days=today_kst.weekday())
    last_monday = (this_monday - timedelta(days=7)).isoformat()
    last_friday = (this_monday - timedelta(days=3)).isoformat()

    campus_repo.replace_meals(
        last_monday,
        [
            DailyCafeteriaMenu(
                date=last_friday,
                weekday="금",
                corners=(
                    MealCorner(
                        name="한식",
                        price="5,500원",
                        operating_time="11:30~14:00",
                        items=("지난주 된장찌개",),
                    ),
                ),
            )
        ],
        note="지난주 안내",
    )

    resp = client.get("/api/v1/meals")
    assert resp.status_code == 200
    payload = resp.json()
    assert not any(d["corners"] for d in payload["days"])
    assert payload["prev"] == last_monday

    # DB 저장 행 자체는 지우지 않고 유지한다.
    with db.connection() as conn:
        row = conn.execute(
            "SELECT week_key FROM cafeteria_menus WHERE week_key=?", (last_monday,)
        ).fetchone()
    assert row is not None
