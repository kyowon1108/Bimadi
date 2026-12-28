"""올라오기를 기다리는 공지. 사람을 지울 때 함께 지운다(`repositories._delete_all`)."""

from __future__ import annotations

import unicodedata

from app.adapters.db.connection import SqliteManager
from app.domain.opening import KEEP_DAYS, Watch

MAX_WATCHES = 50


class SqliteWatchRepository:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def add(self, watch: Watch) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO opening_watches (student_id, watched_id, name_key, "
                "created_at, expected_on) SELECT id, ?, ?, ?, ? FROM students WHERE id=? AND "
                "(SELECT COUNT(*) FROM opening_watches WHERE student_id=?) < ?",
                (
                    watch.id,
                    watch.name_key,
                    watch.since,
                    watch.expected_on,
                    watch.student_id,
                    watch.student_id,
                    MAX_WATCHES,
                ),
            )

    def remove(self, watch: Watch) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "DELETE FROM opening_watches WHERE student_id=? AND watched_id=?",
                (watch.student_id, watch.id),
            )

    def of(self, student_id: str) -> list[Watch]:
        return self._read("WHERE w.student_id=? ORDER BY w.created_at", (student_id,))

    def with_devices(self) -> list[Watch]:
        """알림을 받을 기기가 있는 사람 것만."""
        return self._read(
            "WHERE w.student_id IN (SELECT student_id FROM push_subscriptions) "
            "ORDER BY w.student_id, w.created_at"
        )

    def _read(self, where: str, args: tuple[str, ...] = ()) -> list[Watch]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT w.student_id, w.watched_id, w.name_key, w.created_at, w.expected_on, "
                "COALESCE(p.title, '') FROM opening_watches w "
                f"LEFT JOIN past_notices p ON p.id=w.watched_id {where}",
                args,
            ).fetchall()
        # 지난 제목은 풀어 쓴 한글일 수 있다. 학기와 차수를 견주려면 모아써야 한다
        return [Watch(*row[:-1], unicodedata.normalize("NFC", row[-1])) for row in rows]

    def hand_over(self, from_student: str, to_student: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE OR IGNORE opening_watches SET student_id=? WHERE student_id=?",
                (to_student, from_student),
            )

    def forget_old(self, today: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "DELETE FROM opening_watches WHERE created_at < date(?, ?)",
                (today, f"-{KEEP_DAYS} day"),
            )
