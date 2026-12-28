"""아직 읽지 못한 공지의 수. 세기만 한다."""

from __future__ import annotations

from app.adapters.db.connection import SqliteManager


class SqliteBacklog:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def _count(self, sql: str, *values: object) -> int:
        with self._db.connection() as conn:
            return int(conn.execute(sql, values).fetchone()[0])

    def waiting_for_page(self) -> int:
        """원문을 아직 받지 못한 공지."""
        return self._count(
            "SELECT COUNT(*) FROM notices WHERE is_sample=0 AND detail_fetched=0 "
            "AND analysis_source='pending'"
        )

    def waiting_for_ai(self) -> int:
        """원문은 받았지만 AI가 아직 읽지 못한 공지."""
        return self._count(
            "SELECT COUNT(*) FROM notices n LEFT JOIN notice_sync_state s ON s.notice_id=n.id "
            "WHERE n.is_sample=0 AND n.detail_fetched=1 AND n.analysis_source!='spam' "
            "AND (n.analysis_source='rule' OR (s.ai_attempt_hash!='' "
            "AND s.ai_attempt_hash=n.content_hash AND s.ai_succeeded=0))"
        )

    def unread(self, since: str, until: str) -> list[tuple[str, str, str]]:
        """이 사이에 올라왔는데 아직 읽지 못한 공지의 번호, 제목, 올린 날. 지워진 글은 뺀다."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT n.id, n.title, n.posted_at FROM notices n "
                "LEFT JOIN notice_sync_state s ON s.notice_id=n.id "
                "WHERE n.is_sample=0 AND n.analysis_source IN ('pending', 'rule') "
                "AND substr(n.posted_at, 1, 10) BETWEEN ? AND ? "
                "AND coalesce(s.last_error, '')!='gone' ORDER BY n.posted_at, n.id",
                (since, until),
            ).fetchall()
        return [(r["id"], r["title"], r["posted_at"][:10]) for r in rows]

    def posted_since(self, day: str) -> list[str]:
        """그날부터 올라온 공지의 원문 주소."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT source_url FROM notices WHERE is_sample=0 AND analysis_source!='spam' "
                "AND posted_at>=?",
                (day,),
            )
            return [row["source_url"] for row in rows]
