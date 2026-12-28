"""학교 서버마다 수집이 되고 있는지. 막힌 곳이 맨 위에 온다."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.adapters.crawler.politeness_gate import DEFAULT_DAILY_CAPS
from app.adapters.crawler.small_boards import SMALL_BOARDS
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.adapters.db.backlog_repository import SqliteBacklog
from app.adapters.db.collection_repository import SqliteCollectionLog
from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.services.monitor.crawl_board import CrawlBoard, CrawledServer
from app.services.past_backfill import BOARDS

KST = ZoneInfo("Asia/Seoul")
OTHER_CAP = 24  # politeness_gate.py가 표에 없는 서버에 쓰는 값


class CrawlStatus:
    def __init__(
        self,
        crawls: CrawlBoard,
        log: SqliteCollectionLog,
        past: SqlitePastNoticeRepository,
        backlog: SqliteBacklog,
        guard: AllowlistedUrlGuard,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._crawls = crawls
        self._log = log
        self._past = past
        self._backlog = backlog
        self._guard = guard
        self._clock = clock

    def view(self) -> list[dict[str, Any]]:
        now = self._clock()
        today = datetime.fromtimestamp(now, KST).date()
        gates, progress = self._log.gates(), self._past.progress()
        crawled, boards = self._crawls.servers(), _boards_by_server()
        yesterday = (today - timedelta(days=1)).isoformat()
        posted = Counter(map(self._guard.server_group, self._backlog.posted_since(yesterday)))
        rows = []
        for key in dict.fromkeys([*boards, *crawled]):
            seen, gate = crawled.get(key, CrawledServer()), gates.get(key)
            pause = progress.get(f"server:{key}", {}).get("paused_until") or 0
            until = max(gate.cooldown_until if gate else 0.0, float(str(pause)))
            labels = boards.get(key, [])
            rows.append(
                {
                    "server": key,
                    "host": labels[0] if labels else key,
                    "boards": len(labels),
                    "last_success": seen.succeeded_at,
                    "last_status": seen.last_status,
                    "last_request": seen.asked_at,
                    "backoff_until": until if until > now else None,
                    "blocks": gate.blocks if gate else 0,
                    "requests": seen.requests,
                    "failed": seen.failed,
                    "quota_used": gate.used if gate and gate.day == today.isoformat() else 0,
                    "quota": DEFAULT_DAILY_CAPS.get(key, OTHER_CAP),
                    "new_notices": posted.get(key, 0),
                }
            )
        return sorted(rows, key=lambda r: (r["backoff_until"] is None, -r["blocks"]))


def _boards_by_server() -> dict[str, list[str]]:
    """서버 → 그 서버에 있는 게시판의 주소."""
    found: dict[str, list[str]] = {}
    for board in BOARDS:
        found.setdefault(board.server, []).append(board.host)
    for small in SMALL_BOARDS:
        found.setdefault(small.server, []).append(small.url.split("/")[2])
    return found
