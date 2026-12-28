"""낮 동안 빠진 것을 채운다. 게시판마다 첫 쪽을 고르게 보고, 원문을 못 읽은 공지를 마저 읽는다.

첫 쪽을 보는 시간과 주기는 `domain/board_quiet.py`에 있다. 같은 서버에는 1분에
한 번만 묻는다. 어디까지 봤는지는 DB에 남아 다시 켜도 이어진다.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.adapters.ai.redactor import PiiRedactor
from app.adapters.crawler.board_parsers import CampusPortalParser, RawNoticeListItem, week_monday
from app.adapters.crawler.politeness_gate import CatchUpGate, ServerPolitenessGate
from app.adapters.crawler.small_boards import (
    SMALL_BOARDS,
    SmallBoard,
    has_posts,
    parse_small_board,
)
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.domain.board_quiet import (
    CLOSES,
    EVENING,
    EVENING_EVERY_S,
    LIST_EVERY_S,
    MAIN_EVERY_S,
    OPENS,
)
from app.domain.campus import DailyCafeteriaMenu
from app.domain.series import PastNotice, series_key
from app.ports.repositories import CampusInfoRepository
from app.services._sync_support import StreamFetchResult, decode_html_bytes, stream_validated_url
from app.services.past_backfill import BOARDS, Board, PastNoticeBackfill
from app.services.sync_service import USER_AGENT, CampusSyncService

KST = ZoneInfo("Asia/Seoul")
RECENT_DAYS = 45  # 이보다 오래된 글은 지난 공지로만 둔다
MEALS_EVERY_S = 12 * 3600.0
RETRY_MEALS_S = 3600.0
MEALS_URL = "https://www.kw.ac.kr/ko/life/facility11.jsp"
PROMOTE_EVERY_S = 3600.0
TALLY_EVERY_S = 1800.0
_redactor = PiiRedactor()


class CatchUpService:
    def __init__(
        self,
        sync: CampusSyncService,
        past: SqlitePastNoticeRepository,
        backfill: PastNoticeBackfill,
        guard: AllowlistedUrlGuard,
        gate: ServerPolitenessGate,
        campus: CampusInfoRepository,
        *,
        fetch: Callable[[str], StreamFetchResult] | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._sync = sync
        self._past = past
        self._backfill = backfill
        self._guard = guard
        self._gate = gate
        self._fetch = fetch or self._download
        self._now = now
        self._promoted_at = 0.0
        self._looks: Counter[str] = Counter()
        self._tallied_at = now()
        self._campus = campus
        self._portal = CampusPortalParser()

    def _since(self) -> str:
        today = datetime.fromtimestamp(self._now(), KST).date()
        return (today - timedelta(days=RECENT_DAYS)).isoformat()

    def step(self) -> None:
        """30초마다 한 번. 목록을 먼저 보고 남는 자리로 원문과 다시 보기를 읽는다."""
        hour = datetime.fromtimestamp(self._now(), KST).hour
        if self._now() - self._promoted_at >= PROMOTE_EVERY_S:
            self._promoted_at = self._now()
            self.promote_recent()
        self._looks.update(self.look_at_boards())
        if hour >= 7:
            self.look_at_meals()
        self._tally()
        self._sync.read_waiting(since=self._since(), skip_look_again=self.servers_due_for_list())

    def _tally(self) -> None:
        """정한 주기대로 보고 있는지 기록에 남긴다. 밀리면 여기서 횟수가 준다."""
        if self._now() - self._tallied_at < TALLY_EVERY_S:
            return
        minutes = round((self._now() - self._tallied_at) / 60)
        main = {b.key for b in BOARDS if b.server == "www"}
        others = [b.key for b in (*BOARDS, *SMALL_BOARDS) if b.key not in main]
        seen = sum(self._looks[key] > 0 for key in others)
        looks = ", ".join(f"{key} {self._looks[key]}번" for key in sorted(main))
        print(f"[board] {minutes}분 동안 {looks}, 학과와 부서 {seen}/{len(others)}곳", flush=True)
        self._looks.clear()
        self._tallied_at = self._now()

    def look_at_meals(self) -> bool:
        """식단표를 반나절에 한 번 본다. 받은 주는 지우지 않아 지난 주도 넘겨 볼 수 있다."""
        due = float(self._past.progress().get("live:meals", {}).get("paused_until") or 0)
        if due > self._now() or not self._gate.try_acquire_past("www", CatchUpGate.PAGE_GAP_S):
            return False
        self._past.save_progress("live:meals", paused_until=self._now() + MEALS_EVERY_S)
        res = self._fetch(MEALS_URL)
        if res.status != "ok":
            if res.reason in {"http_403", "http_429"}:
                self._gate.record_block("www", hard=True)
            self._past.save_progress("live:meals", paused_until=self._now() + RETRY_MEALS_S)
            return False
        days, _note = self._portal.parse_cafeteria(decode_html_bytes(res.content, res.content_type))
        if any(d.corners for d in days):
            self._campus.replace_meals(week_monday(days[0].date), days)
        if self._waiting_for_this_week(days):
            self._past.save_progress("live:meals", paused_until=self._now() + RETRY_MEALS_S)
        return True

    def _waiting_for_this_week(self, days: Sequence[DailyCafeteriaMenu]) -> bool:
        """월, 화요일에 이번 주 식단이 아직 안 올라왔다."""
        today = datetime.fromtimestamp(self._now(), KST).date()
        served = [d.date for d in days if d.corners]
        this_monday = (today - timedelta(days=today.weekday())).isoformat()
        return today.weekday() < 2 and (not served or max(served) < this_monday)

    def promote_recent(self) -> int:
        """지난 공지로만 쌓인 최근 글을 새 공지로 올린다."""
        items = []
        for source_board, n in self._past.posted_since(self._since()):
            is_aicon = source_board == "dept-aicon"
            items.append(
                RawNoticeListItem(
                    notice_id=n.id,
                    source_board="aicon" if is_aicon else source_board,
                    board_label=n.category or n.department,
                    department=n.department,
                    college="인공지능융합대학" if is_aicon else "",
                    title=n.title,
                    source_url=n.source_url,
                    posted_at=n.posted_at,
                    updated_at=n.posted_at,
                    category_hint=n.category,
                )
            )
        return self._sync.save_listed(items)

    def _list_interval(self, now: float) -> tuple[float, float] | None:
        """목록을 볼 시간이면 (본부 주기, 다른 게시판 주기). 아니면 None."""
        hour = datetime.fromtimestamp(now, KST).hour
        if not OPENS <= hour < CLOSES:
            return None
        if hour >= EVENING:
            return EVENING_EVERY_S, EVENING_EVERY_S
        return MAIN_EVERY_S, LIST_EVERY_S

    @staticmethod
    def _due_at(
        state: Mapping[str, Mapping[str, object]], key: str, every: float, now: float
    ) -> float:
        """주기를 줄이기 전에 적어 둔 먼 시각은 따르지 않는다."""
        until = float(state.get(f"live:{key}", {}).get("paused_until") or 0)
        return until if until <= now + every else 0.0

    def servers_due_for_list(self) -> set[str]:
        """지금 첫 쪽 목록을 볼 때가 된 서버. 이 서버에서는 다시 보기를 미룬다."""
        now = self._now()
        intervals = self._list_interval(now)
        if intervals is None:
            return set()
        main_every, list_every = intervals
        state = self._past.progress()
        due: set[str] = set()
        for board in BOARDS:
            every = main_every if board.server == "www" else list_every
            if self._due_at(state, board.key, every, now) <= now:
                due.add(board.server)
        for small in SMALL_BOARDS:
            if self._due_at(state, small.key, list_every, now) <= now:
                due.add(small.server)
        return due

    def look_at_boards(self) -> list[str]:
        """서버마다 가장 오래 안 본 게시판 하나의 첫 쪽을 본다."""
        now = self._now()
        intervals = self._list_interval(now)
        if intervals is None:
            return []
        main_every, list_every = intervals
        state = self._past.progress()

        seen = []
        for server in dict.fromkeys(b.server for b in BOARDS):
            every = main_every if server == "www" else list_every
            boards = [
                b
                for b in BOARDS
                if b.server == server and self._due_at(state, b.key, every, now) <= now
            ]
            if not boards:
                continue
            board: Board = min(
                boards, key=lambda b, every=every: self._due_at(state, b.key, every, now)
            )
            items = self._backfill.read_first_page(board)
            if items is None:
                continue
            self._past.save_progress(f"live:{board.key}", paused_until=now + every)
            self._save_recent(items)
            seen.append(board.key)
        for small in SMALL_BOARDS:
            if self._due_at(state, small.key, list_every, now) <= now and self._look_at_small(
                small
            ):
                self._past.save_progress(f"live:{small.key}", paused_until=now + list_every)
                seen.append(small.key)
        return seen

    def _look_at_small(self, board: SmallBoard) -> bool:
        if not self._gate.try_acquire_past(board.server, CatchUpGate.PAGE_GAP_S):
            return False
        res = self._fetch(board.url)
        if res.status == "ok":
            html = decode_html_bytes(res.content, res.content_type)
            items = parse_small_board(board, html)
            found = bool(items) or has_posts(board, html)
            self._backfill.note_empty_list(board.key, found, self._past.progress())
            self._save_recent(items)
            self._past.add_all(
                (
                    i.source_board,
                    PastNotice(
                        i.notice_id,
                        _redactor.redact(i.title),
                        i.department,
                        i.source_url,
                        i.posted_at,
                        series_key(_redactor.redact(i.title)),
                    ),
                )
                for i in items
            )
        elif res.reason in {"http_403", "http_429"}:
            self._gate.record_block(board.server, hard=True)
        return True

    def _save_recent(self, items: list[RawNoticeListItem]) -> None:
        since = self._since()
        # 본부 공지는 여기서만 목록을 본다. 상단에 고정된 옛 글이 고쳐진 것도 알아야 한다
        kept = [i for i in items if i.source_board == "kw-notice" or i.posted_at[:10] >= since]
        self._sync.save_listed(kept, fresh=True)

    def _download(self, url: str) -> StreamFetchResult:
        return stream_validated_url(
            url=url, guard=self._guard, politeness=None, user_agent=USER_AGENT
        )
