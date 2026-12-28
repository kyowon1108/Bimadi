"""받아 온 질문 자료 한 벌과, 답이 인용한 규정의 지금 판 번호."""

from __future__ import annotations

from app.adapters.db.connection import SqliteManager


class SqliteQuestionRepository:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def version(self) -> int:
        with self._db.connection() as conn:
            row = conn.execute("SELECT max(version) FROM question_files").fetchone()
            return int(row[0] or 0)

    def files(self) -> dict[str, bytes]:
        with self._db.connection() as conn:
            return {r["name"]: r["body"] for r in conn.execute("SELECT * FROM question_files")}

    def replace(self, version: int, files: dict[str, bytes]) -> None:
        with self._db.connection() as conn:
            conn.execute("DELETE FROM question_files")
            conn.executemany(
                "INSERT INTO question_files (name, version, body) VALUES (?, ?, ?)",
                [(name, version, body) for name, body in files.items()],
            )

    def editions(self) -> dict[int, tuple[int, str]]:
        """`{규정 번호: (판 번호, 확인한 날)}`."""
        with self._db.connection() as conn:
            rows = conn.execute("SELECT seq, edition, checked_on FROM rule_editions")
            return {r["seq"]: (r["edition"], r["checked_on"]) for r in rows}

    def save_edition(self, seq: int, edition: int, checked_on: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO rule_editions (seq, edition, checked_on) VALUES (?, ?, ?)",
                (seq, edition, checked_on),
            )
