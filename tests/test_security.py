from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.transfer import export_rows
from app.domain.notice import Notice
from tests.support.notices import make_notice
from tests.support.people import (
    believe_kakao,
    bookmark,
    log_in as _login,
    saved_ids as _saved,
    visit,
)
from tests.support.push import FakeSender, device_body

LOGIN = "/api/v1/auth/kakao/login"
CALLBACK = "/api/v1/auth/kakao/callback"


@pytest.fixture
def settings() -> dict[str, str]:
    return {"KAKAO_CLIENT_ID": "id", "ADMIN_TOKEN": "right-token"}


@pytest.fixture
def notices() -> list[Notice]:
    return [make_notice("n1"), make_notice("n2")]


@pytest.fixture
def browser() -> dict[str, bool]:
    return {"follow_redirects": False}


@pytest.fixture
def app(app, monkeypatch: pytest.MonkeyPatch):
    believe_kakao(app, monkeypatch)
    return app


def _save(client: TestClient, notice_id: str) -> None:
    body = {"notice_id": notice_id, "deadline_label": "신청", "ends_at": "2027-01-15"}
    assert client.post("/api/v1/bookmarks", json=body).status_code == 200


def test_sync_needs_the_admin_token(client: TestClient) -> None:
    client.app.state.container.sync_service.sync_once = lambda **_: {"status": "ok"}
    assert client.post("/api/v1/admin/sync").status_code == 404
    wrong = client.post("/api/v1/admin/sync", headers={"X-Admin-Token": "wrong"})
    assert wrong.status_code == 404
    right = client.post("/api/v1/admin/sync", headers={"X-Admin-Token": "right-token"})
    assert right.json() == {"status": "ok"}


def test_first_login_keeps_what_the_guest_saved(client: TestClient) -> None:
    client.post("/api/v1/auth/quick-start", json={"grade": 2, "purposes": ["money"]})
    _save(client, "n1")
    assert _login(client, "k1:교원", "/me/") == "/me/"
    me = client.get("/api/v1/me").json()["student"]
    assert (me["is_kakao_linked"], me["nickname"], me["grade"]) == (True, "교원", 2)
    assert _saved(client) == {"n1"}


def test_guest_data_joins_an_existing_account_without_overwriting(client: TestClient) -> None:
    client.post("/api/v1/auth/quick-start", json={"grade": 4})
    _save(client, "n1")
    _login(client, "k1:교원")
    client.cookies.clear()
    client.post("/api/v1/auth/quick-start", json={"grade": 1, "purposes": ["career"]})
    _save(client, "n2")
    _login(client, "k1:교원")
    me = client.get("/api/v1/me").json()["student"]
    assert (me["grade"], me["purposes"]) == (4, ["career"])
    assert _saved(client) == {"n1", "n2"}


def test_another_account_does_not_receive_the_previous_one(client: TestClient) -> None:
    client.post("/api/v1/auth/quick-start", json={"grade": 4})
    _save(client, "n1")
    _login(client, "k1:교원")
    _login(client, "k2:친구")
    assert client.get("/api/v1/me").json()["student"]["grade"] == 0
    assert _saved(client) == set()


@pytest.mark.parametrize("bad", ["https://evil.example", "//evil.example", "/\\evil.example", ""])
def test_login_never_returns_to_another_site(client: TestClient, bad: str) -> None:
    assert _login(client, "k1:교원", bad) == "/"


def test_cancelled_and_forged_logins(client: TestClient) -> None:
    start = client.get(LOGIN)
    state = start.headers["location"].split("state=")[1].split("&")[0]
    cancelled = client.get(CALLBACK, params={"error": "access_denied", "state": state})
    assert cancelled.headers["location"] == "/me/?kakao=cancel"
    client.get(LOGIN)
    forged = client.get(CALLBACK, params={"code": "k1:교원", "state": "다른값"})
    assert forged.headers["location"] == "/me/?kakao=error"
    assert client.get("/api/v1/me").json()["authenticated"] is False


def test_import_brings_notices_but_never_students(client: TestClient) -> None:
    db = client.app.state.container.db
    client.post("/api/v1/auth/quick-start", json={"grade": 2})
    payload = export_rows(db)
    assert "students" not in payload and "bookmarks" not in payload
    fresh = dict(payload["notices"][0], id="new-1", title="새로 옮긴 공지")
    body = {"notices": [fresh], "students": [{"id": "evil", "nickname": "x"}]}
    assert client.post("/api/v1/admin/import", json=body).status_code == 404
    admin = {"X-Admin-Token": "right-token"}
    added = client.post("/api/v1/admin/import", json=body, headers=admin).json()["added"]
    assert added["notices"] == 1 and "students" not in added
    assert client.get("/api/v1/notices/new-1").json()["title"] == "새로 옮긴 공지"
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM students WHERE id='evil'").fetchone()[0] == 0
    assert client.post("/api/v1/admin/import", content="[", headers=admin).status_code == 400


def test_a_chosen_nickname_survives_the_survey_and_a_new_login(client: TestClient) -> None:
    _login(client, "k1:")
    path = "/api/v1/me/profile"
    changed = client.put(path, json={"nickname": "  비마디\n짱  "})
    assert changed.json()["student"]["nickname"] == "비마디 짱"
    client.post("/api/v1/auth/quick-start", json={"grade": 3})
    _login(client, "k1:카카오이름")
    assert client.get("/api/v1/me").json()["student"]["nickname"] == "비마디 짱"
    client.put(path, json={"nickname": "가나다라마바사아자차카"})
    assert client.get("/api/v1/me").json()["student"]["nickname"] == "가나다라마바사아자차"


def test_the_dashboard_counts_people_without_naming_them(
    client: TestClient, sender: FakeSender
) -> None:
    def seen() -> dict[str, int]:
        reply = client.get("/api/v1/admin/overview", headers={"X-Admin-Token": "right-token"})
        return reply.json()["usage"]

    assert set(seen().values()) == {0}
    visit(client)
    bookmark(client, "n1")
    bookmark(client, "n2")
    assert client.put("/api/v1/push/subscription", json=device_body()).status_code == 200
    guest = {"guests": 1, "guests_today": 1, "saves": 2, "saves_today": 2, "savers": 1}
    assert seen() == {"kakao": 0, "kakao_today": 0, **guest, "devices": 1, "listeners": 1}
    _login(client, "k1:광운")  # 쓰던 손님이 가입하면 손님에서 빠지고 찜은 그대로다
    with client.app.state.container.db.connection() as conn:  # 동의는 손님일 때 먼저 했을 수 있다
        conn.execute("UPDATE students SET terms_agreed_at='2020-01-01T00:00:00+00:00'")
    now = seen()
    assert (now["kakao"], now["kakao_today"], now["guests"], now["saves"]) == (1, 1, 0, 2)
    assert all(type(value) is int for value in now.values())
