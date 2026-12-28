"""이용약관 동의: 동의한 판과 때를 적고, 동의하기 전에는 카카오 계정을 만들지 않는다."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.connection import SqliteManager
from app.adapters.db.repositories import SqliteStudentRepository
from app.domain.terms import TERMS_VERSION
from tests.support.people import count_people as _people, me as _me

AGREE = {"agreed_terms": TERMS_VERSION}


@pytest.fixture
def settings() -> dict[str, str]:
    return {"KAKAO_CLIENT_ID": "x"}


@pytest.fixture
def browser() -> dict[str, bool]:
    return {"follow_redirects": False}


@pytest.fixture
def app(app, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        type(app.state.container.kakao),
        "exchange_code_and_fetch_profile",
        lambda self, code, _uri: (code, "빛나는: 광운"),
    )
    return app


def _kakao(client: TestClient, code: str = "777", back: str = "/list/?q=a&kakao=ok#x") -> str:
    """카카오에서 돌아온 뒤 어디로 보내는가."""
    away = client.get("/api/v1/auth/kakao/login", params={"next": back})
    state = re.search(r"state=([^&]+)", away.headers["location"]).group(1)  # type: ignore[union-attr]
    res = client.get("/api/v1/auth/kakao/callback", params={"code": code, "state": state})
    return res.headers["location"]


def test_both_sides_show_the_same_edition() -> None:
    text = Path("frontend/src/features/terms/version.ts").read_text(encoding="utf-8")
    assert f'"{TERMS_VERSION}"' in text


def test_a_guest_who_agreed_is_remembered(client: TestClient, app) -> None:
    made = client.post("/api/v1/auth/quick-start", json={"department": "법학부"} | AGREE).json()
    assert made["student"]["terms_agreed"] is True
    saved = app.state.container.auth_service._students.get_by_id(made["student"]["id"])
    assert saved.terms_version == TERMS_VERSION and saved.terms_agreed_at.startswith("20")
    # 다른 것을 고쳐도 동의한 기록은 그대로다
    client.put("/api/v1/me/profile", json={"grade": 2})
    again = app.state.container.auth_service._students.get_by_id(made["student"]["id"])
    assert again.terms_agreed_at == saved.terms_agreed_at


def test_an_old_edition_is_not_taken_as_agreement(client: TestClient) -> None:
    made = client.post("/api/v1/auth/quick-start", json={"agreed_terms": "2020-01-01"}).json()
    assert made["student"]["terms_agreed"] is False
    assert client.put("/api/v1/me/terms", json={"agreed_terms": "2020-01-01"}).status_code == 409
    assert client.put("/api/v1/me/terms", json=AGREE).json()["student"]["terms_agreed"] is True


def test_nothing_is_stored_before_a_new_kakao_member_agrees(client: TestClient, app) -> None:
    dest = _kakao(client)
    assert dest == "/list/?q=a&kakao=terms#x"
    assert _me(client) is None and _people(app) == 0

    joined = client.post("/api/v1/auth/kakao/join", json=AGREE).json()["student"]
    assert joined["is_kakao_linked"] and joined["terms_agreed"]
    assert joined["nickname"] == "빛나는: 광운"[:10] or joined["nickname"] == "빛나는: 광운"
    assert _me(client)["id"] == joined["id"]
    # 한 번 쓴 가입 표시는 사라진다
    assert client.post("/api/v1/auth/kakao/join", json=AGREE).status_code == 410


def test_joining_needs_the_current_terms_and_a_real_sign_in(client: TestClient, app) -> None:
    assert client.post("/api/v1/auth/kakao/join", json=AGREE).status_code == 410
    _kakao(client)
    old = {"agreed_terms": "2020-01-01"}
    assert client.post("/api/v1/auth/kakao/join", json=old).status_code == 410
    assert _people(app) == 0
    # 로그인 쿠키를 가입 표시로 쓰거나 가입 표시를 로그인 쿠키로 쓸 수 없다
    pending = client.cookies.get("bimadi_kakao_join")
    client.cookies.set("bimadi_session", pending or "")
    assert _me(client) is None


def test_a_guest_who_already_agreed_signs_in_without_being_asked(client: TestClient, app) -> None:
    client.post("/api/v1/auth/quick-start", json={"department": "법학부"} | AGREE)
    assert _kakao(client) == "/list/?q=a&kakao=ok#x"
    student = _me(client)
    assert student["is_kakao_linked"] and student["terms_agreed"]
    assert student["department"] == "법학부" and _people(app) == 1


def test_an_existing_member_signs_in_and_is_asked_later(client: TestClient, app) -> None:
    _kakao(client)
    client.post("/api/v1/auth/kakao/join", json=AGREE)
    with app.state.container.db.connection() as conn:
        conn.execute("UPDATE students SET terms_version='', terms_agreed_at=''")
    client.post("/api/v1/auth/logout")
    assert _kakao(client) == "/list/?q=a&kakao=ok#x"
    assert _me(client)["terms_agreed"] is False


def test_leaving_erases_the_agreement_too(client: TestClient, app) -> None:
    client.post("/api/v1/auth/quick-start", json=AGREE)
    assert client.delete("/api/v1/me").json() == {"deleted": True}
    assert _people(app) == 0


def test_a_database_from_before_the_terms_still_opens(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    SqliteManager(path).initialize()
    old = sqlite3.connect(path)
    old.execute("ALTER TABLE students DROP COLUMN terms_version")
    old.execute("ALTER TABLE students DROP COLUMN terms_agreed_at")
    old.execute("ALTER TABLE students DROP COLUMN grade_saved_on")
    old.execute(
        "INSERT INTO students (id, nickname, grade, created_at, updated_at)"
        " VALUES ('s1', '광운 학우', 2, '2026-12-01', '2026-12-03T09:00:00+00:00')"
    )
    old.commit()
    old.close()
    student = SqliteStudentRepository(SqliteManager(path)).get_by_id("s1")
    assert student is not None and not student.has_agreed
    assert student.grade_saved_on == "2026-12-03"


def test_the_waiting_sign_up_is_thrown_away(client: TestClient) -> None:
    for give_up in (
        lambda: client.delete("/api/v1/auth/kakao/join"),
        lambda: client.post("/api/v1/auth/logout"),
    ):
        _kakao(client)
        assert client.cookies.get("bimadi_kakao_join")
        give_up()
        assert not client.cookies.get("bimadi_kakao_join")
        assert client.post("/api/v1/auth/kakao/join", json=AGREE).status_code == 410


def test_using_the_service_keeps_you_signed_in(client: TestClient, app, monkeypatch) -> None:
    client.post("/api/v1/auth/quick-start", json={"department": "법학부"} | AGREE)
    first = client.cookies["bimadi_session"]
    _me(client)
    assert client.cookies["bimadi_session"] == first  # 하루에 한 번만 바꾼다
    with app.state.container.db.connection() as conn:
        conn.execute("UPDATE students SET updated_at='2026-01-01T00:00:00+00:00'")
    from app.adapters.auth import kakao_oauth

    real = kakao_oauth.time.time
    monkeypatch.setattr(kakao_oauth.time, "time", lambda: real() + 2 * 24 * 60 * 60)
    assert _me(client) is not None and client.cookies["bimadi_session"] != first
    app.state.container.auth_service.delete_inactive()
    assert _people(app) == 1  # 오늘 쓴 사람은 지우지 않는다


def test_a_deleted_account_is_not_kept_signed_in(client: TestClient, app) -> None:
    client.post("/api/v1/auth/quick-start", json=AGREE)
    old = client.cookies["bimadi_session"]
    client.delete("/api/v1/me")
    assert app.state.container.auth_service.keep_signed_in(old) is None
