"""읽어 온 규정 조각. 조각마다 하나만 두고, 다시 읽으면 바꾼다."""

from __future__ import annotations

from app.adapters.db.connection import SqliteManager
from app.domain.school_rules import RuleText


class SqliteRuleRepository:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def all(self) -> dict[str, RuleText]:
        with self._db.connection() as conn:
            rows = conn.execute("SELECT key, title, url, text, checked_on FROM rule_texts")
            return {row["key"]: RuleText(**dict(row)) for row in rows}

    def save(self, item: RuleText) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO rule_texts (key, title, url, text, checked_on) "
                "VALUES (?, ?, ?, ?, ?)",
                (item.key, item.title, item.url, item.text, item.checked_on),
            )

    def remove(self, key: str) -> None:
        with self._db.connection() as conn:
            conn.execute("DELETE FROM rule_texts WHERE key=?", (key,))
