"""학교 서버마다 예절 문(politeness_gate.py)이 남긴 기록을 읽기만 한다."""

from __future__ import annotations

from dataclasses import dataclass

from app.adapters.db.connection import SqliteManager
from app.adapters.db.daily_counter import SqliteDailyCounter


@dataclass(frozen=True, slots=True)
class GateState:
    cooldown_until: float
    blocks: int
    day: str
    used: int


class SqliteCollectionLog:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db
        SqliteDailyCounter(db)  # 새 글이 쓴 횟수를 적는 표를 만든다

    def gates(self) -> dict[str, GateState]:
        """`used`는 그날 센 횟수에 새 글을 읽느라 물은 수를 더한 것이다."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT server_key, cooldown_until_ts, consecutive_blocks, day_kst, "
                "day_count + COALESCE((SELECT used FROM daily_counters "
                "WHERE name='new:' || server_key AND day=day_kst), 0) "
                "FROM politeness_state"
            )
            return {row[0]: GateState(float(row[1]), row[2], row[3], row[4]) for row in rows}
