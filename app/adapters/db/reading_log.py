"""공지의 지금 값을 누가 읽었는지, 무엇을 다시 읽어야 하는지, 바로잡기 앞의 값이 무엇이었는지."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.adapters.db.connection import SqliteManager
from app.domain.notice import Notice


@dataclass(frozen=True, slots=True)
class ReadingNote:
    read_by: str = ""
    read_at: str = ""
    answer_id: str = ""
    asked_for: str = ""
    kept: Notice | None = None
    kept_by: str = ""
    refused_id: str = ""
    refused_why: str = ""


class ReadingLog:
    def __init__(self, db: SqliteManager, to_notice: Callable[[dict[str, Any]], Notice]) -> None:
        self._db = db
        self._to_notice = to_notice

    def of(self, notice_id: str) -> ReadingNote:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM notice_readings WHERE notice_id=?", (notice_id,)
            ).fetchone()
        if row is None:
            return ReadingNote()
        kept = self._to_notice(json.loads(row["kept_json"])) if row["kept_json"] else None
        return ReadingNote(
            row["read_by"],
            row["read_at"],
            row["answer_id"],
            row["asked_for"],
            kept,
            row["kept_by"],
            row["refused_id"],
            row["refused_why"],
        )

    def ask(self, notice_id: str, asked_for: str, now_iso: str) -> None:
        """다시 읽을 줄에 세운다. 운영자가 누른 것은 고침이 와도 그대로 둔다."""
        self._write(
            notice_id,
            "asked_for=CASE WHEN asked_for='reread' THEN 'reread' ELSE ? END, asked_at=?",
            asked_for,
            now_iso,
        )

    def asked(self) -> dict[str, str]:
        """기다리는 공지마다 까닭. 먼저 말한 것이 앞이다."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT notice_id, asked_for FROM notice_readings WHERE asked_for!='' "
                "ORDER BY asked_at, notice_id"
            ).fetchall()
        return {r["notice_id"]: r["asked_for"] for r in rows}

    def keep(self, notice_id: str) -> None:
        """바로잡기 앞의 공지를 남긴다. 고침 위에 고침을 넣을 때는 첫 고침 앞의 것을 지킨다."""
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM notices WHERE id=?", (notice_id,)).fetchone()
        if row is None or self.of(notice_id).read_by == "fix":
            return
        saved = json.dumps(dict(row), ensure_ascii=False)
        self._write(notice_id, "kept_json=?, kept_by=read_by", saved)

    def note(self, notice_id: str, read_by: str, read_at: str, answer_id: str = "") -> None:
        """읽기가 끝났다."""
        self._write(
            notice_id,
            "read_by=?, read_at=?, answer_id=?, asked_for='', asked_at=''",
            read_by,
            read_at,
            answer_id,
        )

    def drop_kept(self, notice_id: str) -> None:
        self._write(notice_id, "kept_json='', kept_by=''")

    def stop_asking(self, notice_id: str) -> None:
        self._write(notice_id, "asked_for='', asked_at=''")

    def refuse(self, notice_id: str, answer_id: str, why: str) -> None:
        self._write(
            notice_id,
            "refused_id=?, refused_why=?, "
            "asked_for=CASE WHEN asked_for='fix' THEN '' ELSE asked_for END",
            answer_id,
            why,
        )

    def refused(self) -> dict[str, str]:
        """떨어진 고침의 지문마다 까닭."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT refused_id, refused_why FROM notice_readings WHERE refused_id!=''"
            ).fetchall()
        return {r["refused_id"]: r["refused_why"] for r in rows}

    def fixed(self) -> dict[str, str]:
        """지금 고침이 들어 있는 공지마다 그 고침의 지문."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT notice_id, answer_id FROM notice_readings WHERE read_by='fix'"
            ).fetchall()
        return {r["notice_id"]: r["answer_id"] for r in rows}

    def _write(self, notice_id: str, values: str, *args: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO notice_readings (notice_id) VALUES (?)", (notice_id,)
            )
            conn.execute(
                f"UPDATE notice_readings SET {values} WHERE notice_id=?", (*args, notice_id)
            )
