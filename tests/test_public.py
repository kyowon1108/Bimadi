"""외부 공개에 필요한 것: 탈퇴, 보관 기간, 요청 제한, 보안 머리글."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.adapters.ai.redactor import PiiRedactor
from app.adapters.crawler.politeness_gate import VisitorImageGate
from app.api import app_factory, guard
from app.api.guard import MAX_BODY_BYTES, RateLimiter, client_key, rule_for
from app.domain.notice import Notice
from tests.fixtures import build_sample_notices
from tests.support.people import believe_kakao, log_in as _login

pytestmark = pytest.mark.today("2026-12-28")

QUICK_START = "/api/v1/auth/quick-start"
SAVED = {
    "notice_id": "seed-53853",
    "deadline_label": "일반휴학 신청",
    "ends_at": "2027-02-26T17:00",
}


@pytest.fixture
def settings() -> dict[str, str]:
    return {"KAKAO_CLIENT_ID": "id", "ADMIN_TOKEN": "right-token"}


@pytest.fixture
def notices() -> list[Notice]:
    return build_sample_notices()


@pytest.fixture
def browser() -> dict[str, bool]:
    return {"follow_redirects": False}


@pytest.fixture
def app(app, monkeypatch: pytest.MonkeyPatch):
    believe_kakao(app, monkeypatch)
    return app


def _db(client: TestClient) -> sqlite3.Connection:
    return sqlite3.connect(client.app.state.container.config.db_path)


def _tables_about_people(conn: sqlite3.Connection) -> list[str]:
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    return [
        n
        for n in names
        if any(c[1] == "student_id" for c in conn.execute(f"PRAGMA table_info({n})"))
    ]


def test_leaving_removes_every_trace_of_the_person(client: TestClient) -> None:
    client.post(QUICK_START, json={"department": "소프트웨어학부", "grade": 2})
    client.post("/api/v1/bookmarks", json=SAVED)
    old_cookie = client.cookies["bimadi_session"]
    assert client.delete("/api/v1/me").json() == {"deleted": True}

    with _db(client) as conn:
        for table in _tables_about_people(conn):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table
        assert conn.execute("SELECT count(*) FROM students").fetchone()[0] == 0
    client.cookies.set("bimadi_session", old_cookie)
    assert client.get("/api/v1/me").json()["authenticated"] is False


def test_leaving_does_not_touch_others_and_needs_a_session(client: TestClient) -> None:
    client.post(QUICK_START, json={"department": "소프트웨어학부", "grade": 2})
    client.post("/api/v1/bookmarks", json=SAVED)
    other = client.cookies["bimadi_session"]
    client.cookies.clear()
    assert client.delete("/api/v1/me").status_code == 401
    client.post(QUICK_START, json={"department": "경영학부", "grade": 1})
    client.delete("/api/v1/me")
    client.cookies.clear()
    client.cookies.set("bimadi_session", other)
    assert len(client.get("/api/v1/bookmarks").json()["items"]) == 1


def test_people_are_forgotten_after_the_promised_time(client: TestClient) -> None:
    now = datetime.now(UTC)
    ages = {"g-old": (None, 32), "g-new": (None, 29), "m-old": ("k1", 366), "m-new": ("k2", 200)}
    with _db(client) as conn:
        for sid, (kakao, days) in ages.items():
            stamp = (now - timedelta(days=days)).isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO students (id, kakao_id, nickname, created_at, updated_at)"
                " VALUES (?, ?, 'x', ?, ?)",
                (sid, kakao, stamp, stamp),
            )
            conn.execute(
                "INSERT INTO bookmarks (student_id, notice_id, created_at) VALUES (?, 'n', 'c')",
                (sid,),
            )
    assert client.app.state.container.auth_service.delete_inactive() == 2
    with _db(client) as conn:
        for table, column in (("students", "id"), ("bookmarks", "student_id")):
            left = {r[0] for r in conn.execute(f"SELECT {column} FROM {table}")}
            assert left == {"g-new", "m-new"}


def test_guest_copy_is_gone_after_joining_an_account(client: TestClient) -> None:
    _login(client, "100:이름")
    client.cookies.clear()
    client.post(QUICK_START, json={"department": "소프트웨어학부", "grade": 2})
    client.post("/api/v1/bookmarks", json=SAVED)
    _login(client, "100:이름")
    assert len(client.get("/api/v1/bookmarks").json()["items"]) == 1
    with _db(client) as conn:
        assert conn.execute("SELECT count(*) FROM students").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM bookmarks").fetchone()[0] == 1


def test_second_major_moves_from_guest_to_account(client: TestClient) -> None:
    mine = {"department": "소프트웨어학부", "second_department": "경영학부", "grade": 2}
    client.post(QUICK_START, json=mine)
    _login(client, "100:이름")
    with _db(client) as conn:
        rows = conn.execute("SELECT department, second_department FROM students").fetchall()
    assert [tuple(r) for r in rows] == [("소프트웨어학부", "경영학부")]


def test_new_guests_are_limited_but_known_ones_are_not(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_factory, "NEW_GUESTS_PER_HOUR", 3)
    for _ in range(3):
        client.cookies.clear()
        assert client.post(QUICK_START, json={}).status_code == 200
    assert client.post(QUICK_START, json={"grade": 1}).status_code == 200  # 쓰던 사람
    client.cookies.clear()
    blocked = client.post(QUICK_START, json={})
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0


def test_rate_limiter_counts_per_client_and_forgets_after_the_window() -> None:
    now = [0.0]
    limiter = RateLimiter(max_keys=2, clock=lambda: now[0])
    assert [limiter.hit("r", "a", 2, 60) for _ in range(3)] == [0, 0, 60]
    assert limiter.hit("r", "b", 2, 60) == 0
    now[0] = 61.0
    assert limiter.hit("r", "a", 2, 60) == 0
    for name in "cdef":
        limiter.hit("r", name, 2, 60)
    assert len(limiter._windows) == 2


def test_client_key_groups_ipv6_and_rules_cover_the_api() -> None:
    assert client_key("2001:db8:1:2:3::1") == client_key("2001:db8:1:2:ffff::9")
    assert client_key("::ffff:1.2.3.4") == "1.2.3.4"
    assert client_key("") == "unknown"
    assert rule_for("GET", "/me/")[0] == "page"
    assert rule_for("GET", "/covers/money-1.webp") is None
    assert rule_for("GET", "/notices/none.x")[0] == "page"
    assert rule_for("GET", "/healthz") is None
    assert rule_for("DELETE", "/api/v1/me")[0] == "write"
    assert rule_for("GET", "/api/v1/notices/x/images/y/view")[0] == "image"
    # 사고가 나면 새로고침을 거듭하다 중지 단추를 누른다. 휴대폰 잇기와 같은 갈래면 1분을 막힌다
    assert rule_for("PUT", "/api/v1/admin/pauses/alerts")[0] == "admin-screen"
    assert rule_for("GET", "/api/v1/admin/operator")[0] == "admin"


def test_writes_stop_at_the_limit(client: TestClient) -> None:
    codes = [client.post("/api/v1/auth/logout").status_code for _ in range(301)]
    assert codes[:300] == [200] * 300
    assert codes[300] == 429
    assert client.get("/healthz").status_code == 200


def test_big_bodies_are_refused(client: TestClient) -> None:
    big = b"x" * (MAX_BODY_BYTES + 1)
    json_type = {"content-type": "application/json"}
    assert client.post(QUICK_START, content=big, headers=json_type).status_code == 413
    unannounced = client.post(QUICK_START, content=iter([big, big]), headers=json_type)
    assert unannounced.status_code in {400, 413}
    # 자료 넣기는 크기 한도가 따로 있고, 토큰이 없으면 여전히 막힌다
    assert client.post("/api/v1/admin/import", content=big).status_code == 404


def test_pages_carry_security_headers_and_hide_api_docs(client: TestClient) -> None:
    for path in ("/healthz", "/api/v1/me", "/api/v1/none"):
        headers = client.get(path).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in headers["content-security-policy"]
        assert headers["x-robots-tag"] == "noindex"
    assert client.get("/api/docs").status_code == 404
    assert "openapi" not in client.get("/openapi.json").text
    assert client.get("/%00").status_code == 404


def test_a_guest_cookie_never_opens_the_account_made_from_it(client: TestClient) -> None:
    client.post(QUICK_START, json={"department": "소프트웨어학부", "grade": 2})
    client.post("/api/v1/bookmarks", json=SAVED)
    planted = client.cookies["bimadi_session"]
    _login(client, "200:이름")
    me = client.get("/api/v1/me").json()["student"]
    assert me["department"] == "소프트웨어학부"
    assert len(client.get("/api/v1/bookmarks").json()["items"]) == 1
    client.cookies.clear()
    client.cookies.set("bimadi_session", planted)
    assert client.get("/api/v1/me").json()["authenticated"] is False


def test_late_writes_do_not_bring_a_deleted_person_back(client: TestClient) -> None:
    client.post(QUICK_START, json={"department": "소프트웨어학부", "grade": 2})
    container = client.app.state.container
    profile = container.auth_service.resolve_student(client.cookies["bimadi_session"])
    client.delete("/api/v1/me")
    container.auth_service.update_profile(profile, nickname="늦음")
    container.schedule_service.bookmark(profile, "seed-53853")
    with _db(client) as conn:
        for table in ("students", "bookmarks"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table


def test_other_sites_cannot_act_for_the_visitor(client: TestClient) -> None:
    client.post(QUICK_START, json={})
    cross = {"sec-fetch-site": "cross-site"}
    assert client.post("/api/v1/auth/logout", headers=cross).status_code == 403
    assert client.get("/api/v1/me", headers=cross).json()["authenticated"] is True
    assert client.post("/api/v1/auth/logout", headers={"sec-fetch-site": "same-origin"}).json()


def test_long_paths_are_not_found_and_text_is_compressed(client: TestClient) -> None:
    assert client.get("/" + "a" * 300).status_code == 404
    feed = client.get("/api/v1/notices", headers={"accept-encoding": "gzip"})
    assert feed.headers["content-encoding"] == "gzip"
    assert feed.json()["items"]


def test_visitor_images_have_their_own_budget_and_rest_with_the_crawler(client: TestClient) -> None:
    gate = client.app.state.container.politeness
    images = VisitorImageGate(gate, daily_cap=2)
    assert [images.try_acquire("www")[0] for _ in range(3)] == [True, True, False]
    fresh = VisitorImageGate(gate, daily_cap=9)
    fresh.record_block("ee", hard=True)
    assert fresh.try_acquire("ee") == (False, "cooldown")
    assert gate.try_acquire("ee")[0] is True  # 그림이 막혀도 공지는 계속 읽는다
    gate.record_block("biz", hard=True)
    assert fresh.try_acquire("biz") == (False, "cooldown")


def test_bare_student_ids_and_titles_are_masked(client: TestClient) -> None:
    redact = PiiRedactor().redact
    assert redact("홍길동 2021123456") == "홍길동 [번호]"
    assert (
        redact("https://x.kw.ac.kr/view?no=2021123456") == "https://x.kw.ac.kr/view?no=2021123456"
    )
    assert redact("2026-12-26, 02-940-5061, 20,211,234") == "2026-12-26, 02-940-5061, 20,211,234"


def _scope(path: str = "/api/v1/x/view", client: str = "9.9.9.9") -> dict:
    return {
        "type": "http",
        "method": "GET",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [],
        "client": (client, 1),
    }


def test_one_client_cannot_hold_every_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guard, "MAX_IN_FLIGHT_PER_CLIENT", 2)

    async def scenario() -> tuple[list[int], dict[str, int]]:
        release = asyncio.Event()
        statuses: list[int] = []

        async def slow_app(scope, receive, send) -> None:
            await release.wait()
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        async def receive() -> dict:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict) -> None:
            if message["type"] == "http.response.start":
                statuses.append(message["status"])

        gate = guard.RequestGuard(slow_app, limiter=RateLimiter(), max_import_bytes=1)
        held = [asyncio.create_task(gate(_scope(), receive, send)) for _ in range(2)]
        await asyncio.sleep(0)
        await gate(_scope(), receive, send)
        page = asyncio.create_task(gate(_scope("/app.js"), receive, send))
        other = asyncio.create_task(gate(_scope(client="8.8.8.8"), receive, send))
        held[0].cancel()  # 도중에 끊긴 요청도 자리를 돌려준다
        release.set()
        await asyncio.gather(*held, page, other, return_exceptions=True)
        return statuses, gate._in_flight

    statuses, left = asyncio.run(scenario())
    assert statuses == [429, 200, 200, 200]
    assert left == {}


def test_a_body_that_never_arrives_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guard, "BODY_TIMEOUT_S", 0.05)

    async def scenario() -> int:
        statuses: list[int] = []

        async def reading_app(scope, receive, send) -> None:
            await receive()

        async def never() -> dict:
            await asyncio.sleep(5)
            return {}

        async def send(message: dict) -> None:
            if message["type"] == "http.response.start":
                statuses.append(message["status"])

        gate = guard.RequestGuard(reading_app, limiter=RateLimiter(), max_import_bytes=1)
        await gate(_scope(), never, send)
        return statuses[0]

    assert asyncio.run(scenario()) == 408


def test_details_already_stored_are_masked_when_the_app_starts(client: TestClient) -> None:
    phone = "010-1234-5678"
    with _db(client) as conn:
        conn.execute(
            "UPDATE notices SET title=?, benefit_text=?, deadlines_json=? WHERE id='seed-53853'",
            (f"문의 {phone}", f"문의 {phone}", f'[{{"label": "{phone}", "kind": "apply"}}]'),
        )
    client.app.state.container.notice_repo.sanitize_stored_notices()
    with _db(client) as conn:
        row = conn.execute(
            "SELECT title, benefit_text, deadlines_json FROM notices WHERE id='seed-53853'"
        ).fetchone()
    assert phone not in "".join(row)
