"""게시판이 끊긴 것을 언제 알아채고 언제 알렸는지."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date

from app.adapters.db.connection import SqliteManager


@dataclass(frozen=True, slots=True)
class BoardTrouble:
    board: str
    reason: str
    since: float
    told_at: float = 0.0
    last_post: str = ""  # 이때 마지막으로 올라와 있던 글의 날


class SqliteBoardWatchRepository:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def troubles(self) -> list[BoardTrouble]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT board, reason, since, told_at, last_post FROM board_troubles "
                "ORDER BY since, board"
            )
            return [BoardTrouble(*row) for row in rows]

    def replace(self, troubles: Collection[BoardTrouble]) -> None:
        with self._db.connection() as conn:
            conn.execute("DELETE FROM board_troubles")
            conn.executemany(
                "INSERT INTO board_troubles (board, reason, since, told_at, last_post) "
                "VALUES (?, ?, ?, ?, ?)",
                [(t.board, t.reason, t.since, t.told_at, t.last_post) for t in troubles],
            )

    def start_reading(self, boards: Collection[str], now: float) -> None:
        """한 번도 읽은 적이 없는 게시판은 지금부터 센다."""
        keys = [(f"live:{b}",) for b in boards]
        with self._db.connection() as conn:
            conn.executemany("INSERT OR IGNORE INTO past_progress (board) VALUES (?)", keys)
            conn.executemany(
                "UPDATE past_progress SET read_at=? WHERE board=? AND read_at=0",
                [(now, key) for (key,) in keys],
            )

    def boards_with_posts(self) -> set[str]:
        """글을 한 번이라도 받은 게시판."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT DISTINCT source_board FROM past_notices "
                "UNION SELECT DISTINCT source_board FROM notices WHERE is_sample=0"
            ).fetchall()
        return {str(r[0]) for r in rows}

    def posted_days(self, since: str) -> Mapping[str, set[date]]:
        """게시판(`source_board`)마다 글이 올라온 날."""
        found: dict[str, set[date]] = defaultdict(set)
        with self._db.connection() as conn:
            for board, day in conn.execute(
                "SELECT source_board, substr(posted_at,1,10) FROM past_notices WHERE posted_at>=? "
                "UNION SELECT source_board, substr(posted_at,1,10) FROM notices "
                "WHERE posted_at>=? AND is_sample=0",
                (since, since),
            ):
                try:
                    found[board].add(date.fromisoformat(day))
                except ValueError:  # 게시판에 날짜가 이상하게 적힌 글
                    continue
        return found
