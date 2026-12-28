"""조용히 끊긴 게시판만 운영자에게 알린다. 원래 조용한 곳과 수집이 통째로 멈춘 때는 아니다."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.domain.board_quiet import daytime_hours, quiet_days, quiet_limit
from app.domain.series import PastNotice
from app.services.board_watch import KST, WATCHED, BoardWatch

TODAY = date(2026, 12, 28)
LAW, PSY = "law", "psy"


def _every(gap: int, times: int, last: date) -> set[date]:
    return {last - timedelta(days=gap * i) for i in range(times)}


def test_a_busy_board_gone_silent_is_noticed() -> None:
    posted = _every(5, 60, TODAY - timedelta(days=22))
    assert quiet_limit(posted, TODAY) == 21
    assert quiet_days(posted, TODAY) == 22
    assert quiet_days(posted, TODAY - timedelta(days=1)) == 0


def test_a_board_that_rests_every_vacation_is_left_alone() -> None:
    last = TODAY - timedelta(days=70)
    posted = _every(7, 12, last) | _every(7, 12, last - timedelta(days=77 + 60))
    assert quiet_days(posted, TODAY) == 0  # 지난 방학에 60일 쉬었다
    assert quiet_days(posted, last + timedelta(days=91)) == 91


def test_a_board_with_few_posts_has_no_usual_gap() -> None:
    assert quiet_limit(_every(30, 9, TODAY), TODAY) is None
    assert quiet_limit(set(), TODAY) is None


def test_only_the_hours_we_look_are_counted() -> None:
    evening = datetime(2026, 12, 28, 21, tzinfo=KST)
    assert daytime_hours(evening, datetime(2026, 12, 29, 10, tzinfo=KST)) == 3
    assert daytime_hours(evening, evening + timedelta(hours=1)) == 1


class _Phone:
    def __init__(self) -> None:
        self.devices, self.is_heard = 1, True
        self.sent: list[tuple[str, str]] = []

    def device_count(self) -> int:
        return self.devices

    def notify(self, title: str, body: str, tag: str) -> bool:
        self.sent.append((title, body))
        return self.is_heard


class _Watch:
    def __init__(self, client: TestClient) -> None:
        self.container = client.app.state.container  # type: ignore[attr-defined]
        made: BoardWatch = self.container.board_watch
        self.past, self.watch, self.phone = made._past, made, _Phone()
        made._teller = self.phone

    def read(self, moment: str, *skip: str, **live: int) -> None:
        """`skip`을 뺀 모든 게시판을 읽었다. `live`는 글이 있던 게시판이 비어 온 횟수."""
        at = _at(moment).timestamp()
        self.past.add_all([(key, _past(f"{key}-1", date(2026, 12, 20))) for key in live])
        for board in WATCHED:
            if board.key not in skip:
                fails = live.get(board.key, 0)
                self.past.save_progress(f"live:{board.key}", read_at=at, fails=fails)

    def at(self, moment: str) -> list[tuple[str, str]]:
        """그때 살펴보고, 새로 보낸 알림을 돌려준다."""
        self.watch._now, self.watch._looked_at = lambda: _at(moment), 0.0
        self.phone.sent.clear()
        self.watch.step()
        return list(self.phone.sent)


def _at(moment: str) -> datetime:
    return datetime.fromisoformat(moment).replace(tzinfo=KST)


@pytest.fixture
def board(client: TestClient) -> _Watch:
    return _Watch(client)


def test_nothing_is_said_when_all_is_well_or_never_read(board: _Watch) -> None:
    assert board.at("2026-12-28T10:00") == []
    board.read("2026-12-28T11:00")
    assert board.at("2026-12-28T11:10") == []
    assert board.watch.view() == []


def test_a_board_that_never_had_a_post_is_not_broken(board: _Watch) -> None:
    board.read("2026-12-28T11:00")
    board.past.save_progress(f"live:{LAW}", fails=9)
    assert board.at("2026-12-28T11:05") == []


def test_an_empty_list_is_told_once_then_weekly_then_when_it_is_back(board: _Watch) -> None:
    board.read("2026-12-28T10:00", law=2)
    assert board.at("2026-12-28T10:05") == []
    board.read("2026-12-28T11:00", law=3)
    assert board.at("2026-12-28T11:05") == [("게시판 1곳 확인", "법학부: 목록이 비어 옴")]
    board.read("2026-12-28T13:00", law=7)
    assert board.at("2026-12-28T13:05") == []
    board.read("2027-01-04T13:00", law=99)
    assert board.at("2027-01-04T13:05") == [("게시판 1곳 확인", "법학부: 목록이 비어 옴")]
    board.read("2027-01-04T15:00")
    assert board.at("2027-01-04T15:05") == [("게시판 1곳 복구", "법학부")]
    assert board.at("2027-01-04T17:05") == []


def test_one_board_unread_for_six_daytime_hours(board: _Watch) -> None:
    board.read("2026-12-28T20:00")
    board.at("2026-12-28T20:05")
    board.read("2026-12-29T11:50", LAW)
    assert board.at("2026-12-29T11:55") == []  # 밤은 세지 않아 5시간 55분이다
    board.read("2026-12-29T12:10", LAW)
    assert board.at("2026-12-29T12:15") == [("게시판 1곳 확인", "법학부: 읽지 못함")]


@pytest.mark.parametrize(
    ("rests_until", "why"),
    [("2026-12-28T20:00", "학교 서버가 막음"), ("", "읽지 못함")],
)
def test_a_server_that_refused_us_is_said_so(board: _Watch, rests_until: str, why: str) -> None:
    """거절당해 쉬는 것만 막힌 것이다. 오류가 나서 쉬는 것은 읽지 못한 것이다."""
    server = next(b.server for b in WATCHED if b.key == LAW)
    board.read("2026-12-28T10:00")
    board.at("2026-12-28T10:05")
    board.read("2026-12-28T17:00", LAW)
    soon = _at("2026-12-28T18:00").timestamp()
    board.past.save_progress(f"server:{server}", paused_until=soon)  # 오류로 잠깐 쉰다
    if rests_until:
        with board.container.db.connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO politeness_state (server_key, last_request_ts, "
                "cooldown_until_ts, day_kst, day_count, detail_day_count, consecutive_blocks) "
                "VALUES (?, 0, ?, '2026-12-28', 0, 0, 1)",
                (server, _at(rests_until).timestamp()),
            )
    assert board.at("2026-12-28T17:05") == [("게시판 1곳 확인", f"법학부: {why}")]


def test_collection_stopped_altogether_is_another_alert(board: _Watch) -> None:
    """학교가 모두 끊겨도 중계를 거치지 않는 총학생회는 읽힌다."""
    board.read("2026-12-28T08:30")
    board.at("2026-12-28T09:00")
    outside = _at("2026-12-28T17:55").timestamp()
    for key in ("council", "alumni"):
        board.past.save_progress(f"live:{key}", read_at=outside)
    assert board.at("2026-12-28T18:00") == []


def test_it_waits_a_full_round_after_coming_back(board: _Watch) -> None:
    """낮 동안 꺼졌다 켜지면 아직 차례가 오지 않은 게시판이 많다."""
    board.read("2026-12-28T09:00")
    board.at("2026-12-28T09:05")
    board.at("2026-12-28T12:00")
    others = {b.key for b in WATCHED} - {LAW, "council", "alumni"}
    board.read("2026-12-28T17:00", *others)
    assert board.at("2026-12-28T17:05") == []
    board.read("2026-12-28T18:00", *others)
    assert board.at("2026-12-28T18:06") == []
    board.read("2026-12-28T19:00", PSY)
    [(title, _)] = board.at("2026-12-28T19:05")
    assert title == "게시판 1곳 확인"


def test_an_alert_that_did_not_arrive_is_sent_again(board: _Watch) -> None:
    board.phone.is_heard = False
    board.read("2026-12-28T10:00", law=3)
    assert len(board.at("2026-12-28T10:05")) == 1
    board.phone.is_heard = True
    assert len(board.at("2026-12-28T11:06")) == 1
    assert board.at("2026-12-28T12:07") == []


def test_a_board_that_comes_and_goes_rings_once_a_week(board: _Watch) -> None:
    sent = []
    for hour in range(9, 22):
        board.read(f"2026-12-28T{hour:02}:00", **({"law": 3} if hour % 2 else {}))
        sent += [title for title, _ in board.at(f"2026-12-28T{hour:02}:05")]
    assert sent == ["게시판 1곳 확인", "게시판 1곳 복구"]


def test_a_dead_board_does_not_recover_by_itself(board: _Watch) -> None:
    """옛글이 1년 밖으로 밀려나 평소 간격을 알 수 없게 되어도 풀린 것이 아니다."""
    posts = sorted(_every(5, 40, date(2026, 6, 1)))
    board.past.add_all((f"dept-{LAW}", _past(f"o{i}", day)) for i, day in enumerate(posts))
    board.read("2026-12-28T10:00")
    assert board.at("2026-12-28T10:05") == [("게시판 1곳 확인", "법학부: 210일째 새 글 없음")]
    board.read("2027-05-20T10:00")
    [(title, _)] = board.at("2027-05-20T10:05")
    assert title == "게시판 1곳 확인"
    board.past.add_all([(f"dept-{LAW}", _past("new", date(2027, 5, 21)))])
    board.read("2027-05-22T10:00")
    assert board.at("2027-05-22T10:05") == [("게시판 1곳 복구", "법학부")]


def test_silent_boards_are_bundled(board: _Watch) -> None:
    keys = [b.key for b in WATCHED if b.server == "E1"][:6]
    rows = [
        (f"dept-{key}", _past(f"{key}{i}", day))
        for key in keys
        for i, day in enumerate(sorted(_every(4, 40, TODAY - timedelta(days=30))))
    ]
    board.past.add_all(rows)
    board.read("2026-12-28T10:00")
    [(title, body)] = board.at("2026-12-28T10:05")
    assert title == "게시판 6곳 확인"
    assert body.count("30일째 새 글 없음") == 4
    assert body.endswith("그 밖에 2곳")
    assert len(board.watch.view()) == 6


def test_it_waits_for_the_phone_and_the_morning(board: _Watch) -> None:
    board.read("2026-12-28T20:00", law=3)
    board.phone.devices = 0
    assert board.at("2026-12-28T20:05") == []
    board.phone.devices = 1
    assert board.at("2026-12-28T23:30") == board.at("2026-12-29T08:30") == []
    board.read("2026-12-29T09:00", law=5)
    assert len(board.at("2026-12-29T09:05")) == 1


def _past(uid: str, day: date) -> PastNotice:
    url = f"https://x.kw.ac.kr/{uid}"
    return PastNotice(uid, f"안내 {uid}", "법학부", url, day.isoformat(), f"안내{uid}")


def test_late_posts_that_arrive_after_a_fix_are_a_recovery(board: _Watch) -> None:
    """읽는 코드를 고치자 밀린 글이 들어왔다. 알아챈 날보다 앞선 날짜여도 새 글이다."""
    posts = sorted(_every(4, 40, TODAY - timedelta(days=22)))
    board.past.add_all((f"dept-{LAW}", _past(f"p{i}", day)) for i, day in enumerate(posts))
    board.read("2026-12-28T10:00")
    assert board.at("2026-12-28T10:05") == [("게시판 1곳 확인", "법학부: 22일째 새 글 없음")]
    board.past.add_all([(f"dept-{LAW}", _past("late", date(2026, 12, 27)))])
    board.read("2026-12-28T12:00")
    assert board.at("2026-12-28T12:05") == [("게시판 1곳 복구", "법학부")]


def test_boards_outside_the_school_also_wait_after_a_start(board: _Watch) -> None:
    board.read("2026-12-28T09:00")
    assert board.at("2026-12-28T17:00") == []


def test_the_quiet_night_is_not_a_stopped_collector(board: _Watch) -> None:
    """밤에 읽지 않은 것을 멈춘 것으로 보면 아침마다 새 알림이 세 시간 밀린다."""
    board.read("2026-12-28T20:00")
    board.at("2026-12-28T20:05")
    board.read("2026-12-28T22:10")
    assert board.at("2026-12-29T09:00") == []
    assert board.watch._back_since == _at("2026-12-28T20:05")
