"""학교로 가는 요청만 중계로 보내고, 중계의 고장을 학교의 거절로 세지 않는다."""

from __future__ import annotations

import ssl

import httpx
import pytest

from app.adapters.crawler.politeness_gate import ServerPolitenessGate
from app.adapters.crawler.school_relay import RelayDown, SchoolRelay, _RelayTransport
from app.adapters.crawler.url_guard import BOARD_SPECS, SERVER_GROUP_OF_HOST, AllowlistedUrlGuard
from app.adapters.db.connection import SqliteManager
from app.services import _sync_support
from app.services._sync_support import send_through, stream_validated_url
from app.services.past_backfill import BOARDS

RELAY = SchoolRelay("https://192.0.2.1:8443", "secret-token", ssl.create_default_context())


def _transport(answer, seen: list[httpx.Request]) -> _RelayTransport:
    def through(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)

    direct = httpx.MockTransport(lambda _request: httpx.Response(200, text="direct"))
    return _RelayTransport(RELAY, through=httpx.MockTransport(through), direct=direct)


def test_only_school_pages_go_through() -> None:
    seen: list[httpx.Request] = []
    ok = _transport(lambda _r: httpx.Response(200, headers={"X-Relay": "ok"}, text="school"), seen)
    with httpx.Client(transport=ok, headers={"User-Agent": "bimadi"}) as client:
        assert client.get("https://ei.kw.ac.kr/a?b=1&c=가").text == "school"
        assert client.get("https://static.wixstatic.com/a.png").text == "direct"
        assert client.get("https://kw.ac.kr.example.com/").text == "direct"
    assert len(seen) == 1
    assert seen[0].headers["x-target"].startswith("https://ei.kw.ac.kr/a?b=1&c=%EA")
    assert seen[0].headers["user-agent"] == "bimadi"
    assert "cookie" not in seen[0].headers


@pytest.mark.parametrize(
    ("answer", "raised"),
    [
        (httpx.Response(503, headers={"X-Relay": "too-many"}), RelayDown),
        (httpx.Response(200, text="다른 서버의 화면"), RelayDown),
        (httpx.Response(504, headers={"X-Relay": "school-unreachable"}), httpx.ConnectError),
    ],
)
def test_it_tells_the_relay_apart_from_the_school(answer, raised) -> None:
    with (
        httpx.Client(transport=_transport(lambda _r: answer, [])) as client,
        pytest.raises(raised),
    ):
        client.get("https://ei.kw.ac.kr/")


def _ask(tmp_path, answer) -> tuple[str, int]:
    gate = ServerPolitenessGate(SqliteManager(tmp_path / "a.db"))
    gate._db.initialize()
    try:
        send_through(lambda: _transport(answer, []))
        reason = stream_validated_url(
            url="https://ei.kw.ac.kr/community/notice.php",
            guard=AllowlistedUrlGuard(),
            politeness=gate,
            user_agent="bimadi",
        ).reason
    finally:
        send_through(None)
    with gate._db.connection() as conn:
        row = conn.execute("SELECT consecutive_blocks FROM politeness_state").fetchone()
    return reason, row[0]


def test_a_broken_relay_does_not_make_the_school_server_rest(tmp_path) -> None:
    down = httpx.Response(503, headers={"X-Relay": "too-many"})
    assert _ask(tmp_path, lambda _r: down) == ("relay", 0)


def test_a_refusal_by_the_school_still_makes_it_rest(tmp_path) -> None:
    refused = httpx.Response(403, headers={"X-Relay": "ok"})
    assert _ask(tmp_path, lambda _r: refused) == ("http_403", 1)


def test_a_half_filled_setting_stops_instead_of_going_direct() -> None:
    assert SchoolRelay.from_settings("", "", "") is None
    with pytest.raises(ValueError, match="함께"):
        SchoolRelay.from_settings("https://192.0.2.1", "", "")


def test_the_token_is_not_printed() -> None:
    assert "secret-token" not in repr(RELAY)


def test_refusals_at_the_old_address_are_forgotten_once(tmp_path) -> None:
    clock = [1_800_000_000.0]
    gate = ServerPolitenessGate(SqliteManager(tmp_path / "a.db"), time_fn=lambda: clock[0])
    gate._db.initialize()
    gate.record_block("E1", hard=True)
    clock[0] += 60
    assert gate.leave_from("https://192.0.2.1:8443") is True
    assert gate.try_acquire("E1") == (True, "ok")
    gate.record_block("E1", hard=True)
    clock[0] += 60
    assert gate.leave_from("https://192.0.2.1:8443") is False
    assert gate.try_acquire("E1")[0] is False


def test_boards_on_one_machine_share_one_minute() -> None:
    """같은 서버를 둘로 나눠 세면 1분에 두 번 묻게 된다. 두 표가 서로 달라져도 그렇다."""
    group = {b.host: b.server for b in BOARDS}
    assert {group[f"{k}.kw.ac.kr"] for k in ("oia", "biz", "chss", "aicon", "huss")} == {"E3"}
    assert {group[f"{k}.kw.ac.kr"] for k in ("ei", "law", "grad", "kwiie")} == {"E1"}
    assert {group[f"{k}.kw.ac.kr"] for k in ("korean", "psy", "dnaci")} == {"E2"}
    for host, server in group.items():
        assert SERVER_GROUP_OF_HOST[host] == server, host
    assert len(BOARD_SPECS) > 30
    assert _sync_support._transport is None


def test_each_server_is_noted_once_for_asking_only_what_changed(tmp_path, capsys) -> None:
    _sync_support._noted.clear()
    headers = {"X-Relay": "ok", "Last-Modified": "x"}
    for _ in range(2):
        _ask(tmp_path, lambda _r: httpx.Response(200, headers=headers, text="글"))
    told = [line for line in capsys.readouterr().out.splitlines() if line.startswith("[fetch]")]
    assert len(told) == 1 and told[0].endswith("글: Last-Modified")
