"""서비스가 멈추면 운영자의 휴대폰으로만 알린다."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.probes.ai import AiProbe
from app.adapters.push.web_push import PushResult
from app.api.app_factory import create_app
from app.api.contact_routes import SESSION_COOKIE
from app.config import AppConfig
from app.domain.alerts import RULES
from app.domain.reminder import PushSubscription
from app.domain.student import StudentProfile
from app.services.operator_alerts import CODE_LIFE_S, WHAT_TO_DO, Paired
from tests.support.push import AUTH, HOST, P256DH, FakeSender

ADMIN = {"X-Admin-Token": "admin-token-for-test"}


@pytest.fixture
def settings() -> dict[str, str]:
    return {"ADMIN_TOKEN": ADMIN["X-Admin-Token"], "PUBLIC_BASE_URL": "https://bimadi.example"}


@pytest.fixture
def app(config: AppConfig):
    with TestClient(create_app(config)) as client:
        container = client.app.state.container
        sender = FakeSender()
        container.operator_alerts._sender = sender
        yield client, container, sender


def _member(container, name: str, mode: str = "kakao", device: bool = True) -> StudentProfile:
    student = StudentProfile(id=name, auth_mode=mode, kakao_id=name if mode == "kakao" else None)
    container.student_repo.save(student)
    if device:
        container._push.save(name, PushSubscription(HOST + name, P256DH, AUTH), "2026-12-28")
    return student


def test_only_the_admin_can_make_a_link(app) -> None:
    client, _, _ = app
    assert client.post("/api/v1/admin/operator").status_code == 401
    url = client.post("/api/v1/admin/operator", headers=ADMIN).json()["url"]
    assert url.startswith("https://bimadi.example/operator?code=")
    assert client.get("/api/v1/admin/operator", headers=ADMIN).json() == {"devices": 0}


def test_a_link_works_once_and_only_for_an_account_with_a_phone(app) -> None:
    _, container, sender = app
    alerts = container.operator_alerts
    code = alerts.new_code()
    assert alerts.pair("wrong", _member(container, "m")) is Paired.EXPIRED
    assert alerts.pair(code, None) is Paired.NEEDS_ACCOUNT
    assert alerts.pair(code, _member(container, "g", "guest")) is Paired.NEEDS_ACCOUNT
    assert alerts.pair(code, _member(container, "n", device=False)) is Paired.NEEDS_DEVICE
    assert sender.sent == []
    assert alerts.pair(code, _member(container, "m")) is Paired.DONE
    assert [name for name, _ in sender.sent] == ["m"]
    assert alerts.pair(code, _member(container, "x")) is Paired.EXPIRED
    assert alerts.device_count() == 1


def test_an_old_link_is_refused(app) -> None:
    _, container, _ = app
    alerts, now = container.operator_alerts, [1_800_000_000.0]
    alerts._clock = lambda: now[0]
    code = alerts.new_code()
    now[0] += CODE_LIFE_S + 1
    assert alerts.pair(code, _member(container, "m")) is Paired.EXPIRED


def test_the_page_tells_what_to_do_next(app) -> None:
    client, container, _ = app
    code = container.operator_alerts.new_code()
    page = client.get("/operator", params={"code": code})
    assert "카카오로 로그인" in page.text and page.headers["cache-control"] == "no-store"
    assert code not in page.text
    assert "만료" in client.get("/operator?code=<script>").text


def test_only_what_needs_a_person_reaches_the_phone(app, monkeypatch) -> None:
    _, container, sender = app
    alerts = container.operator_alerts
    monkeypatch.setattr("threading.Thread.start", lambda self: self.run())
    alerts.tell("CrawlerStale", "수집 멈춤", True)
    assert sender.sent == []  # 아직 이은 휴대폰이 없다
    alerts.pair(alerts.new_code(), _member(container, "m"))
    _member(container, "other")
    sender.sent.clear()
    alerts.tell("LargeWAL", "WAL 커짐", True)
    alerts.tell("CrawlerStale", "수집 멈춤", True)
    alerts.tell("CrawlerStale", "수집 멈춤", False)
    assert [(name, m.title) for name, m in sender.sent] == [
        ("m", "비마디 경고: 수집 멈춤"),
        ("m", "비마디 정상: 수집 멈춤"),
    ]
    sender.answer = PushResult.GONE
    alerts.tell("AIFailing", "AI 호출 실패", True)
    assert alerts.device_count() == 0


def _tap(client: TestClient, container, who: str = "") -> str:
    """알림을 누른 휴대폰이 옮겨 가는 곳."""
    client.cookies.clear()
    if who:
        client.cookies.set(SESSION_COOKIE, container.codec.sign(who))
    answer = client.get("/operator/today", follow_redirects=False)
    assert answer.status_code == 302 and answer.text == ""
    assert answer.headers["cache-control"] == "no-store"
    return answer.headers["location"]


def test_a_tap_opens_today_only_for_the_operator(config: AppConfig) -> None:
    """관리자 문의 주소는 운영자로 로그인한 브라우저에만 나간다."""
    with TestClient(create_app(replace(config, admin_port=8090))) as client:
        container, sender = client.app.state.container, FakeSender()
        alerts = container.operator_alerts
        alerts._sender = sender
        one, other = _member(container, "m"), _member(container, "other")
        assert [_tap(client, container, who) for who in ("", "m")] == ["/", "/"]  # 아직 안 이었다
        assert not alerts.is_operator(replace(one, id=""))
        alerts.pair(alerts.new_code(), one)
        alerts.notify("오늘 정할 것 1건", "할 일", "operator-day")
        assert {m.url for _, m in sender.sent} == {"/operator/today"}
        assert _tap(client, container, "m") == "http://bimadi:8090/admin/#today"
        assert [_tap(client, container, who) for who in ("", other.id, "none")] == ["/"] * 3
        client.cookies.set(SESSION_COOKIE, "m.wrong")
        assert client.get("/operator/today", follow_redirects=False).headers["location"] == "/"
        alerts.unpair()
        assert _tap(client, container, "m") == "/"


def test_without_a_door_the_tap_stays_on_the_same_address(app) -> None:
    client, container, _ = app
    container.operator_alerts.pair(container.operator_alerts.new_code(), _member(container, "m"))
    assert _tap(client, container, "m") == "/admin/#today"


def test_the_door_is_not_written_where_students_can_read_it() -> None:
    front = Path(__file__).parent.parent / "frontend"
    files = [f for d in ("src", "public") for f in (front / d).rglob("*") if f.is_file()]
    assert len(files) > 100
    assert [f for f in files if b":8090" in f.read_bytes() or b"/operator/" in f.read_bytes()] == []


def test_every_message_belongs_to_a_rule() -> None:
    assert set(WHAT_TO_DO) <= {rule.name for rule in RULES}


def test_ai_failures_are_counted_until_one_works() -> None:
    probe = AiProbe()
    for _ in range(3):
        probe.failed("claude", RuntimeError("credit"))
    assert probe.failures_in_a_row == 3
    probe._record(model="claude", seen=type(probe._fresh)(ok=1), error="")
    assert probe.failures_in_a_row == 0


def test_the_admin_can_see_how_a_deadline_alert_looks(app, monkeypatch) -> None:
    client, container, _ = app
    path = "/api/v1/admin/operator/deadline"
    assert client.post(path).status_code == 401
    assert client.post(path, headers=ADMIN).status_code == 404  # 이은 휴대폰이 없다
    student = _member(container, "m")
    container.operator_alerts.pair(container.operator_alerts.new_code(), student)
    asked = []
    monkeypatch.setattr(
        container.reminders,
        "rehearse",
        lambda who: asked.append(who) or [PushResult.SENT, PushResult.FAILED],
    )
    assert client.post(path, headers=ADMIN).json() == {"devices": 2, "sent": 1}
    assert asked == ["m"]
