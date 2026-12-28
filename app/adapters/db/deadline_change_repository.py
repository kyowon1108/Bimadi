"""공지를 마지막으로 읽은 때의 마감과, 그 뒤에 원문에서 바뀐 것. 학생에 대한 것은 적지 않는다."""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime

from app.adapters.db.connection import SqliteManager
from app.domain.deadline_change import DeadlineChange, ReadDeadline, Reading
from app.domain.notice import has_ended


@dataclass(frozen=True, slots=True)
class Stored:
    """고른 때의 공지. 적을 때 그대로인지 다시 본다."""

    content_hash: str
    raw_deadlines: str


class SqliteDeadlineChangeRepository:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def to_compare(self, settled_before: str) -> dict[str, Stored]:
        """원문을 끝까지 읽었고, 원문이나 마감이 앞서 적어 둔 것과 다른 공지.

        원문만 바뀌고 아직 다시 읽지 않았으면 마감은 옛것이라 뺀다. 방금 저장한 것도 뺀다. 읽었다는
        표시를 먼저 적고 공지를 나중에 적어, 그 사이에 보면 새 원문에 옛 마감이 붙는다.
        """
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT n.id, n.content_hash, n.deadlines_json FROM notices n "
                "JOIN notice_sync_state s ON s.notice_id=n.id "
                "LEFT JOIN deadline_readings r ON r.notice_id=n.id "
                "WHERE n.is_sample=0 AND n.content_hash!='' AND s.ai_attempt_hash=n.content_hash "
                "AND s.ai_succeeded=1 AND s.updated_at<? AND (r.notice_id IS NULL "
                "OR r.content_hash!=n.content_hash OR r.raw_deadlines!=n.deadlines_json)",
                (settled_before,),
            ).fetchall()
        return {str(r["id"]): Stored(r["content_hash"], r["deadlines_json"]) for r in rows}

    def readings(self, notice_ids: Collection[str]) -> dict[str, Reading]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM deadline_readings "
                "WHERE notice_id IN (SELECT value FROM json_each(?))",
                (json.dumps(sorted(notice_ids)),),
            ).fetchall()
        return {
            str(r["notice_id"]): Reading(
                r["notice_id"],
                r["content_hash"],
                tuple(json.loads(r["images_json"])),
                r["body"],
                r["files"],
                bool(r["has_all_files"]),
                r["edition"],
                tuple(ReadDeadline(*d) for d in json.loads(r["deadlines_json"])),
            )
            for r in rows
        }

    def remember(
        self, read: Reading, raw_deadlines: str, changes: Iterable[DeadlineChange]
    ) -> None:
        """읽은 것과 달라진 것을 한 번에 적는다. 그사이 공지가 새로 저장됐으면 적지 않는다."""
        kept = json.dumps(
            [[d.label, d.kind, d.ends_at] for d in read.deadlines], ensure_ascii=False
        )
        with self._db.connection() as conn:
            is_same = conn.execute(
                "INSERT OR REPLACE INTO deadline_readings (notice_id, content_hash, images_json, "
                "body, files, has_all_files, edition, deadlines_json, raw_deadlines) "
                "SELECT id, content_hash, ?, ?, ?, ?, ?, ?, deadlines_json FROM notices "
                "WHERE id=? AND content_hash=? AND deadlines_json=?",
                (
                    json.dumps(read.images),
                    read.body,
                    read.files,
                    read.has_all_files,
                    read.edition,
                    kept,
                    read.notice_id,
                    read.content_hash,
                    raw_deadlines,
                ),
            ).rowcount
            if not is_same:
                return
            conn.executemany(
                "INSERT OR REPLACE INTO deadline_changes (notice_id, name, before_at, after_at, "
                "noticed_at, is_closed) VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (c.notice_id, c.name, c.before, c.after, c.noticed_at, 0 if c.is_real else 2)
                    for c in changes
                ],
            )

    def changes(self) -> list[DeadlineChange]:
        """먼저 알아챈 것부터."""
        return self._changes("1")

    def changes_of(self, notice_ids: Collection[str]) -> list[DeadlineChange]:
        ids = json.dumps(sorted(notice_ids))
        return self._changes("notice_id IN (SELECT value FROM json_each(?))", ids)

    def waiting(self) -> list[DeadlineChange]:
        """등록한 마감에 아직 옮겨 적지 않은 것."""
        return self._changes("is_closed=0")

    def _changes(self, where: str, *values: str) -> list[DeadlineChange]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT notice_id, name, before_at, after_at, noticed_at, is_closed<2 "
                f"FROM deadline_changes WHERE {where} ORDER BY noticed_at",
                values,
            ).fetchall()
        return [DeadlineChange(*tuple(row)[:-1], is_real=bool(row[-1])) for row in rows]

    def close(self, changes: Iterable[DeadlineChange]) -> None:
        """등록한 사람 모두의 마감에 옮겨 적었다."""
        with self._db.connection() as conn:
            conn.executemany(
                "UPDATE deadline_changes SET is_closed=1 "
                "WHERE notice_id=? AND name=? AND noticed_at=?",
                [(c.notice_id, c.name, c.noticed_at) for c in changes],
            )

    def forget(self, noticed_before: str, now: datetime) -> None:
        """오래됐고 마감도 지난 것을 지운다. 마감이 남은 동안은 화면에 표시한다."""
        with self._db.connection() as conn:
            old = conn.execute(
                "SELECT DISTINCT after_at FROM deadline_changes WHERE noticed_at<?",
                (noticed_before,),
            ).fetchall()
            conn.executemany(
                "DELETE FROM deadline_changes WHERE noticed_at<? AND after_at=?",
                [(noticed_before, after) for (after,) in old if has_ended(after, now)],
            )
            conn.execute(
                "DELETE FROM deadline_readings WHERE notice_id NOT IN (SELECT id FROM notices)"
            )
