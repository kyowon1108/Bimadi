"""관리자 화면이 보는 것: 접속 재기, 서버 상태, 넘치는 요청 돌려보내기, 예외, 알림."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import sqlite3
import sys
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.adapters.ai.redactor import PiiRedactor
from app.adapters.db.connection import SqliteManager
from app.adapters.db.ops_repository import SqliteOpsRepository
from app.adapters.db.traffic_repository import REST_AFTER_S, SqliteTrafficRepository
from app.adapters.probes.ai import AiProbe
from app.adapters.probes.cgroup import Cgroup, ThrottleProbe
from app.adapters.probes.event_loop import EventLoopProbe
from app.adapters.probes.gc_pause import GcProbe
from app.adapters.probes.process import ProcessProbe
from app.adapters.probes.push import CountingPushSender
from app.adapters.probes.storage import StorageProbe
from app.adapters.push.web_push import PushResult
from app.api.app_factory import create_app
from app.api.load_shedder import LoadShedder
from app.api.traffic_middleware import TrafficWatch
from app.config import AppConfig
from app.domain.ai_prices import cost_usd
from app.domain.alerts import RULES, AlertStatus, AlertTracker, Severity, Signal
from app.domain.metrics import Counter, Gauge, Level, Reading
from app.domain.notice import Notice, NoticeImage
from app.domain.time_series import SERIES
from app.domain.traffic import KEEP_MINUTES, SHED, UNMATCHED, Kind, Seen, Traffic
from app.ports.ops import OpsEvent
from app.services._sync_support import (
    ImageBusyError,
    StreamFetchResult,
    listen_to_fetches,
    stream_validated_url,
)
from app.services.monitor.alert_watch import AlertWatch
from app.services.monitor.crawl_board import CrawlBoard
from app.services.monitor.error_log import HIDDEN, ErrorLog
from app.services.monitor.job_board import JobBoard
from app.services.monitor.lifetimes import Lifetimes
from app.services.monitor.log_tail import UVICORN_SHED, LogTail
from app.services.monitor.state_keeper import StateKeeper
from app.services.traffic_meter import TrafficMeter
from app.services.traffic_report import RANGES, TrafficReport, Window
from app.services.visitor_counter import VisitorCounter
from tests.fixtures import build_sample_notices
from tests.support.pages import write_pages
from tests.support.people import visit

KST = ZoneInfo("Asia/Seoul")
NOTICE = "seed-53853"
AGENT = "SecretBrowser/9.9"
RULE = {rule.name: rule for rule in RULES}


class Clock:
    def __init__(self, text: str) -> None:
        self.at = datetime.fromisoformat(text).replace(tzinfo=KST).timestamp()

    def __call__(self) -> float:
        return self.at

    @property
    def minute(self) -> int:
        return int(self.at // 60)


@pytest.fixture
def clock() -> Clock:
    return Clock("2027-03-02T10:00:58")  # 화요일


@pytest.fixture
def settings(tmp_path: Path) -> dict[str, str]:
    static = write_pages(tmp_path / "static", "list", "notice")
    return {"STATIC_DIR": str(static), "ADMIN_TOKEN": "t"}


@pytest.fixture
def notices() -> list[Notice]:
    return build_sample_notices()


@pytest.fixture
def browser() -> dict[str, object]:
    return {"raise_server_exceptions": False, "headers": {"user-agent": AGENT}}


@pytest.fixture
def repo(db: SqliteManager) -> SqliteTrafficRepository:
    return SqliteTrafficRepository(db)


@pytest.fixture
def ops(db: SqliteManager) -> SqliteOpsRepository:
    return SqliteOpsRepository(db)


def _measured(client: TestClient) -> Traffic:
    return client.app.state.container.traffic_meter.recent(600)


def _meter(repo: SqliteTrafficRepository, clock: Clock) -> TrafficMeter:
    return TrafficMeter(repo, VisitorCounter(), clock=clock)


def _visit(meter: TrafficMeter, who: bytes = b"", ms: float = 4.0, status: int = 200) -> None:
    meter.enter()
    meter.leave()
    meter.note(Seen(Kind.PAGE, "/", status, ms, who=who))


def _run(meter: TrafficMeter, clock: Clock, seconds: float, each: Callable[[], None]) -> None:
    """`seconds`초 동안 5초마다 부르며 시간을 보낸다."""
    end = clock.at + seconds
    while clock.at < end:
        each()
        clock.at = min(clock.at + 5, end)
        meter.step()


# ── 접속 재기 ───────────────────────────────────────────────────────────


def test_requests_are_counted_by_method_template_and_status(client: TestClient) -> None:
    for path in (
        *("/", "/list/", "/list", "/list/?q=비밀검색", f"/n/{NOTICE}", f"/notices/{NOTICE}"),
        *(f"/api/v1/notices/{NOTICE}", "/api/v1/notices/none", "/api/v1/notices?q=비밀검색"),
        *("/api/v1/none/비밀주소", "/wp-login/비밀주소", "/_next/a.js", "/mascot/x.webp"),
        *("/healthz", "/admin/", "/api/v1/admin/overview"),
    ):
        client.get(path)
    client.post("/api/v1/auth/logout")
    seen = _measured(client)
    assert seen.pages == {"/": 1, "/list/": 3, "/notices/{notice_id}": 2}
    assert {name: t.count for name, t in seen.routes.items()} == {
        "GET /": 1,
        "GET /list/": 3,
        "GET /notices/{notice_id}": 2,
        "GET /api/v1/notices/{notice_id}": 2,
        "GET /api/v1/notices": 1,
        "POST /api/v1/auth/logout": 1,
        f"GET {UNMATCHED}": 2,
    }
    assert (seen.requests, seen.files, seen.statuses) == (12, 2, [9, 0, 3, 0])
    assert seen.timings.total == 12 and seen.visitors == 1
    assert seen.routes["GET /api/v1/notices/{notice_id}"].refused == 1
    assert client.app.state.container.traffic_meter.in_flight == 0


def test_a_made_up_method_does_not_grow_the_table(client: TestClient) -> None:
    for i in range(5):
        client.request(f"ZZ{i}", f"/api/v1/notices/{NOTICE}")
    assert set(_measured(client).routes) == {"OTHER /api/v1/notices/{notice_id}"}


def test_too_many_requests_have_their_own_count(client: TestClient) -> None:
    for _ in range(301):
        client.post("/api/v1/auth/logout")
    seen = _measured(client)
    assert (seen.requests, seen.refused) == (301, 1)
    assert SERIES["count_429"](seen) == 1 and SERIES["count_4xx"](seen) == 0


def test_the_database_keeps_no_words_addresses_or_browsers(
    client: TestClient, config: AppConfig, capfd: pytest.CaptureFixture[str]
) -> None:
    secret = "비밀검색어"
    container = client.app.state.container
    profile, token = container.auth_service.quick_start(
        existing_student_id=None, nickname="비밀별명", department="", grade=0, purposes=[]
    )
    client.cookies.set("bimadi_session", token)
    client.get("/", params={"q": secret})
    client.get("/api/v1/notices", params={"q": secret})
    client.get(f"/api/v1/none/{secret}")
    container.cafeteria_service.get_week = lambda week: {}[f"{week} {profile.id} {secret}"]
    client.get("/api/v1/meals", params={"week": "비밀주"})
    container.monitor.close()
    with sqlite3.connect(config.db_path) as conn:
        rows = [
            str(tuple(r))
            for table in ("traffic_minutes", "ops_events", "ops_state")
            for r in conn.execute(f"SELECT * FROM {table}")
        ]
    dump = "\n".join(rows) + capfd.readouterr().out + json.dumps(container.errors.recent())
    assert "GET /api/v1/meals" in dump
    for word in ("비밀주", "testclient", AGENT, profile.id, token, "비밀별명"):
        assert word not in dump and word.encode("unicode_escape").decode() not in dump, word
    assert secret not in "\n".join(rows)


def test_a_request_belongs_to_the_slot_it_ends_in(
    repo: SqliteTrafficRepository, clock: Clock
) -> None:
    meter = _meter(repo, clock)
    meter.enter()
    meter.enter()
    meter.leave()
    meter.note(Seen(Kind.PAGE, "/", 200, 1))
    first = clock.minute
    clock.at += 3
    meter.leave()
    meter.note(Seen(Kind.API, "/api/v1/me", 503, 3000))
    meter.step()
    saved = repo.blocks(first, 1, 5, settled=0)
    assert list(saved) == [first]  # 아직 안 끝난 분은 적지 않는다
    assert (saved[first].requests, saved[first].peak) == (1, 2)
    clock.at += 60
    meter.step()
    second = repo.blocks(first + 1, 1, 1, settled=0)[first + 1]
    assert (second.failed, second.peak) == (1, 1)


def test_quiet_time_is_zero_and_missing_time_is_a_gap(
    repo: SqliteTrafficRepository, clock: Clock
) -> None:
    clock.at = Clock("2027-03-02T10:00:00").at
    meter = _meter(repo, clock)
    _run(meter, clock, 180, lambda: None)
    meter.close()
    clock.at += 5 * 60
    again = _meter(repo, clock)
    _run(again, clock, 60, lambda: _visit(again))
    rps = TrafficReport(repo, again, clock=clock).view(Window.last(900, clock.at))
    points = rps["series"]["rps"]
    assert points[-54:] == [0.0] * 18 + [None] * 30 + [0.2] * 6


def test_a_borrowed_minute_is_shared_among_its_slots(
    repo: SqliteTrafficRepository, clock: Clock
) -> None:
    """다시 켜기 전의 10초 칸은 없다. 1분의 값을 여섯 번 그려도 수가 여섯 배가 되지 않는다."""
    clock.at = Clock("2027-03-02T10:00:00").at
    meter = _meter(repo, clock)
    _run(meter, clock, 60, lambda: _visit(meter))
    meter.close()
    view = TrafficReport(repo, _meter(repo, clock), clock=clock).view(Window.last(900, clock.at))
    assert view["series"]["page_views"][-6:] == [2.0] * 6 and view["total"]["requests"] == 12
    assert view["series"]["rps"][-6:] == [0.2] * 6


def test_a_paused_machine_was_not_up(repo: SqliteTrafficRepository, clock: Clock) -> None:
    clock.at, first = Clock("2027-03-02T10:00:00").at, Clock("2027-03-02T10:00:00").minute
    meter = _meter(repo, clock)
    clock.at += 5
    meter.step()
    clock.at += 3 * 3600  # 노트북을 덮었다
    meter.close()
    assert sum(t.up_seconds for t in repo.blocks(first, 1, 240, settled=0).values()) == 5


def test_restarting_within_a_minute_adds_up(repo: SqliteTrafficRepository, clock: Clock) -> None:
    before = _meter(repo, clock)
    _visit(before, b"a")
    before.close()
    after = _meter(repo, clock)
    _visit(after, ms=40)
    after.absorb(Reading({Counter.AI_OK: 1}, {Gauge.RSS_MB: Level.of(120.0)}))
    after.close()
    after.close()  # 두 번 불러도 다시 더하지 않는다
    saved = repo.blocks(clock.minute, 1, 1, settled=0)[clock.minute]
    assert (saved.requests, saved.visitors, saved.pages) == (2, 1, {"/": 2})
    assert (saved.timings.total, saved.memory_mb) == (2, 120.0)
    assert saved.server.counter(Counter.AI_OK) == 1


def test_an_unwritable_database_loses_nothing(repo: SqliteTrafficRepository, clock: Clock) -> None:
    meter = _meter(repo, clock)
    first = clock.minute
    _visit(meter)
    clock.at += 60
    working = repo.save

    def full_disk(*_: object, **__: object) -> None:
        raise sqlite3.OperationalError("disk is full")

    repo.save = full_disk
    with pytest.raises(sqlite3.OperationalError):
        meter.step()
    _visit(meter)
    repo.save = working
    clock.at += 60
    meter.step()
    assert [t.requests for t in repo.blocks(first, 1, 9, settled=0).values()] == [1, 1]


def test_visitors_are_counted_once_a_day_and_forgotten_at_midnight(
    repo: SqliteTrafficRepository, clock: Clock
) -> None:
    clock.at = Clock("2027-03-02T23:59:50").at
    meter = _meter(repo, clock)
    report = TrafficReport(repo, meter, clock=clock)
    for who in (b"1.2.3.4|a", b"b", b"1.2.3.4|a", b""):
        _visit(meter, who)
    assert report.visitors_today() == 2
    salt, marks = meter._visitors._salt, meter._visitors._seen
    assert b"1.2.3.4" not in b"".join(marks)
    clock.at += 15
    meter.step()  # 아무도 오지 않아도 버린다
    assert not meter._visitors._seen and meter._visitors._salt != salt
    assert report.visitors_today() == 0
    _visit(meter, b"b")
    assert report.visitors_today() == 1


def test_rows_are_deleted_after_fourteen_days(repo: SqliteTrafficRepository, clock: Clock) -> None:
    first = clock.minute
    meter = _meter(repo, clock)
    _visit(meter)
    meter.close()
    clock.at += KEEP_MINUTES * 60
    _visit(meter)
    meter.close()
    assert first in repo.blocks(first, 1, 1, settled=0)
    clock.at += 60
    _visit(meter)
    meter.close()
    assert not repo.blocks(first, 1, 1, settled=0)


def test_every_range_agrees_with_what_was_sent(repo: SqliteTrafficRepository, clock: Clock) -> None:
    """열흘 전, 사흘 전, 두 시간 전, 방금. 기간마다 들어갈 것만 더한다."""
    now = clock.at
    for ago, visits in ((10 * 1440, 100), (3 * 1440, 40), (120, 6), (0, 2)):
        clock.at = now - ago * 60
        meter = _meter(repo, clock)
        for _ in range(visits):
            _visit(meter)
        clock.at += 1
        meter.close()
    clock.at += 10
    report = TrafficReport(repo, meter, clock=clock)
    want = {"15m": 2, "1h": 2, "6h": 8, "24h": 8, "7d": 48, "14d": 148}
    for _ in range(2):  # 두 번째는 들고 있던 묶음으로 답한다
        for name, width in RANGES.items():
            window = Window.last(width, clock.at)
            view = report.view(window)
            assert view["total"]["requests"] == want[name], name
            assert len(view["series"]["rps"]) == window.points <= 180
            drawn = sum(n for b in view["latency"]["counts"] for _, n in b)
            assert drawn == pytest.approx(want[name], abs=0.1)
            assert sum(filter(None, view["series"]["page_views"])) == pytest.approx(
                want[name], abs=0.1
            )
            assert view["routes"][0]["route"] == "GET /"


def test_a_window_stays_inside_the_record_and_under_180_points(clock: Clock) -> None:
    for start, end in ((0, 2**40), (clock.at - 60, clock.at), (clock.at + 9e5, clock.at + 9e6)):
        window = Window.between(int(start), int(end), clock.at)
        assert 1 <= window.points <= 180
        assert window.start >= clock.at - KEEP_MINUTES * 60 - window.step
        assert window.end <= clock.at + window.step
    assert Window.last(900, clock.at).step == 10
    assert Window.between(int(clock.at) - 7200, int(clock.at) - 6300, clock.at).step == 60


def test_a_table_from_the_first_version_is_carried_over(tmp_path: Path, clock: Clock) -> None:
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE traffic_minutes (minute INTEGER PRIMARY KEY, requests INTEGER NOT NULL,"
            " ok INTEGER NOT NULL, moved INTEGER NOT NULL, refused INTEGER NOT NULL,"
            " failed INTEGER NOT NULL, files INTEGER NOT NULL, visitors INTEGER NOT NULL,"
            " peak INTEGER NOT NULL, memory_mb REAL NOT NULL, timings_json TEXT NOT NULL,"
            " routes_json TEXT NOT NULL, pages_json TEXT NOT NULL)"
        )
        old = (clock.minute, 2, 1, 0, 0, 1, 0, 1, 1, 150.0, '{"3":2}')
        conn.execute(
            f"INSERT INTO traffic_minutes VALUES ({','.join('?' * 13)})",
            (*old, '{"/api/v1/me":[2,1,8.0]}', '{"/":1}'),
        )
    repo = SqliteTrafficRepository(SqliteManager(path))
    saved = repo.blocks(clock.minute, 1, 1, settled=0)[clock.minute]
    assert (saved.requests, saved.up_seconds, saved.memory_mb) == (2, 60, 150.0)
    assert saved.routes["/api/v1/me"].failed == 1
    repo.save({clock.minute: Traffic(requests=1)}, forget_before=0)
    # 앞 판으로 되돌려도 읽는다: 주소마다 값이 셋이다
    with sqlite3.connect(path) as conn:
        row = conn.execute("SELECT requests, routes_json FROM traffic_minutes").fetchone()
    assert row[0] == 3 and json.loads(row[1]) == {"/api/v1/me": [2, 1, 8]}


# ── 가용성 ──────────────────────────────────────────────────────────────


def test_down_minutes_and_failing_minutes_spend_the_budget(
    repo: SqliteTrafficRepository, clock: Clock
) -> None:
    start = clock.minute - 100
    good = Traffic(up_seconds=60, requests=200, statuses=[200, 0, 0, 0])
    minutes = {start + i: good for i in range(100)}
    minutes[start + 10] = Traffic(up_seconds=60, requests=50, statuses=[25, 0, 0, 25])  # 절반
    minutes[start + 20] = Traffic(up_seconds=12)  # 켜지다 말았다
    for gone in (30, 31, 32):
        del minutes[start + gone]
    repo.save(minutes, forget_before=0)
    report = TrafficReport(repo, _meter(repo, clock), clock=clock)
    health = report.health(24 * 60)
    assert (health.minutes, health.bad) == (100, 4.5)  # 기록이 시작되기 전은 세지 않는다
    slo = report.slo()
    assert slo["availability_7d"] == pytest.approx(0.955)
    assert slo["budget_left"] == pytest.approx(1 - 4.5 / 50.4)


def test_a_day_that_was_off_from_start_to_end_is_not_perfect(
    repo: SqliteTrafficRepository, clock: Clock
) -> None:
    good = Traffic(up_seconds=60, requests=10, statuses=[10, 0, 0, 0])
    before = clock.minute - 3 * 24 * 60
    repo.save({before + i: good for i in range(60)}, forget_before=0)
    report = TrafficReport(repo, _meter(repo, clock), clock=clock)
    assert report.health(24 * 60).availability == 0  # 사흘째 꺼져 있었다
    back = {clock.minute - 60 + i: good for i in range(60)}
    repo.save(back, forget_before=0)
    assert report.health(24 * 60).availability == pytest.approx(60 / 1440)


def test_a_long_read_rests_as_long_as_it_worked(
    repo: SqliteTrafficRepository, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = clock.minute - 600
    repo.save({first + i: Traffic(up_seconds=60, requests=1) for i in range(600)}, forget_before=0)
    rests: list[float] = []
    ticks = iter(range(10_000))
    module = "app.adapters.db.traffic_repository.time"
    monkeypatch.setattr(f"{module}.perf_counter", lambda: next(ticks) * 0.003)
    monkeypatch.setattr(f"{module}.sleep", rests.append)
    assert len(repo.blocks(first, 60, 10, settled=clock.minute)) == 10
    assert len(rests) >= 4 and all(rest >= REST_AFTER_S for rest in rests)


# ── 넘치는 요청 돌려보내기 ──────────────────────────────────────────────


async def _call(shedder: LoadShedder, path: str, port: int = 3000) -> int:
    sent = []

    async def send(message: dict) -> None:
        sent.append(message)

    scope = {"type": "http", "path": path, "method": "GET", "headers": [], "server": ("", port)}
    await shedder(scope, None, send)
    return sent[0]["status"], dict(sent[0]["headers"])


async def _fine(scope: dict, receive: object, send: Callable) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})


@pytest.mark.parametrize(("in_flight", "connections"), [(3, 0), (0, 6)])
def test_requests_over_the_line_are_turned_away_early(in_flight: int, connections: int) -> None:
    now = SimpleNamespace(in_flight=in_flight, connections=connections)
    shedder = LoadShedder(
        _fine,
        in_flight=lambda: now.in_flight,
        connections=lambda: now.connections,
        admin_port=8090,
        max_in_flight=2,
        max_connections=5,
    )
    status, headers = asyncio.run(_call(shedder, "/api/v1/notices"))
    assert status == 503 and headers[b"retry-after"] == b"2" and headers[b"connection"] == b"close"
    for path in ("/healthz", "/admin/", "/api/v1/admin/overview"):
        assert asyncio.run(_call(shedder, path))[0] == 200, path
    assert asyncio.run(_call(shedder, "/_next/a.js", port=8090))[0] == 200
    now.in_flight = now.connections = 0
    assert asyncio.run(_call(shedder, "/api/v1/notices"))[0] == 200


def test_shed_requests_show_as_errors_but_not_as_fast_ones(client: TestClient) -> None:
    client.get("/")
    container = client.app.state.container
    container.connections.watch(range(601))
    page, data = client.get("/list/"), client.get("/api/v1/notices")
    assert (page.status_code, data.status_code) == (503, 503)
    assert "잠시 뒤 다시 열어 주세요" in page.text and "text/html" in page.headers["content-type"]
    assert data.json()["detail"] and data.headers["retry-after"] == "2"
    for _ in range(5):  # 화면 하나에 딸린 파일은 여럿이다
        assert client.get("/_next/a.js").status_code == 503
    assert client.get("/healthz").status_code == 200
    seen = _measured(client)
    assert (seen.requests, seen.failed, seen.timings.total, seen.files) == (3, 2, 1, 0)
    assert seen.routes[f"GET {SHED}"].count == 2
    assert (SERIES["count_shed"](seen), SERIES["count_5xx"](seen)) == (7, 0)
    assert SERIES["error_share"](seen) == pytest.approx(2 / 3)


def test_what_uvicorn_refuses_is_counted_from_its_log() -> None:
    tail = LogTail(lambda text: text)
    logger = logging.getLogger("test.uvicorn")
    logger.addHandler(tail)
    logger.warning(UVICORN_SHED)
    logger.warning("다른 경고")
    logger.info("보통 말")
    reading = tail.read()
    assert reading.counter(Counter.SHED_BY_UVICORN) == 1
    assert [line["text"] for line in tail.recent()] == ["다른 경고"]
    seen = Traffic(up_seconds=10, requests=9, server=reading)
    assert SERIES["error_share"](seen) == pytest.approx(0.1)


def test_the_dashboard_answers_while_every_thread_is_busy(client: TestClient) -> None:
    """학생의 요청이 스레드풀을 다 쓰고 있어도 관리자 화면은 열려야 한다."""
    from anyio import from_thread, to_thread

    container = client.app.state.container

    async def fill() -> int:
        pool = to_thread.current_default_thread_limiter()
        holders = [object() for _ in range(int(pool.total_tokens))]
        for holder in holders:
            pool.acquire_on_behalf_of_nowait(holder)
        container.dashboard_holders = (pool, holders)
        return len(holders)

    portal = client.portal
    assert portal is not None and isinstance(portal, from_thread.BlockingPortal)
    assert portal.call(fill) == 40
    reply = client.get("/api/v1/admin/overview", headers={"X-Admin-Token": "t"})
    assert reply.status_code == 200 and reply.json()["capacity"]["threads"] == 40

    async def free() -> None:
        pool, holders = container.dashboard_holders
        for holder in holders:
            pool.release_on_behalf_of(holder)

    portal.call(free)


def test_a_long_line_for_school_pictures_is_not_a_failure(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = client.app.state.container
    picture = NoticeImage(id="p1", source_url="https://www.kw.ac.kr/a.png")
    notice = replace(build_sample_notices()[0], images=(picture,))
    container.notice_repo.upsert_many([notice])

    def busy(_url: str) -> tuple[bytes, str]:
        raise ImageBusyError("줄이 길다")

    monkeypatch.setattr(container.sync_service, "fetch_and_cache_image", busy)
    path = f"/api/v1/notices/{notice.id}/images/p1/view"
    assert client.get(path).status_code == 503
    seen = _measured(client)
    assert (seen.requests, seen.failed) == (0, 0)
    assert (SERIES["count_shed"](seen), SERIES["count_5xx"](seen)) == (1, 0)


def test_measuring_that_breaks_neither_leaks_nor_reaches_the_student(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = client.app.state.container
    monkeypatch.setattr(TrafficWatch, "_describe", lambda *_: 1 / 0)
    assert client.get("/").status_code == 200
    container.cafeteria_service.get_week = lambda _week: {}["x"]
    assert client.get("/api/v1/meals").status_code == 500
    assert container.traffic_meter.in_flight == 0
    assert {e["where"] for e in container.errors.recent()} == {"probe:TrafficWatch"}


# ── 재기가 서비스를 막지 않는다 ─────────────────────────────────────────


@pytest.mark.parametrize(
    "broken",
    ["state_keeper.restore", "lifetimes.started", "monitor.step", "event_loop.start"],
)
def test_the_service_opens_even_if_watching_fails(
    config: AppConfig, broken: str, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    app = create_app(replace(config, testing=False))
    container = app.state.container
    owner, name = broken.split(".")
    monkeypatch.setattr(getattr(container, owner), name, lambda: 1 / 0)
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/").status_code == 200
        assert container.monitor_loop._thread.is_alive()
    assert "[monitor]" in capsys.readouterr().out


@pytest.mark.parametrize("broken", ["monitor_loop.stop", "gc_probe.stop", "monitor.close"])
def test_the_stop_is_written_even_if_closing_fails(
    config: AppConfig, broken: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(replace(config, testing=False))
    container = app.state.container
    owner, name = broken.split(".")
    real = getattr(getattr(container, owner), name)
    monkeypatch.setattr(getattr(container, owner), name, lambda: 1 / 0)
    with TestClient(app):
        pass
    real()
    with sqlite3.connect(config.db_path) as conn:
        kinds = [r[0] for r in conn.execute("SELECT kind FROM ops_events ORDER BY id")]
    assert kinds == ["start", "stop"]


def test_the_container_is_built_even_if_the_past_alerts_cannot_be_read(
    config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(SqliteOpsRepository, "events", lambda *_, **__: 1 / 0)
    monkeypatch.setattr(AiProbe, "attach", lambda *_: 1 / 0)
    assert TestClient(create_app(config)).get("/healthz").status_code == 200


def test_alerts_run_while_the_database_cannot_be_written(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = client.app.state.container
    container.connections.watch(range(601))
    client.get("/api/v1/notices")

    def full_disk(*_: object, **__: object) -> None:
        raise sqlite3.OperationalError("disk is full")

    with monkeypatch.context() as broken:
        broken.setattr(container.traffic_meter, "step", full_disk)
        broken.setattr(container.alerts._repo, "add_event", full_disk)
        with pytest.raises(sqlite3.OperationalError):  # 작업 표에는 실패로 남는다
            container.monitor.step()
        assert container.alerts.view()[0]["name"] == "LoadShedding"
        assert container.alerts.view()[0]["status"] == "firing"
        assert container.alerts.log() == []
    container.monitor.step()  # 다시 적을 수 있으면 못 적은 것부터 적는다
    assert [e["kind"] for e in container.alerts.log()] == ["firing"]


# ── 예외와 기록 ─────────────────────────────────────────────────────────


def test_a_crash_is_listed_once_with_its_place_and_count(client: TestClient) -> None:
    def broken(_week: str) -> dict:
        raise ValueError("cannot read 010-1234-5678 stu-0123456789abcdef")

    container = client.app.state.container
    container.cafeteria_service.get_week = broken
    for _ in range(3):
        assert client.get("/api/v1/meals").status_code == 500
    [group] = container.errors.recent()
    assert (group["type"], group["where"], group["count"]) == ("ValueError", "GET /api/v1/meals", 3)
    assert group["message"] == f"cannot read [연락처] {HIDDEN}"
    assert group["stack"][-1].endswith("in broken")
    assert any(f.startswith("app/api/app_factory.py:") for f in group["stack"])
    seen = _measured(client)
    assert (seen.failed, container.traffic_meter.in_flight) == (3, 0)
    assert container.errors.read().counter(Counter.EXCEPTIONS) == 3


def test_a_search_word_is_never_shown_even_when_changed(client: TestClient) -> None:
    container = client.app.state.container

    def broken(week: str) -> dict:
        raise ValueError(week.upper()[::-1])  # 모양이 바뀌면 글자로는 찾아 지울 수 없다

    container.cafeteria_service.get_week = broken
    client.get("/api/v1/meals", params={"week": "secret"})
    assert container.errors.recent()[0]["message"] == HIDDEN


def test_what_was_sent_in_a_body_is_never_shown(client: TestClient) -> None:
    container = client.app.state.container

    def broken(**given: str) -> None:
        raise ValueError(given["detail"])

    container.reports.add = broken
    client.post("/api/v1/reports", json={"detail": "비밀의견"})
    [group] = container.errors.recent()
    assert group["message"] == HIDDEN and group["where"] == "POST /api/v1/reports"


def test_the_error_list_does_not_grow_forever() -> None:
    log = ErrorLog(PiiRedactor().redact)
    for i in range(80):
        log.record(KeyError("x"), f"job:{i}")
    assert len(log.recent()) == 50 and log.recent()[0]["where"] == "job:79"


def test_printed_lines_are_kept_and_still_printed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    root_handlers = logging.getLogger().handlers[:]
    tail = LogTail(PiiRedactor().redact)
    tail.attach()
    try:
        print("[sync] 공지 3건", flush=True)
        print("나눠", end=" ")
        print("쓴 줄 010-1234-5678")
        assert [x["text"] for x in tail.recent()] == ["나눠 쓴 줄 [연락처]", "[sync] 공지 3건"]
        assert "[sync] 공지 3건\n" in capsys.readouterr().out
    finally:
        logging.getLogger().handlers[:] = root_handlers
        logging.getLogger("uvicorn.error").removeHandler(tail)


def test_library_warnings_still_reach_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    root, uvicorn = logging.getLogger(), logging.getLogger("uvicorn.error")
    before, screen = (root.handlers[:], uvicorn.handlers[:]), io.StringIO()
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", screen)
    root.handlers[:] = []
    try:
        tail = LogTail(str)
        tail.attach()
        logging.getLogger("some.library").warning("careful")
        assert screen.getvalue() == "careful\n"
        assert [line["text"] for line in tail.recent()] == ["careful"]
    finally:
        root.handlers[:], uvicorn.handlers[:] = before


# ── 서버를 재는 것 ──────────────────────────────────────────────────────


def _cgroup(tmp_path: Path, files: dict[str, str], mine: str) -> Cgroup:
    for name, text in files.items():
        (tmp_path / "fs" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "fs" / name).write_text(text)
    (tmp_path / "mine").write_text(mine)
    return Cgroup(tmp_path / "fs", tmp_path / "mine")


def test_limits_are_read_from_both_kinds_of_cgroup(tmp_path: Path) -> None:
    v2 = _cgroup(
        tmp_path / "v2",
        {
            "memory.max": str(512 * 1024 * 1024),
            "cpu.max": "50000 100000\n",
            "cpu.stat": "usage_usec 9\nnr_periods 100\nnr_throttled 20\n",
        },
        "0::/\n",
    )
    assert (v2.memory_limit_mb(), v2.cpu_limit_cores()) == (512, 0.5)
    v1 = _cgroup(
        tmp_path / "v1",
        {
            "memory/docker/x/memory.limit_in_bytes": str(256 * 1024 * 1024),
            "cpu/docker/x/cpu.cfs_quota_us": "200000",
            "cpu/docker/x/cpu.cfs_period_us": "100000",
            "cpu/docker/x/cpu.stat": "nr_periods 5\nnr_throttled 1\nthrottled_time 9\n",
        },
        "4:memory:/docker/x\n3:cpu,cpuacct:/docker/x\n",
    )
    assert (v1.memory_limit_mb(), v1.cpu_limit_cores()) == (256, 2.0)
    assert v1.throttle() is not None and v1.throttle().throttled == 1
    free = _cgroup(tmp_path / "free", {"memory.max": "max\n", "cpu.max": "max 100000\n"}, "0::/\n")
    assert (free.memory_limit_mb(), free.cpu_limit_cores(), free.throttle()) == (None, None, None)
    assert ThrottleProbe(Cgroup(tmp_path / "none", tmp_path / "none")).read() == Reading()


def test_throttling_is_the_share_of_new_periods(tmp_path: Path) -> None:
    group = _cgroup(tmp_path, {"cpu.stat": "nr_periods 100\nnr_throttled 20\n"}, "0::/\n")
    probe = ThrottleProbe(group)
    (tmp_path / "fs" / "cpu.stat").write_text("nr_periods 200\nnr_throttled 50\n")
    assert SERIES["cpu_throttled"](Traffic(up_seconds=10, server=probe.read())) == 0.3


def test_the_process_reads_itself(tmp_path: Path) -> None:
    probe = ProcessProbe()
    sum(i * i for i in range(300_000))
    seen = probe.read()
    assert seen.counter(Counter.CPU_SECONDS) > 0
    assert (seen.peak(Gauge.RSS_MB) or 0) > 10 and (seen.peak(Gauge.FDS) or 0) > 2
    (tmp_path / "b.db").write_bytes(b"x" * 2 * 1024 * 1024)
    stored = StorageProbe(tmp_path / "b.db").read()
    assert stored.peak(Gauge.DB_MB) == 2 and stored.peak(Gauge.WAL_MB) == 0
    assert 0 < (stored.mean(Gauge.DISK_FREE) or 0) <= 1


def test_a_blocked_loop_shows_as_lag() -> None:
    async def scene() -> Reading:
        import time

        probe = EventLoopProbe(every_s=0.01)
        probe.start()
        await asyncio.sleep(0.03)
        time.sleep(0.12)  # noqa: ASYNC251 - 일부러 루프를 막는다
        await asyncio.sleep(0.03)
        await probe.stop()
        return probe.read()

    seen = asyncio.run(scene())
    assert (seen.peak(Gauge.LOOP_LAG_MS) or 0) > 80
    assert seen.peak(Gauge.THREADS_BUSY) == 0 and seen.peak(Gauge.THREADS_WAITING) == 0


def test_garbage_collection_pauses_are_added_up() -> None:
    import gc

    probe = GcProbe()
    probe.start()
    try:
        gc.collect()
    finally:
        probe.stop()
    seen = probe.read()
    assert seen.counter(Counter.GC_RUNS) >= 1 and seen.counter(Counter.GC_PAUSE_MS) > 0
    assert probe._on_gc not in gc.callbacks


def test_database_time_and_caches_are_measured(client: TestClient) -> None:
    container = client.app.state.container
    container.monitor._read_probes()
    for _ in range(3):
        client.get("/api/v1/notices")
    container.monitor._read_probes()
    seen = _measured(client)
    assert (SERIES["db_tx_p95"](seen) or 0) > 0 and SERIES["db_lock_p95"](seen) is not None
    assert SERIES["hit_reply"](seen) == pytest.approx(2 / 3)
    assert (SERIES["build_reply"](seen) or 0) > 0


def test_one_broken_probe_does_not_stop_the_others(client: TestClient) -> None:
    container = client.app.state.container

    class Broken:
        def read(self) -> Reading:
            raise OSError("gone")

    container.monitor._probes = [Broken(), *container.monitor._probes]
    container.monitor.step()
    assert _measured(client).memory_mb > 0
    assert container.errors.recent()[0]["where"] == "probe:Broken"


# ── 뒤에서 도는 일, 수집, AI, 알림 보내기 ───────────────────────────────


def test_jobs_remember_streaks_and_survive_a_restart(
    ops: SqliteOpsRepository, clock: Clock
) -> None:
    errors = ErrorLog(str, clock=clock)
    jobs = JobBoard(errors, clock=clock)
    with jobs.run("sync", every_s=30):
        clock.at += 2
    for _ in range(2):
        with pytest.raises(RuntimeError), jobs.run("sync", every_s=30):
            raise RuntimeError("no")
    [job] = jobs.view()
    assert (job["failures"], job["last_error"], job["running"]) == (2, "RuntimeError", False)
    assert job["succeeded_at"] == clock.at and job["next_at"] == clock.at + 30
    assert errors.recent()[0]["where"] == "job:sync" and jobs.worst_streak() == 2
    StateKeeper(ops, {"jobs": jobs}).save()
    again = JobBoard(errors, clock=clock)
    StateKeeper(ops, {"jobs": again}).restore()
    assert again.view()[0]["succeeded_at"] == job["succeeded_at"]
    ops.save_states({"jobs": {"sync": {"unknown": 1}}})
    StateKeeper(ops, {"jobs": JobBoard(errors)}).restore()  # 칸이 바뀐 옛 기록에도 켜진다


def test_a_job_that_no_longer_runs_does_not_alarm_forever(clock: Clock) -> None:
    jobs = JobBoard(ErrorLog(str), clock=clock)
    for _ in range(4):
        with pytest.raises(RuntimeError), jobs.run("renamed-away"):
            raise RuntimeError
    clock.at += 23 * 3600
    assert jobs.worst_streak() == 4
    clock.at += 2 * 3600
    assert jobs.worst_streak() == 0 and jobs.view()[0]["failures"] == 4  # 표에는 남는다


def test_every_answer_from_the_school_is_counted(clock: Clock) -> None:
    board = CrawlBoard(clock=clock)
    guard = SimpleNamespace(
        server_group=lambda _url: "www", validate=lambda url, asset=False: 1 / 0
    )
    listen_to_fetches(board.fetched)
    try:
        with pytest.raises(ZeroDivisionError):
            stream_validated_url(url="x", guard=guard, politeness=None, user_agent="")
    finally:
        listen_to_fetches(None)
    board.fetched("www", "ok")
    clock.at += 60
    board.fetched("www", "http_403")
    seen = board.servers()["www"]
    assert (seen.last_status, seen.requests, seen.failed) == ("403", 2, 1)
    assert board.last_success() == clock.at - 60
    clock.at += 86400
    assert board.servers()["www"].requests == 0  # 오늘 것만 센다


def test_a_request_the_gate_stopped_is_not_a_request(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import _sync_support

    heard = []
    monkeypatch.setattr(_sync_support, "_fetch_listener", lambda *seen: heard.append(seen))
    guard = SimpleNamespace(server_group=lambda url: url)
    for reason in ("interval", "unsafe_url", "ok", "http_429"):
        _sync_support._told(lambda reason=reason, **_: StreamFetchResult("", reason=reason))(
            guard=guard, url="E1"
        )
    assert heard == [("E1", "ok"), ("E1", "http_429")]


def _reply(stop: str = "end_turn", model: str = "claude-sonnet-5-6") -> SimpleNamespace:
    usage = SimpleNamespace(
        input_tokens=1_000_000,
        output_tokens=100_000,
        cache_creation_input_tokens=None,
        cache_read_input_tokens=0,
    )
    return SimpleNamespace(model=model, stop_reason=stop, usage=usage)


def test_ai_calls_tokens_and_cost(ops: SqliteOpsRepository) -> None:
    answers = iter([_reply(), _reply("max_tokens"), TimeoutError()])

    def create(**_: object) -> SimpleNamespace:
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    analyzer = SimpleNamespace(_claude=SimpleNamespace(_client=client))
    probe = AiProbe(now=lambda: datetime(2027, 3, 2, 10, tzinfo=KST))
    probe.attach(analyzer)
    ask = analyzer._claude._client.beta.messages.create
    ask(model="claude-sonnet-5-6")
    ask(model="claude-sonnet-5-6")
    with pytest.raises(TimeoutError):
        ask(model="claude-sonnet-5-6")
    today = probe.by_day()["2027-03-02"]
    assert (today["ok"], today["failed"], today["input"]) == (1, 2, 2_000_000)
    assert today["cost_usd"] == pytest.approx(2 * (2.0 + 1.0))
    assert probe.last_error == "03-02 10:00 TimeoutError"
    assert probe.read().counter(Counter.AI_OUTPUT) == 200_000
    assert probe.read().counter(Counter.AI_OK) == 0
    StateKeeper(ops, {"ai": probe}).save()
    again = AiProbe()
    StateKeeper(ops, {"ai": again}).restore()
    assert again.by_day() == probe.by_day()


def test_an_answer_is_kept_even_if_it_cannot_be_counted(capsys) -> None:
    odd = SimpleNamespace(model="m", stop_reason="end_turn", usage=None)
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **_: odd)))
    analyzer = SimpleNamespace(_claude=SimpleNamespace(_client=client))
    AiProbe().attach(analyzer)
    assert analyzer._claude._client.beta.messages.create(model="m") is odd
    assert "토큰을 세지 못했다" in capsys.readouterr().out


def test_an_unknown_model_has_tokens_but_no_cost() -> None:
    assert cost_usd("other", input=1, output=1) is None
    probe = AiProbe()
    probe.answered("x", _reply(model="other"))
    [day] = probe.by_day().values()
    assert day["input"] == 1_000_000 and day["cost_usd"] is None


def test_push_results_are_counted() -> None:
    results = iter([PushResult.SENT, PushResult.GONE, PushResult.FAILED, PushResult.SENT])
    sender = CountingPushSender(SimpleNamespace(send=lambda *_: next(results), public_key="k"))
    assert [sender.send(None, None) for _ in range(4)][1] is PushResult.GONE
    seen = sender.read()
    counts = [seen.counter(c) for c in (Counter.PUSH_SENT, Counter.PUSH_GONE, Counter.PUSH_FAILED)]
    assert counts == [2, 1, 1] and not sender.read().counters


def test_blocked_servers_come_first(client: TestClient) -> None:
    container = client.app.state.container
    container.crawls.fetched("www", "ok")
    container.crawls.fetched("E2", "http_429")
    container.politeness.record_block("E2", hard=True)
    rows = client.get("/api/v1/admin/overview", headers={"X-Admin-Token": "t"}).json()["crawler"]
    assert rows[0]["server"] == "E2" and rows[0]["last_status"] == "429"
    assert rows[0]["backoff_until"] > datetime.now().timestamp()
    www = next(r for r in rows if r["server"] == "www")
    assert (www["last_status"], www["requests"], www["quota"]) == ("200", 1, 72)


# ── 알림 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.name)
def test_each_rule_waits_fires_and_resolves(rule: object) -> None:
    tracker = AlertTracker([rule], {})
    [state] = tracker.states
    bad = rule.threshold - 0.05 if rule.below else rule.threshold + 1
    good = rule.threshold + 0.05 if rule.below else rule.threshold
    assert tracker.evaluate(0, {rule.signal: good}) == [] and state.status is AlertStatus.OK
    changes = tracker.evaluate(10, {rule.signal: bad})
    if rule.for_s:
        assert changes == [] and state.status is AlertStatus.PENDING
        assert tracker.evaluate(10 + rule.for_s - 1, {rule.signal: bad}) == []
        changes = tracker.evaluate(10 + rule.for_s, {rule.signal: bad})
    assert [(c.name, c.firing) for c in changes] == [(rule.name, True)]
    assert tracker.evaluate(20 + rule.for_s, {rule.signal: bad}) == []  # 한 번만 알린다
    [resolved] = tracker.evaluate(30 + rule.for_s, {rule.signal: good})
    assert not resolved.firing and state.status is AlertStatus.OK
    assert rule.level(bad) is rule.severity and rule.level(None) is AlertStatus.NO_DATA


def test_an_alert_lapses_after_half_an_hour_of_not_knowing() -> None:
    """밤에 요청이 없으면 값을 모른다. 아침까지 울린다고 하지 않는다."""
    rule = RULE["HighLatencyP95"]
    tracker = AlertTracker([rule], {rule.name: 0.0})
    [state] = tracker.states
    assert tracker.evaluate(100, {Signal.P95_MS: None}) == []
    assert tracker.evaluate(100 + 1799, {Signal.P95_MS: None}) == []
    assert state.status is AlertStatus.FIRING
    [lapsed] = tracker.evaluate(100 + 1800, {Signal.P95_MS: None})
    assert not lapsed.firing and state.status is AlertStatus.NO_DATA
    # 그사이 값이 다시 나쁘게 나오면 처음부터 센다
    again = AlertTracker([rule], {rule.name: 0.0})
    again.evaluate(0, {Signal.P95_MS: None})
    again.evaluate(1000, {Signal.P95_MS: 1500.0})
    assert again.evaluate(2700, {Signal.P95_MS: None}) == []


def test_a_short_spike_does_not_fire() -> None:
    rule = RULE["HighLatencyP95"]
    tracker = AlertTracker([rule], {})
    for at, value in ((0, 1500.0), (200, 1500.0), (250, 900.0), (260, 1500.0), (500, 1500.0)):
        assert tracker.evaluate(at, {Signal.P95_MS: value}) == []
    assert rule.level(900.0) is Severity.WARNING


def test_alerts_are_recorded_and_continue_after_a_restart(
    ops: SqliteOpsRepository, clock: Clock
) -> None:
    values: dict[Signal, float | None] = {Signal.SHED: 3.0}
    watch = AlertWatch(ops, lambda: values, clock=clock)
    watch.step()
    assert (watch.view()[0]["name"], watch.view()[0]["status"]) == ("LoadShedding", "firing")
    clock.at += 60
    again = AlertWatch(ops, lambda: values, clock=clock)
    again.step()
    assert [e["kind"] for e in again.log()] == ["firing"]  # 다시 켜져도 또 알리지 않는다
    values[Signal.SHED] = 0.0
    again.step()
    assert [e["kind"] for e in again.log()] == ["resolved", "firing"]


def test_not_knowing_is_not_being_resolved(ops: SqliteOpsRepository, clock: Clock) -> None:
    values: dict[Signal, float | None] = {Signal.SHED: 3.0, Signal.WAL_MB: 90.0}
    unsettled: set[Signal] = set()
    watch = AlertWatch(ops, lambda: values, unsettled=lambda: unsettled, clock=clock)

    def firing() -> set[str]:
        return {a["name"] for a in watch.view() if a["status"] == "firing"}

    watch.step()
    clock.at += 60
    watch.step()
    assert firing() == {"LoadShedding", "LargeWAL"}
    values.update({Signal.SHED: None, Signal.WAL_MB: None})
    watch.step()
    assert firing() == {"LoadShedding", "LargeWAL"}
    values.update({Signal.SHED: 0.0, Signal.WAL_MB: 1.0})
    unsettled.add(Signal.SHED)  # 방금 켰다. 0은 아직 못 센 것일 수 있다
    watch.step()
    assert firing() == {"LoadShedding"}
    unsettled.clear()
    watch.step()
    assert firing() == set()


def test_windowed_signals_settle_five_minutes_after_a_start(
    client: TestClient, clock: Clock
) -> None:
    reader = client.app.state.container.alerts._read.__self__
    reader._clock, reader._began = clock, clock.at
    assert Signal.SHED in reader.unsettled() and Signal.WAL_MB not in reader.unsettled()
    clock.at += 300
    assert not reader.unsettled()


def test_signals_come_from_what_was_measured(client: TestClient) -> None:
    container = client.app.state.container
    read = container.alerts._read
    assert read()[Signal.ERROR_SHARE] is None  # 몇 번 안 왔으면 말하지 않는다
    container.cafeteria_service.get_week = lambda _week: 1 / 0
    for _ in range(25):
        client.get("/api/v1/meals")
    container.logs.emit(logging.makeLogRecord({"msg": UVICORN_SHED, "name": "uvicorn.error"}))
    container.monitor._read_probes()
    seen = read()
    assert seen[Signal.ERROR_SHARE] == 1.0 and seen[Signal.SHED] == 1
    assert 0 < seen[Signal.DISK_FREE] <= 1 and seen[Signal.P95_MS] > 0
    assert seen[Signal.CRAWLER_STALE] is None  # 수집을 끈 서버다


def test_the_crawler_is_only_stale_in_the_daytime(client: TestClient, clock: Clock) -> None:
    reader = client.app.state.container.alerts._read.__self__
    reader._clock, reader._crawling_since = clock, lambda: 0.0
    reader._crawls = CrawlBoard(clock=clock)
    clock.at = Clock("2027-03-02T07:30:00").at
    reader._crawls.fetched("www", "ok")
    assert reader.read()[Signal.CRAWLER_STALE] is None
    clock.at = Clock("2027-03-02T08:30:00").at
    assert reader.read()[Signal.CRAWLER_STALE] is None
    clock.at = Clock("2027-03-02T09:30:00").at
    assert reader.read()[Signal.CRAWLER_STALE] == 30  # 아홉 시부터 센다
    clock.at = Clock("2027-03-02T10:10:00").at
    assert RULE["CrawlerStale"].breaches(reader.read()[Signal.CRAWLER_STALE])


def test_starts_are_told_apart(ops: SqliteOpsRepository, clock: Clock) -> None:
    for kind, build in (
        ("start", "a"),
        ("stop", "a"),
        ("start", "a"),  # 껐다 켰다
        ("start", "a"),  # 끄지 않았는데 다시 켜졌다
        ("stop", "a"),
        ("start", "b"),  # 배포
    ):
        clock.at += 10
        ops.add_event(OpsEvent(clock.at, kind, build))
    lives = Lifetimes(ops, "b", clock=clock)
    assert [m["kind"] for m in lives.marks(0, clock.at)] == ["deploy", "restart", "crash", "deploy"]
    clock.at += 10
    lives.started()
    assert lives.starts_since(clock.at - 3600) == 5
    clock.at += 15 * 86400
    lives.started()
    assert lives.starts_since(0) == 1


def test_the_dashboard_has_every_part(client: TestClient) -> None:
    client.get("/")
    right = {"X-Admin-Token": "t"}
    reply = client.get("/api/v1/admin/overview", params={"range": "15m"}, headers=right)
    seen = reply.json()
    assert set(seen["traffic"]["series"]) == set(SERIES)
    assert len(seen["alerts"]) == len(RULES) and seen["visitors_today"] == 1
    assert seen["ai"]["cap"] == 250 and len(seen["ai"]["days"]) == 7
    now = int(seen["now"])
    zoomed = client.get(
        "/api/v1/admin/overview", params={"from": now - 7200, "to": now - 3600}, headers=right
    ).json()["window"]
    assert zoomed["step"] == 60 and zoomed["end"] <= now - 3600 + 60
    for bad in ({"range": "1y"}, {"from": -1, "to": 5}):
        assert client.get("/api/v1/admin/overview", params=bad, headers=right).status_code == 422


def test_today_starts_at_midnight_in_seoul(client: TestClient) -> None:
    visit(client)
    db, usage = client.app.state.container.db, client.app.state.container.dashboard._usage
    with db.connection() as conn:
        conn.execute("UPDATE students SET created_at='2026-12-28T15:00:00+00:00'")
    assert usage.counts("2026-12-28T15:00:00+00:00")["guests_today"] == 1  # 서울 29일 0시
    assert usage.counts("2026-12-28T15:00:01+00:00")["guests_today"] == 0
    dashboard = client.app.state.container.dashboard
    dashboard._clock = lambda: datetime(2026, 12, 29, 1, 30, tzinfo=KST).timestamp()
    assert dashboard._midnight() == "2026-12-28T15:00:00+00:00"


def test_the_admin_door_is_not_measured(config: AppConfig) -> None:
    app = create_app(replace(config, admin_port=8090))
    with TestClient(app, base_url="http://x:8090") as client:
        client.get("/")
        assert _measured(client).requests == 0
