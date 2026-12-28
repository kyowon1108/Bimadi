"""이번 학기 할 일에서 끝낸 단계. 사람을 지울 때 함께 지운다(`repositories._delete_all`)."""

from __future__ import annotations

from app.adapters.db.connection import SqliteManager
from app.adapters.db.repositories import PICK_KEY

_FOLLOWED = ""  # 단계 이름 대신 적는다. 공지를 찜하지 않고 가이드에서 시작한 일이다
MAX_STEPS = 400  # 한 사람이 끝없이 쌓지 못하게 한다. 한 학기에 많아야 백 개다


class SqliteTermRepository:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def done(self, student_id: str) -> dict[tuple[str, str], str]:
        """가이드의 (일의 열쇠, 단계 이름)마다 끝낸 때. 등록한 마감의 것은 찜과 함께 읽는다."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT task_key, step, done_at FROM term_steps "
                "WHERE student_id=? AND step!=? AND substr(task_key, 1, ?)!=?",
                (student_id, _FOLLOWED, len(PICK_KEY), PICK_KEY),
            ).fetchall()
        return {(r["task_key"], r["step"]): r["done_at"] for r in rows}

    def followed_since(self, student_id: str) -> dict[str, str]:
        """찜한 공지가 없어도 목록에 두는 일의 (열쇠, 시작한 때)."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT task_key, done_at FROM term_steps "
                "WHERE student_id=? AND step=? ORDER BY done_at",
                (student_id, _FOLLOWED),
            ).fetchall()
        return {str(r["task_key"]): str(r["done_at"]) for r in rows}

    def followed(self, student_id: str) -> list[str]:
        """찜한 공지가 없어도 목록에 두는 일의 열쇠."""
        return list(self.followed_since(student_id))

    def follow(self, student_id: str, task_key: str, since: str) -> None:
        self.mark(student_id, task_key, _FOLLOWED, since)

    def unfollow(self, student_id: str, task_key: str) -> None:
        self.unmark(student_id, task_key, _FOLLOWED)

    def mark(self, student_id: str, task_key: str, step: str, done_at: str) -> None:
        """다시 눌러도 처음 끝낸 때를 지킨다."""
        with self._db.connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO term_steps (student_id, task_key, step, done_at) "
                "SELECT id, ?, ?, ? FROM students WHERE id=? AND "
                "(SELECT COUNT(*) FROM term_steps WHERE student_id=?) < ?",
                (task_key, step, done_at, student_id, student_id, MAX_STEPS),
            )

    def unmark(self, student_id: str, task_key: str, step: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "DELETE FROM term_steps WHERE student_id=? AND task_key=? AND step=?",
                (student_id, task_key, step),
            )

    def hand_over(self, from_student: str, to_student: str) -> None:
        """손님 때 끝낸 단계를 계정으로 옮긴다. 둘 다 끝냈으면 계정의 것을 둔다."""
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE OR IGNORE term_steps SET student_id=? WHERE student_id=?",
                (to_student, from_student),
            )
