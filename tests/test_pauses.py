"""멈춤 단추. 알림, 유료 AI, 수집을 하나씩 멈추고, 다시 켜면 설정이 정한 대로만 돌아간다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.adapters.crawler.asset_reader import UnreadableAssetError
from app.adapters.crawler.politeness_gate import (
    CatchUpGate,
    FirstReadGate,
    ServerPolitenessGate,
    VisitorImageGate,
)
from app.adapters.db.collection_repository import SqliteCollectionLog
from app.adapters.db.connection import SqliteManager
from app.adapters.db.ops_repository import SqliteOpsRepository
from app.adapters.push.web_push import PushResult
from app.api.app_factory import create_app
from app.config import AppConfig
from app.container import AppContainer
from app.domain.alerts import Signal
from app.domain.reminder import PushMessage, PushSubscription
from app.services import _sync_support
from app.services.pauses import KEPT, KST, Pauses, Switch
from tests.support.ai import FakeAI
from tests.support.notices import store_one
from tests.support.people import join, save
from tests.support.push import FakeSender, device_body, remind_at

pytestmark = pytest.mark.today("2026-12-28")

API = "/api/v1/admin/pauses"
ADMIN = {"X-Admin-Token": "admin-token-for-test"}


@pytest.fixture
def settings() -> dict[str, str]:
    return {"ADMIN_TOKEN": ADMIN["X-Admin-Token"], "AI_DAILY_CALL_CAP": "2"}


@pytest.fixture
def container(app: FastAPI) -> AppContainer:
    return app.state.container


@pytest.fixture
def pauses(db: SqliteManager) -> Pauses:
    return Pauses(SqliteOpsRepository(db))


def _at(pauses: Pauses, moment: str) -> datetime:
    now = datetime.fromisoformat(moment).replace(tzinfo=KST)
    pauses._now = lambda: now
    return now


def _press(pauses: Pauses, switch: Switch, paused: bool, moment: str) -> None:
    _at(pauses, moment)
    pauses.press(switch, paused, "시험")


# ── 단추 ────────────────────────────────────────────────────────────────


def test_only_one_thing_stops_and_it_stays_stopped_after_a_restart(
    db: SqliteManager, pauses: Pauses
) -> None:
    _press(pauses, Switch.AI, True, "2026-12-28T10:00")
    again = Pauses(SqliteOpsRepository(db))
    assert [again.is_paused(s) for s in Switch] == [False, True, False]
    assert again.view() == pauses.view()
    again.press(Switch.AI, False, "시험")
    assert not Pauses(SqliteOpsRepository(db)).is_paused(Switch.AI)


def test_pressing_twice_keeps_when_it_stopped(pauses: Pauses) -> None:
    _press(pauses, Switch.CRAWL, True, "2026-12-28T10:00")
    _press(pauses, Switch.CRAWL, True, "2026-12-29T09:00")
    assert pauses.view_of(Switch.CRAWL)["at"] == "2026-12-28T10:00:00+09:00"
    assert len(pauses.view()["log"]) == 1


def test_a_switch_pressed_long_ago_is_still_stopped(pauses: Pauses) -> None:
    """기록은 오래되면 지워지지만 멈춘 것은 남는다."""
    pauses.press(Switch.CRAWL, True, "시험")
    for n in range(KEPT + 10):
        pauses.press(Switch.ALERTS, n % 2 == 0, "시험")
    assert len(pauses.view()["log"]) == KEPT
    assert pauses.is_paused(Switch.CRAWL)


def test_gaps_are_the_times_it_was_stopped(pauses: Pauses) -> None:
    _press(pauses, Switch.ALERTS, True, "2026-12-28T10:00")
    _press(pauses, Switch.AI, True, "2026-12-28T10:30")
    _press(pauses, Switch.ALERTS, False, "2026-12-28T11:00")
    _press(pauses, Switch.ALERTS, True, "2026-12-29T10:00")
    now = _at(pauses, "2026-12-29T12:00")
    hours = [(a.day, a.hour, b.hour) for a, b in pauses.gaps(Switch.ALERTS)]
    assert hours == [(28, 10, 11), (29, 10, 12)] and now.hour == 12
    assert pauses.gaps(Switch.CRAWL) == []


def test_the_operator_is_reminded_after_a_day(pauses: Pauses) -> None:
    _press(pauses, Switch.ALERTS, True, "2026-12-28T21:10")
    assert pauses.forgotten(_at(pauses, "2026-12-29T21:09")) == []
    [told] = pauses.forgotten(_at(pauses, "2026-12-29T21:10"))
    assert (told.kind, told.title, told.day) == ("paused", "알림", "2026-12-28")
    assert told.why == "12.28 21:10 중지"
    [later] = pauses.forgotten(_at(pauses, "2027-01-03T09:00"))
    assert later == told  # 날마다 새것으로 보이면 아침마다 알림이 간다
    pauses.press(Switch.ALERTS, False, "시험")
    assert pauses.forgotten(_at(pauses, "2027-01-03T10:00")) == []


# ── 관리자 문 ───────────────────────────────────────────────────────────


def test_only_the_admin_can_press(client: TestClient) -> None:
    assert client.get(API).status_code == 401
    assert client.put(f"{API}/alerts", json={"paused": True}).status_code == 401
    items = client.get(API, headers=ADMIN).json()["items"]
    assert [(i["id"], i["paused"], i["at"], i["by"]) for i in items] == [
        ("alerts", False, "", ""),
        ("ai", False, "", ""),
        ("crawl", False, "", ""),
    ]


def test_it_says_who_stopped_it_and_when(client: TestClient) -> None:
    stopped = client.put(f"{API}/alerts", json={"paused": True}, headers=ADMIN).json()
    assert stopped["paused"] and stopped["by"] == "관리자 화면" and stopped["at"]
    sent = {"paused": False, "by": " 배포  세션 "}
    assert client.put(f"{API}/alerts", json=sent, headers=ADMIN).json()["by"] == "배포 세션"
    log = client.get(API, headers=ADMIN).json()["log"]
    assert [(p["id"], p["paused"], p["by"]) for p in log] == [
        ("alerts", False, "배포 세션"),
        ("alerts", True, "관리자 화면"),
    ]


@pytest.mark.parametrize(
    ("name", "body", "status"),
    [
        ("everything", {"paused": True}, 404),
        ("alerts", {}, 422),
        ("alerts", {"paused": True, "by": "가" * 21}, 422),
    ],
)
def test_wrong_presses_change_nothing(
    client: TestClient, name: str, body: dict[str, object], status: int
) -> None:
    assert client.put(f"{API}/{name}", json=body, headers=ADMIN).status_code == status
    assert client.get(API, headers=ADMIN).json()["log"] == []


def test_what_the_settings_turned_off_stays_off(client: TestClient) -> None:
    """시험하는 서버는 수집을 끄고 AI의 열쇠가 없고 마감 변경 알림을 켜지 않았다."""
    container = client.app.state.container  # type: ignore[attr-defined]
    for name in Switch:
        client.put(f"{API}/{name}", json={"paused": True}, headers=ADMIN)
        client.put(f"{API}/{name}", json={"paused": False}, headers=ADMIN)
    items = client.get(API, headers=ADMIN).json()["items"]
    assert [(i["off"], i["off_parts"]) for i in items] == [
        (False, ["moved_deadlines"]),
        (True, []),
        (True, []),
    ]
    assert not container.deadline_changes._tells
    assert not container.analyzer.ai_enabled and container.analyzer.budget_left == 0
    assert container._crawling_since() is None


def test_a_new_server_is_still_stopped(config: AppConfig) -> None:
    with TestClient(create_app(config)) as client:
        client.put(f"{API}/crawl", json={"paused": True}, headers=ADMIN)
    with TestClient(create_app(config)) as client:
        assert client.app.state.container.pauses.is_paused(Switch.CRAWL)  # type: ignore
        assert client.get("/healthz").status_code == 200


def test_it_is_the_first_thing_to_decide_after_a_day(client: TestClient) -> None:
    container = client.app.state.container  # type: ignore[attr-defined]
    _press(container.pauses, Switch.CRAWL, True, "2026-12-26T10:00")
    first = client.get("/api/v1/admin/upkeep", headers=ADMIN).json()["to_decide"][0]
    assert (first["kind"], first["title"], first["day"]) == ("paused", "수집", "2026-12-26")


# ── 알림 ────────────────────────────────────────────────────────────────


@pytest.fixture
def registered(client: TestClient, sender: FakeSender) -> FakeSender:
    """1월 7일에 끝나는 마감을 등록하고 알림을 켰다."""
    store_one(client, "n1", "국가장학금 1차 신청", "2027-01-07T18:00")
    join(client)
    client.put("/api/v1/push/subscription", json=device_body())
    save(client, "n1")
    sender.sent.clear()
    return sender


def test_alerts_go_once_when_resumed_the_same_day(
    client: TestClient, registered: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    pauses = client.app.state.container.pauses  # type: ignore[attr-defined]
    pauses.press(Switch.ALERTS, True, "시험")
    assert remind_at(client, monkeypatch, "2027-01-04T09:00") == 0
    pauses.press(Switch.ALERTS, False, "시험")
    assert remind_at(client, monkeypatch, "2027-01-04T15:00") == 1
    assert remind_at(client, monkeypatch, "2027-01-04T16:00") == 0
    assert [m.title for _, m in registered.sent] == ["3일 뒤 마감"]


def test_alerts_whose_day_has_passed_are_not_sent_later(
    client: TestClient, registered: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    pauses = client.app.state.container.pauses  # type: ignore[attr-defined]
    pauses.press(Switch.ALERTS, True, "시험")
    assert remind_at(client, monkeypatch, "2027-01-04T09:00") == 0
    pauses.press(Switch.ALERTS, False, "시험")
    assert remind_at(client, monkeypatch, "2027-01-05T09:00") == 0
    assert remind_at(client, monkeypatch, "2027-01-06T09:00") == 1
    assert [m.title for _, m in registered.sent] == ["내일 마감"]


def test_stopping_works_in_the_middle_of_sending(
    client: TestClient, registered: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.cookies.clear()
    join(client)
    client.put("/api/v1/push/subscription", json=device_body("b"))
    save(client, "n1")
    registered.sent.clear()
    pauses = client.app.state.container.pauses  # type: ignore[attr-defined]
    send: Callable[..., PushResult] = registered.send

    def send_and_stop(
        device: PushSubscription, message: PushMessage, keep_s: int = 0
    ) -> PushResult:
        pauses.press(Switch.ALERTS, True, "시험")
        return send(device, message, keep_s)

    monkeypatch.setattr(registered, "send", send_and_stop)
    assert remind_at(client, monkeypatch, "2027-01-04T09:00") == 1
    monkeypatch.setattr(registered, "send", send)
    pauses.press(Switch.ALERTS, False, "시험")
    assert remind_at(client, monkeypatch, "2027-01-04T10:00") == 1
    assert sorted(name for name, _ in registered.sent) == ["a", "b"]


def test_a_student_can_still_turn_alerts_on(client: TestClient, sender: FakeSender) -> None:
    client.app.state.container.pauses.press(Switch.ALERTS, True, "시험")  # type: ignore
    join(client)
    assert client.put("/api/v1/push/subscription", json=device_body()).json() == {"on": True}


# ── 유료 AI ─────────────────────────────────────────────────────────────


NOTICE = {
    "title": "장학생 모집",
    "body_text": "신청은 2027년 1월 20일까지",
    "board_label": "학사",
    "department": "학생복지팀",
    "posted_at": "2026-12-28",
    "attachment_texts": [],
    "images": [],
}


def test_the_paid_ai_is_not_asked_and_keeps_its_daily_count(container: AppContainer) -> None:
    ai, pauses, paid = container.analyzer, container.pauses, FakeAI()
    paid_analyze = paid.analyze
    paid.analyze = lambda may_ask_again, **kw: paid_analyze(**kw)  # type: ignore[method-assign]
    ai._claude = paid  # type: ignore[assignment]

    def ask() -> str:
        return ai.analyze(**NOTICE).source

    assert ask() == "anthropic" and ai.budget_left == 1
    pauses.press(Switch.AI, True, "시험")
    assert (ai.has_budget, ai.budget_left, ai._may_ask_again()) == (False, 0, False)
    assert ask() != "anthropic" and len(paid.read) == 1
    pauses.press(Switch.AI, False, "시험")
    assert ai.has_budget and ai.budget_left == 1  # 멈추기 전에 쓴 것은 그대로다
    assert ask() == "anthropic"
    assert ask() != "anthropic" and len(paid.read) == 2  # 다시 켜도 하루 한도를 넘지 않는다


def test_past_notices_are_not_marked_as_failed_while_the_ai_is_stopped(
    container: AppContainer, monkeypatch: pytest.MonkeyPatch
) -> None:
    container.pauses.press(Switch.AI, True, "시험")
    monkeypatch.setattr(container.past_service, "_expected", lambda day: 1 / 0)
    assert container.past_service.read_one_fact() == ""


# ── 수집 ────────────────────────────────────────────────────────────────


def test_no_door_to_the_school_opens_and_nothing_is_counted(db: SqliteManager) -> None:
    stopped = [False]
    now = [1_800_000_000.0]
    gate = ServerPolitenessGate(db, time_fn=lambda: now[0], is_paused=lambda: stopped[0])
    gate._sleep_fn = lambda s: None
    doors = (gate, CatchUpGate(gate), FirstReadGate(gate), VisitorImageGate(gate))

    def state() -> tuple[object, ...]:
        log = SqliteCollectionLog(db).gates()["www"]
        with db.connection() as conn:
            row = conn.execute("SELECT * FROM politeness_state WHERE server_key='www'").fetchone()
        return log, tuple(row)

    assert gate.try_acquire("www")[0]
    before = state()
    now[0], stopped[0] = now[0] + 3600, True
    for door in doors:
        for asset in (False, True):
            assert door.try_acquire("www", asset=asset) == (False, "interval")
    assert not gate.is_free("www", 60) and not gate.try_acquire_past("www", 60)
    assert state() == before
    stopped[0] = False
    assert gate.is_free("www", 60) and gate.try_acquire("www")[0]
    assert gate.try_acquire("www") == (False, "interval")  # 다시 켜도 간격은 그대로다


def test_stopping_while_waiting_for_a_turn_is_heard(db: SqliteManager) -> None:
    stopped, now = [False], [1_800_000_000.0]
    gate = ServerPolitenessGate(db, time_fn=lambda: now[0], is_paused=lambda: stopped[0])

    def sleep(seconds: float) -> None:
        now[0] += seconds
        stopped[0] = True

    gate._sleep_fn = sleep
    assert gate.try_acquire("www")[0]
    assert gate.try_acquire("www", max_wait_s=61) == (False, "interval")


def test_nothing_asks_the_school_while_collection_is_stopped(
    container: AppContainer, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.host)
        return httpx.Response(200, html="<html></html>")

    monkeypatch.setattr(_sync_support, "_transport", lambda: httpx.MockTransport(answer))
    noon = datetime(2026, 12, 28, 12, tzinfo=KST).timestamp()
    clock = [noon]
    container.catch_up._now = container.rules._now = lambda: clock[0]
    container.politeness._time_fn = lambda: clock[0]
    container.politeness._sleep_fn = lambda s: None

    def every_way() -> None:
        clock[0] += 3600
        container.catch_up.step()
        container.rules.step()
        container.past_service.night_step()
        container.sync_service.sync_once(include_campus_portal=True)
        with pytest.raises(UnreadableAssetError):
            container.sync_service.fetch_and_cache_image("https://www.kw.ac.kr/a.png")

    container.pauses.press(Switch.CRAWL, True, "시험")
    every_way()
    assert asked == []
    assert container.sync_service.sync_once()["board_errors"] == []  # 못 읽은 것이 아니다
    container.pauses.press(Switch.CRAWL, False, "시험")
    every_way()
    assert "www.kw.ac.kr" in asked and len(set(asked)) > 3


def test_a_stopped_collection_is_not_a_broken_one(
    container: AppContainer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """멈춘 동안과 다시 켠 바로 뒤에는 수집이 멈췄다거나 게시판이 끊겼다고 알리지 않는다."""
    container.config = replace(container.config, sync_enabled=True)
    reader = container.alerts._read.__self__  # type: ignore[attr-defined]
    looked: list[int] = []
    monkeypatch.setattr(container.board_watch, "step", lambda: looked.append(1))
    now = [datetime(2026, 12, 28, 10, tzinfo=KST).timestamp()]
    reader._clock = lambda: now[0]
    reader._began = now[0]
    monkeypatch.setattr("app.container.time.time", lambda: now[0])

    def stale() -> float | None:
        return reader.read()[Signal.CRAWLER_STALE]

    container._watch_boards()
    now[0] += 1800
    assert stale() == 30 and looked == [1]
    _press(container.pauses, Switch.CRAWL, True, "2026-12-28T10:30")
    now[0] += 4 * 3600
    container._watch_boards()
    assert stale() is None and looked == [1]
    _press(container.pauses, Switch.CRAWL, False, "2026-12-28T14:30")
    now[0] += 300
    container._watch_boards()
    assert stale() == 5 and looked == [1]
    now[0] += 2 * 3600
    container._watch_boards()
    assert stale() == 125 and looked == [1, 1]  # 다시 켰는데도 못 받으면 알린다
