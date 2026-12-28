"""조용히 끊긴 게시판을 찾아 운영자에게 알린다. 학교에는 아무것도 더 묻지 않는다."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from app.adapters.crawler.small_boards import SMALL_BOARDS
from app.adapters.db.board_watch_repository import BoardTrouble, SqliteBoardWatchRepository
from app.adapters.db.collection_repository import SqliteCollectionLog
from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.domain.board_quiet import daytime_hours, quiet_days
from app.services.past_backfill import BOARDS

KST = ZoneInfo("Asia/Seoul")
EMPTY_TIMES = 3
UNREAD_HOURS = 6.0
ALL_STALE_S = 3600.0  # 어디도 읽지 못하면 게시판이 아니라 수집이 멈춘 것이다(CrawlerStale)
FULL_ROUND_HOURS = 1.5  # 멈췄다 돌아오면 모든 게시판을 한 번씩 볼 때까지 기다린다
LOOK_EVERY_S = 3600.0
AGAIN_S = 7 * 86400.0
FIRST_HOUR, LAST_HOUR = 9, 22
MOST_LINES = 4


_OUTSIDE = frozenset({"council", "alumni"})
QUIET = "일째 새 글 없음"


class Teller(Protocol):
    def device_count(self) -> int: ...
    def notify(self, title: str, body: str, tag: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class WatchedBoard:
    key: str
    name: str
    server: str


WATCHED = (
    *(WatchedBoard(b.key, b.label, b.server) for b in BOARDS),
    *(WatchedBoard(b.key, b.name, b.server) for b in SMALL_BOARDS),
)


class BoardWatch:
    def __init__(
        self,
        repo: SqliteBoardWatchRepository,
        past: SqlitePastNoticeRepository,
        gates: SqliteCollectionLog,
        teller: Teller,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(KST),
    ) -> None:
        self._repo = repo
        self._past = past
        self._gates = gates
        self._teller = teller
        self._now = now
        self._looked_at = 0.0
        self._back_since: datetime | None = None  # 수집이 다시 돌기 시작한 때
        self._started: datetime | None = None

    def step(self) -> None:
        now = self._now()
        is_day = FIRST_HOUR <= now.hour < LAST_HOUR
        if not is_day or now.timestamp() - self._looked_at < LOOK_EVERY_S:
            return
        self._looked_at = now.timestamp()
        self._repo.start_reading([b.key for b in WATCHED], now.timestamp())
        known = {t.board: t for t in self._repo.troubles()}
        found = self._look(now, known)
        was = {key for key, t in known.items() if t.reason}
        for key in found.keys() ^ was:
            what = found[key].reason if key in found else "복구"
            print(f"[board] {key} {what}", flush=True)
        self._repo.replace(self._tell(found, known, now.timestamp()))

    def view(self) -> list[dict[str, Any]]:
        """관리자 화면에 보일 끊긴 게시판."""
        names = {b.key: b.name for b in WATCHED}
        return [
            {"board": t.board, "name": names[t.board], "reason": t.reason, "since": t.since}
            for t in self._repo.troubles()
            if t.board in names and t.reason
        ]

    def _look(self, now: datetime, known: Mapping[str, BoardTrouble]) -> dict[str, BoardTrouble]:
        state = self._past.progress()
        posted = self._repo.posted_days((now.date() - timedelta(days=400)).isoformat())
        read_at = {b.key: float(_of(state, f"live:{b.key}", "read_at")) for b in WATCHED}
        # 총학생회와 총동문회는 학교 중계를 거치지 않아, 학교가 모두 끊겨도 읽힌다
        school = [read_at[b.key] for b in WATCHED if b.key not in _OUTSIDE]
        # 밤에는 읽지 않으므로 보는 시간만 센다. 아니면 아침마다 멈췄던 것으로 본다
        last_read = datetime.fromtimestamp(max(school), KST)
        is_stopped = daytime_hours(last_read, now) * 3600 > ALL_STALE_S
        if is_stopped:
            self._back_since = None
        elif self._back_since is None:
            self._back_since = now
        self._started = self._started or now
        has_just_started = daytime_hours(self._started, now) < FULL_ROUND_HOURS
        is_settling = is_stopped or daytime_hours(self._back_since or now, now) < FULL_ROUND_HOURS
        refused = {s for s, g in self._gates.gates().items() if g.cooldown_until > now.timestamp()}
        had_posts = self._repo.boards_with_posts()

        def is_empty(key: str) -> bool:
            """글이 있던 게시판이 이어서 비어 왔나."""
            times = int(_of(state, f"live:{key}", "fails"))
            return times >= EMPTY_TIMES and not had_posts.isdisjoint(_sources(key))

        found = {}
        for board in WATCHED:
            reason = ""
            last = datetime.fromtimestamp(read_at[board.key], KST)
            days = {d for name in _sources(board.key) for d in posted.get(name, ())}
            if daytime_hours(last, now) > UNREAD_HOURS:
                # 이미 알린 것은 그대로 둔다
                if has_just_started if board.key in _OUTSIDE else is_settling:
                    reason = known[board.key].reason if board.key in known else ""
                else:
                    blocked = board.server in refused
                    reason = "학교 서버가 막음" if blocked else "읽지 못함"
            elif is_empty(board.key):
                reason = "목록이 비어 옴"
            else:
                silent = quiet_days(days, now.date()) or _still_quiet(board.key, known, days, now)
                reason = f"{silent}{QUIET}" if silent else ""
            if reason:
                was = known.get(board.key)
                since = was.since if was and was.reason else now.timestamp()
                told = was.told_at if was else 0.0
                newest = max(days, default=None)
                last_post = newest.isoformat() if newest else was.last_post if was else ""
                found[board.key] = BoardTrouble(board.key, reason, since, told, last_post)
        return found

    def _tell(
        self, found: Mapping[str, BoardTrouble], known: Mapping[str, BoardTrouble], now: float
    ) -> list[BoardTrouble]:
        """처음 한 번, 이어지면 7일마다, 풀리면 한 번. 여러 곳이면 한 알림에 묶는다."""
        if not self._teller.device_count():  # 잇기 전에 생긴 것은 이은 뒤에 알린다
            return list(found.values())
        names = {b.key: b.name for b in WATCHED}
        due = [t for t in found.values() if now - t.told_at >= AGAIN_S]
        gone = [t for key, t in known.items() if key not in found]
        back = [t for t in gone if t.reason and t.told_at >= t.since and t.board in names]
        left = dict(found)
        if due and self._teller.notify(
            f"게시판 {len(due)}곳 확인",
            _short([f"{names[t.board]}: {t.reason}" for t in due]),
            "operator-boards",
        ):
            left |= {t.board: replace(t, told_at=now) for t in due}
        lines = [names[t.board] for t in back]
        is_heard = not back or self._teller.notify(
            f"게시판 {len(back)}곳 복구", _short(lines), "operator-boards-back"
        )
        for t in gone:
            if t in back and not is_heard:
                left[t.board] = t
            elif now - t.told_at < AGAIN_S:
                # 까닭을 비워 언제 알렸는지만 남긴다. 오락가락해도 7일에 한 번만 알린다
                left[t.board] = replace(t, reason="")
        return list(left.values())


def _still_quiet(
    key: str, known: Mapping[str, BoardTrouble], days: Collection[date], now: datetime
) -> int:
    """새 글이 없다고 알린 게시판은 새 글이 올라와야 풀린다. 1년이 지나 옛글이 빠져도 그대로다."""
    was = known.get(key)
    if was is None or not was.reason.endswith(QUIET) or not was.last_post:
        return 0
    last = max(days, default=date.fromisoformat(was.last_post))
    return 0 if last.isoformat() > was.last_post else (now.date() - last).days


def _of(state: Mapping[str, Mapping[str, object]], row: str, name: str) -> str:
    return str(state.get(row, {}).get(name) or 0)


def _sources(key: str) -> tuple[str, ...]:
    """공지에 적힌 게시판 이름. 학과 게시판은 앞에 `dept-`가 붙는다."""
    return (key, f"dept-{key}")


def _short(lines: list[str]) -> str:
    more = len(lines) - MOST_LINES
    return "\n".join([*lines[:MOST_LINES], *([f"그 밖에 {more}곳"] if more > 0 else [])])
