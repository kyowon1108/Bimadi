"""학생이 알려 준 오류와 의견. 누가 보냈는지는 적지 않는다."""

from __future__ import annotations

from app.adapters.db.connection import SqliteManager

KEEP_DAYS = 365


class SqliteReportRepository:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def add(self, *, notice_id: str, kind: str, detail: str, now_iso: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT INTO reports (notice_id, kind, detail, created_at) VALUES (?, ?, ?, ?)",
                (notice_id, kind, detail, now_iso),
            )

    def recent(self, limit: int = 200) -> list[dict[str, object]]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT r.id, r.notice_id, r.kind, r.detail, r.created_at, "
                "COALESCE(n.title, '') AS title, COALESCE(n.source_url, '') AS source_url "
                "FROM reports r LEFT JOIN notices n ON n.id=r.notice_id "
                "ORDER BY r.id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def inbox(self, *, checked: bool, limit: int) -> list[dict[str, object]]:
        """운영자가 볼 것. 최근 것부터."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT r.id, r.notice_id, r.kind, r.detail, r.created_at, r.checked_at, "
                "COALESCE(n.title, '') AS title "
                "FROM reports r LEFT JOIN notices n ON n.id=r.notice_id "
                f"WHERE r.checked_at{'!=' if checked else '='}'' ORDER BY r.id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def counts(self) -> dict[str, int]:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total, COALESCE(SUM(checked_at=''), 0) AS new FROM reports"
            ).fetchone()
        return {"new": int(row["new"]), "checked": int(row["total"]) - int(row["new"])}

    def set_checked(self, report_id: int, checked_at: str) -> bool:
        """확인한 때를 적는다. 비우면 다시 새 의견이 된다."""
        with self._db.connection() as conn:
            cur = conn.execute(
                "UPDATE reports SET checked_at=? WHERE id=?", (checked_at, report_id)
            )
            return cur.rowcount == 1

    def forget_old(self, today: str) -> int:
        with self._db.connection() as conn:
            cur = conn.execute(
                "DELETE FROM reports WHERE substr(created_at, 1, 10) < date(?, ?)",
                (today, f"-{KEEP_DAYS} day"),
            )
            return cur.rowcount
