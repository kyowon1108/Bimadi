"""가입, 찜, 알림의 수. 세기만 하고 누구인지는 읽지 않는다."""

from __future__ import annotations

from app.adapters.db.connection import SqliteManager

_COUNTS = """
SELECT
  (SELECT COUNT(*) FROM students WHERE kakao_id IS NOT NULL) AS kakao,
  (SELECT COUNT(*) FROM students WHERE kakao_id IS NOT NULL AND created_at>=:since) AS kakao_today,
  (SELECT COUNT(*) FROM students WHERE kakao_id IS NULL) AS guests,
  (SELECT COUNT(*) FROM students WHERE kakao_id IS NULL AND created_at>=:since) AS guests_today,
  (SELECT COUNT(*) FROM bookmarks) AS saves,
  (SELECT COUNT(*) FROM bookmarks WHERE created_at>=:since) AS saves_today,
  (SELECT COUNT(DISTINCT student_id) FROM bookmarks) AS savers,
  (SELECT COUNT(*) FROM push_subscriptions) AS devices,
  (SELECT COUNT(DISTINCT student_id) FROM push_subscriptions) AS listeners
"""


class SqliteUsage:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def counts(self, since: str) -> dict[str, int]:
        """`since`는 오늘 0시. 자료에 적는 때와 같은 UTC 표기여야 글자로 견줄 수 있다."""
        with self._db.connection() as conn:
            return dict(conn.execute(_COUNTS, {"since": since}).fetchone())
