"""읽어 둔 공지를 다른 서버로 옮긴다. 학생 정보는 내보내지도 들이지도 않는다."""

from __future__ import annotations

import sqlite3

from app.adapters.db.connection import SqliteManager
from app.adapters.db.repositories import _notice_from_row

# 공지와 학교 정보만. 학생과 찜은 여기에 넣지 않는다
TABLES = {
    "notices": "id",
    "notice_sync_state": "notice_id",
    "analysis_cache": "content_hash",
    "academic_calendar": "year",
    "cafeteria_menus": "week_key",
    "past_notices": "id",
    "past_progress": "board",
}


def export_rows(db: SqliteManager) -> dict[str, list[dict[str, object]]]:
    with db.connection() as conn:
        return {
            table: [dict(row) for row in conn.execute(f"SELECT * FROM {table}")] for table in TABLES
        }


def import_rows(db: SqliteManager, payload: dict[str, list[dict[str, object]]]) -> dict[str, int]:
    """없는 것만 채운다. 이 서버가 이미 읽은 내용, 진행 상황, 서버 휴식은 덮지 않는다."""
    added: dict[str, int] = {}
    with db.connection() as conn:
        done = {row["id"] for row in conn.execute("SELECT id FROM notices WHERE detail_fetched=1")}
        for table, key in TABLES.items():
            known = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            count = 0
            for row in payload.get(table, []):
                fields = [name for name in row if name in known]
                if key not in fields or (key in {"id", "notice_id"} and row[key] in done):
                    continue
                if table == "past_progress":
                    count += _import_progress(conn, row)
                    continue
                # 상세를 아직 못 읽은 공지만 바꿔 넣는다. 나머지 표는 있는 것을 그대로 둔다
                verb = "REPLACE" if table in {"notices", "notice_sync_state"} else "IGNORE"
                marks = ",".join("?" for _ in fields)
                count += conn.execute(
                    f"INSERT OR {verb} INTO {table} ({','.join(fields)}) VALUES ({marks})",
                    [row[name] for name in fields],
                ).rowcount
                if table == "notices":  # 읽을 수 없는 행이 하나라도 있으면 전체를 되돌린다
                    _notice_from_row(
                        conn.execute("SELECT * FROM notices WHERE id=?", (row["id"],)).fetchone()
                    )
                if table == "past_notices" and row.get("facts_read") == 1:
                    conn.execute(
                        "UPDATE past_notices SET benefit_text=?, ends_at=?, facts_read=1 "
                        "WHERE id=? AND facts_read<=0",
                        (row.get("benefit_text", ""), row.get("ends_at", ""), row["id"]),
                    )
            added[table] = count
    return added


def _import_progress(conn: sqlite3.Connection, row: dict[str, object]) -> int:
    """더 멀리 읽은 쪽을 남긴다. 서버가 쉬는 시각은 옮기지 않는다."""
    board = str(row["board"])
    if board.startswith("server:"):
        return 0
    mine = conn.execute("SELECT next_page FROM past_progress WHERE board=?", (board,)).fetchone()
    if mine is not None and int(mine["next_page"]) >= int(str(row.get("next_page") or 1)):
        return 0
    conn.execute(
        "INSERT OR REPLACE INTO past_progress (board, next_page, prev_ids, oldest, done_reason) "
        "VALUES (?,?,?,?,?)",
        (
            board,
            row.get("next_page") or 1,
            row.get("prev_ids") or "",
            row.get("oldest") or "",
            row.get("done_reason") or "",
        ),
    )
    return 1
