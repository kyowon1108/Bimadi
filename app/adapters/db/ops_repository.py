"""서버가 켜진 때와 알림의 기록, 다시 켜도 이어 볼 값."""

from __future__ import annotations

import json
from typing import Any

from app.adapters.db.connection import SqliteManager
from app.ports.ops import OpsEvent, OpsRepository


class SqliteOpsRepository(OpsRepository):
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def add_event(self, event: OpsEvent) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT INTO ops_events (at, kind, name, value) VALUES (?, ?, ?, ?)",
                (event.at, event.kind, event.name, event.value),
            )

    def events(self, kinds: tuple[str, ...], *, since: float, limit: int = 200) -> list[OpsEvent]:
        marks = ",".join("?" for _ in kinds)
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT at, kind, name, value FROM ops_events WHERE kind IN ({marks}) AND at>=? "
                "ORDER BY at DESC, id DESC LIMIT ?",
                (*kinds, since, limit),
            ).fetchall()
        return [OpsEvent(**dict(row)) for row in rows]

    def forget_events(self, before: float) -> None:
        with self._db.connection() as conn:
            conn.execute("DELETE FROM ops_events WHERE at<?", (before,))

    def load_state(self, name: str) -> dict[str, Any] | None:
        with self._db.connection() as conn:
            row = conn.execute("SELECT body_json FROM ops_state WHERE name=?", (name,)).fetchone()
        return json.loads(row["body_json"]) if row else None

    def save_states(self, states: dict[str, dict[str, Any]]) -> None:
        with self._db.connection() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO ops_state (name, body_json) VALUES (?, ?)",
                [(name, json.dumps(body, ensure_ascii=False)) for name, body in states.items()],
            )
