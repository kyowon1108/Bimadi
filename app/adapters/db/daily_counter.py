"""하루 단위로 세는 값. 서버를 다시 띄워도 이어서 센다."""

from __future__ import annotations

from app.adapters.db.connection import SqliteManager


class SqliteDailyCounter:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db
        with self._db.connection() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS daily_counters ("
                "name TEXT NOT NULL, day TEXT NOT NULL, used INTEGER NOT NULL, "
                "PRIMARY KEY (name, day))"
            )

    def take(self, name: str, day: str, cap: int) -> bool:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO daily_counters (name, day, used) VALUES (?, ?, 0)",
                (name, day),
            )
            changed = conn.execute(
                "UPDATE daily_counters SET used = used + 1 WHERE name=? AND day=? AND used < ?",
                (name, day, cap),
            ).rowcount
            conn.execute("DELETE FROM daily_counters WHERE day < date(?, '-7 day')", (day,))
        return changed == 1

    def used(self, name: str, day: str) -> int:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT used FROM daily_counters WHERE name=? AND day=?", (name, day)
            ).fetchone()
        return int(row["used"]) if row else 0

    def by_day(self, name: str) -> dict[str, int]:
        """남아 있는 날마다 센 값. 여드레 전 것부터는 지워져 없다."""
        with self._db.connection() as conn:
            rows = conn.execute("SELECT day, used FROM daily_counters WHERE name=?", (name,))
            return {row["day"]: int(row["used"]) for row in rows}
