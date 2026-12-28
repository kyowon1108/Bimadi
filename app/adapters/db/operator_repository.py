"""경고를 받을 운영자 계정 하나. 휴대폰을 잇는 1회용 번호는 지문만 둔다."""

from __future__ import annotations

from app.adapters.db.connection import SqliteManager


class SqliteOperatorRepository:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def offer(self, code_mark: str, until: float) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT INTO operator (id, code_mark, code_until) VALUES (1, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET code_mark=excluded.code_mark, "
                "code_until=excluded.code_until",
                (code_mark, until),
            )

    def is_offered(self, code_mark: str, now: float) -> bool:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM operator WHERE id=1 AND code_mark=? AND code_mark<>'' "
                "AND code_until>?",
                (code_mark, now),
            ).fetchone()
        return row is not None

    def claim(self, code_mark: str, now: float, student_id: str) -> bool:
        """번호가 맞으면 이 계정을 운영자로 적고 번호를 지운다. 둘이 함께 눌러도 하나만 된다."""
        with self._db.connection() as conn:
            changed = conn.execute(
                "UPDATE operator SET student_id=?, code_mark='', code_until=0 "
                "WHERE id=1 AND code_mark=? AND code_mark<>'' AND code_until>?",
                (student_id, code_mark, now),
            ).rowcount
        return changed == 1

    def student_id(self) -> str:
        with self._db.connection() as conn:
            row = conn.execute("SELECT student_id FROM operator WHERE id=1").fetchone()
        return str(row["student_id"]) if row else ""

    def forget(self) -> None:
        with self._db.connection() as conn:
            conn.execute("DELETE FROM operator")
