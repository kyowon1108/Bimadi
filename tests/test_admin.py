"""관리자 화면: 들어가기와 의견함. 재는 것과 알림은 test_monitor.py에 있다."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.adapters.auth.kakao_oauth import SessionTokenCodec
from app.api.app_factory import create_app
from app.config import AppConfig
from app.domain.notice import Notice
from tests.fixtures import build_sample_notices
from tests.support.pages import write_pages

KST = ZoneInfo("Asia/Seoul")
TOKEN = "owner-token-for-tests"
API = "/api/v1/admin"
SESSION, DASHBOARD, INBOX = f"{API}/session", f"{API}/overview", f"{API}/inbox"
NOTICE = "seed-53853"
AGENT = "SecretBrowser/9.9"


@pytest.fixture
def settings(tmp_path: Path) -> dict[str, str]:
    html = "<head></head>화면 {name}"
    static = write_pages(tmp_path / "static", "list", "notice", "admin", html=html)
    (static / "_next").mkdir()
    (static / "_next" / "a.js").write_text("1", encoding="utf-8")
    return {"STATIC_DIR": str(static), "ADMIN_TOKEN": TOKEN}


@pytest.fixture
def notices() -> list[Notice]:
    return build_sample_notices()


@pytest.fixture
def browser() -> dict[str, object]:
    return {"follow_redirects": False, "headers": {"user-agent": AGENT}}


def _enter(client: TestClient, token: str = TOKEN):
    return client.post(SESSION, json={"token": token})


# ── 들어가기 ────────────────────────────────────────────────────────────


def test_nothing_is_shown_before_entering(client: TestClient) -> None:
    client.get("/")
    for method, path in (("GET", DASHBOARD), ("GET", INBOX), ("PUT", f"{INBOX}/1")):
        reply = client.request(method, path, json={"checked": True})
        assert (reply.status_code, set(reply.json())) == (401, {"detail"}), path
        assert reply.headers["cache-control"] == "no-store"
    page = client.get("/admin/")
    assert page.status_code == 200 and page.headers["x-robots-tag"] == "noindex"
    assert client.post(f"{API}/sync").status_code == 404  # 예전 주소는 그대로다
    assert client.get(f"{API}/reports").status_code == 404


def test_without_a_token_everything_is_missing(config: AppConfig) -> None:
    with TestClient(create_app(replace(config, admin_token=""))) as client:
        for token in ("", "x"):
            assert _enter(client, token).status_code == 404
            assert client.get(DASHBOARD, headers={"X-Admin-Token": token}).status_code == 404
        assert client.delete(SESSION).status_code == 404
        for path in ("/admin", "/admin/", "/admin/index.html", INBOX):
            assert client.get(path).status_code == 404, path


def test_the_admin_folder_serves_only_its_own_files(client: TestClient) -> None:
    assert client.get("/admin/none.txt").status_code == 404
    assert client.get("/admin/%2e%2e/index.html").status_code == 404
    assert client.get("/admin/%00").status_code == 404


def test_the_cookie_is_short_and_locked_and_has_no_token(client: TestClient) -> None:
    reply = _enter(client)
    cookie = reply.headers["set-cookie"]
    parts = {p.strip().lower() for p in cookie.split(";")[1:]}
    assert {"httponly", "samesite=strict", "path=/api/v1/admin", "max-age=7200"} <= parts
    assert TOKEN not in cookie and TOKEN not in reply.text
    assert client.get(DASHBOARD).status_code == 200
    client.delete(SESSION)
    assert client.get(DASHBOARD).status_code == 401


def test_the_cookie_is_secure_on_https(config: AppConfig) -> None:
    live = replace(config, testing=False, public_base_url="https://bimadi.example")
    assert "; Secure" in _enter(TestClient(create_app(live))).headers["set-cookie"]
    plain = replace(live, public_base_url="http://127.0.0.1:3000")
    assert "; Secure" not in _enter(TestClient(create_app(plain))).headers["set-cookie"]


def test_old_and_borrowed_sessions_do_not_open(
    client: TestClient, config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    access = client.app.state.container.admin_access
    student = SessionTokenCodec(config.session_secret).sign("admin")
    changed_token = create_app(replace(config, admin_token="new")).state.container.admin_access
    good = access.issue()
    for bad in (student, changed_token.issue(), good[:-1], TOKEN, ""):
        client.cookies.set("bimadi_admin", bad, path=API)
        assert client.get(DASHBOARD).status_code == 401
        client.cookies.clear()
    assert access.knows(good)
    now = datetime.now().timestamp()
    monkeypatch.setattr("app.adapters.auth.kakao_oauth.time.time", lambda: now + 7201)
    assert not access.knows(good)


def test_wrong_tokens_are_limited_even_when_the_next_one_is_right(client: TestClient) -> None:
    codes = [_enter(client, f"wrong-{i}").status_code for i in range(10)]
    assert codes == [401] * 10
    blocked = _enter(client)
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 60
    assert "set-cookie" not in blocked.headers


def test_the_header_still_works_and_is_limited(client: TestClient) -> None:
    right = {"X-Admin-Token": TOKEN}
    assert client.get(DASHBOARD, headers=right).status_code == 200
    assert client.get(f"{API}/reports", headers=right).json() == {"items": []}
    codes = [client.get(DASHBOARD, headers={"X-Admin-Token": "x"}).status_code for _ in range(20)]
    assert codes == [401] * 19 + [429]
    assert client.get(DASHBOARD, headers=right).status_code == 429


def test_other_sites_cannot_write_with_the_cookie(client: TestClient) -> None:
    _enter(client)
    cross = {"sec-fetch-site": "cross-site"}
    reply = client.put(f"{INBOX}/1", json={"checked": True}, headers=cross)
    assert reply.status_code == 403


# ── 의견함 ──────────────────────────────────────────────────────────────


def test_reports_move_between_new_and_checked(client: TestClient) -> None:
    client.post("/api/v1/reports", json={"detail": "검색이 빨라요"})
    client.post("/api/v1/reports", json={"notice_id": NOTICE, "kind": "deadline"})
    _enter(client)
    box = client.get(INBOX).json()
    assert box["counts"] == {"new": 2, "checked": 0}
    newest, oldest = box["items"]
    assert (newest["notice_id"], oldest["detail"]) == (NOTICE, "검색이 빨라요")
    assert newest["title"]
    for _ in range(2):  # 두 번 눌러도 같다
        assert client.put(f"{INBOX}/{oldest['id']}", json={"checked": True}).status_code == 200
    assert [i["id"] for i in client.get(INBOX).json()["items"]] == [newest["id"]]
    checked = client.get(INBOX, params={"state": "checked"}).json()
    assert checked["counts"] == {"new": 1, "checked": 1} and checked["items"][0]["checked_at"]
    client.put(f"{INBOX}/{oldest['id']}", json={"checked": False})
    assert client.get(INBOX).json()["counts"]["new"] == 2
    assert client.put(f"{INBOX}/999", json={"checked": True}).status_code == 404


def test_an_older_database_opens_with_its_reports(config: AppConfig) -> None:
    config.data_dir.mkdir(parents=True)
    with sqlite3.connect(config.db_path) as conn:
        conn.execute(
            "CREATE TABLE reports (id INTEGER PRIMARY KEY AUTOINCREMENT, notice_id TEXT NOT NULL "
            "DEFAULT '', kind TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', "
            "created_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO reports (kind, detail, created_at) VALUES ('other','예전','2026')"
        )
    for _ in range(2):  # 다시 켜도 같다
        reports = create_app(config).state.container.reports
        assert reports.counts() == {"new": 1, "checked": 0}
    # 앞 판으로 되돌려도 의견을 적을 수 있다
    with sqlite3.connect(config.db_path) as conn:
        conn.execute("INSERT INTO reports (kind, detail, created_at) VALUES ('other','x','2026')")
    assert reports.counts()["new"] == 2
