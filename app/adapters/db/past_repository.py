"""지난 공지 보관함. 제목, 올린 곳, 날짜, 주소만 두고 원문은 학교 페이지로 보낸다."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Mapping

from app.adapters.db.connection import SqliteManager
from app.domain.search import raw_spellings, whole_word
from app.domain.series import PastNotice

_FIELDS = (
    "id, title, department, source_url, posted_at, series_key, category, benefit_text, ends_at"
)


def _plain(word: str) -> str:
    return word.replace(" ", "").replace("-", "")


def _has_word(title: str, same: tuple[str, ...]) -> bool:
    """영문은 온전한 낱말로만 찾는다. `it`이 `Traineeship`에서 나오지 않게 한다."""
    low = title.lower()
    return any(
        whole_word(w).search(low) if w.isascii() else w.replace(" ", "") in low.replace(" ", "")
        for w in same
    )


def _composed(row: Mapping[str, object]) -> dict[str, object]:
    """풀어 쓴 한글(NFD)로 올린 제목이 있다. 저장한 값은 두고 읽을 때 모아쓴다."""
    values = dict(row)
    values["title"] = unicodedata.normalize("NFC", str(values["title"]))
    return values


class SqlitePastNoticeRepository:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def add_all(self, rows: Iterable[tuple[str, PastNotice]]) -> int:
        """(게시판, 공지)를 넣는다. 이미 있는 것은 건드리지 않는다."""
        added = 0
        with self._db.connection() as conn:
            for board, n in rows:
                cur = conn.execute(
                    f"INSERT OR IGNORE INTO past_notices (source_board, {_FIELDS}) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        board,
                        n.id,
                        n.title,
                        n.department,
                        n.source_url,
                        n.posted_at,
                        n.series_key,
                        n.category,
                        n.benefit_text,
                        n.ends_at,
                    ),
                )
                added += cur.rowcount
        return added

    def count(self) -> int:
        with self._db.connection() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM past_notices").fetchone()[0])

    def listed(self, after: str, limit: int) -> list[dict[str, object]]:
        """번호 순으로 한 묶음. 제목, 날짜, 주소처럼 학교가 공개한 것뿐이다."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT id, source_board, title, department, source_url, posted_at, ends_at "
                "FROM past_notices WHERE id>? ORDER BY id LIMIT ?",
                (after, limit),
            )
            return [_composed(r) for r in rows]

    def version(self) -> tuple[int, int]:
        """(담은 수, 마감과 금액까지 읽은 수). 어느 쪽이든 늘면 자료가 바뀐 것이다."""
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(facts_read=1), 0) FROM past_notices"
            ).fetchone()
        return int(row[0]), int(row[1])

    def posted_since(self, day: str) -> list[tuple[str, PastNotice]]:
        """(게시판, 공지). 그날부터 올라온 것."""
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT source_board, {_FIELDS} FROM past_notices WHERE posted_at>=? "
                "ORDER BY posted_at DESC",
                (day,),
            ).fetchall()
        out = []
        for row in rows:
            values = _composed(row)
            out.append((values.pop("source_board"), PastNotice(**values)))
        return out

    def named(self) -> list[PastNotice]:
        """이름을 견줄 수 있는 지난 공지 전부."""
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT {_FIELDS} FROM past_notices WHERE series_key!=''"
            ).fetchall()
        return [PastNotice(**_composed(row)) for row in rows]

    def titles(self) -> list[str]:
        """`named`의 제목만. 검색이 아는 말을 모을 때 쓴다."""
        with self._db.connection() as conn:
            rows = conn.execute("SELECT title FROM past_notices WHERE series_key!=''").fetchall()
        return [row["title"] for row in rows]

    def same_series(self, key: str, limit: int = 12) -> list[PastNotice]:
        if not key:
            return []
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT {_FIELDS} FROM past_notices WHERE series_key=? "
                "ORDER BY posted_at DESC LIMIT ?",
                (key, limit),
            ).fetchall()
        return [PastNotice(**_composed(row)) for row in rows]

    def search(
        self,
        words: list[tuple[str, ...]],
        before: str,
        limit: int = 30,
        departments: tuple[str, ...] = (),
    ) -> list[PastNotice]:
        """낱말은 모두, 같은 말끼리는 하나만 맞으면 된다."""
        if not words:
            return []
        typed = [same[0] for same in words]
        words = [(*same, *raw_spellings(same[0], typed)) for same in words]
        # `K-MOOC`을 `kmooc`으로도 찾는다. 영문은 아래에서 온전한 낱말인지 다시 본다
        like = "REPLACE(REPLACE(title, ' ', ''), '-', '') LIKE ? ESCAPE '\\'"
        where = " AND ".join("(" + " OR ".join(like for _ in same) + ")" for same in words)
        latin = [same for same in words if any(w.isascii() for w in same)]
        escaped = [
            "%" + _plain(w).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            for same in words
            for w in same
        ]
        if departments:
            where += f" AND department IN ({', '.join('?' for _ in departments)})"
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT {_FIELDS} FROM past_notices WHERE {where} AND posted_at<? "
                "ORDER BY posted_at DESC LIMIT ?",
                (*escaped, *departments, before, -1 if latin else limit),
            ).fetchall()
        kept = [row for row in rows if all(_has_word(row["title"], same) for same in latin)]
        return [PastNotice(**_composed(row)) for row in kept[:limit]]

    def set_facts(self, notice_id: str, benefit_text: str, ends_at: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE past_notices SET benefit_text=?, ends_at=?, facts_read=1 WHERE id=?",
                (benefit_text, ends_at, notice_id),
            )

    def fill_facts(self, facts: Mapping[str, tuple[str, str]]) -> int:
        """그림까지 보고 미리 읽은 값이라 서버가 글자로 찾은 값보다 앞선다. 빈 값은 덮지 않는다."""
        with self._db.connection() as conn:
            return conn.executemany(
                "UPDATE past_notices SET facts_read=1, "
                "ends_at=CASE WHEN :day<>'' THEN :day ELSE ends_at END, "
                "benefit_text=CASE WHEN :amount<>'' THEN :amount ELSE benefit_text END "
                "WHERE id=:id AND (facts_read<=0 OR (:day<>'' AND ends_at<>:day) "
                "OR (:amount<>'' AND benefit_text<>:amount))",
                [{"id": i, "day": day, "amount": amount} for i, (day, amount) in facts.items()],
            ).rowcount

    def without_facts(self, ids: list[str], today: str) -> list[str]:
        """아직 읽지 못한 것. 실패한 것은 다음 날 다시 보고 세 번이면 그만둔다."""
        if not ids:
            return []
        marks = ",".join("?" for _ in ids)
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT id FROM past_notices WHERE facts_read<=0 AND facts_read>-3 "
                f"AND facts_tried_on!=? AND id IN ({marks})",
                (today, *ids),
            ).fetchall()
        waiting = {row["id"] for row in rows}
        return [i for i in ids if i in waiting]

    def note_failed_facts(self, notice_id: str, today: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE past_notices SET facts_read=facts_read-1, facts_tried_on=? WHERE id=?",
                (today, notice_id),
            )

    # --- 어디까지 읽었는지 ---

    def progress(self) -> dict[str, dict[str, object]]:
        with self._db.connection() as conn:
            return {r["board"]: dict(r) for r in conn.execute("SELECT * FROM past_progress")}

    def save_progress(self, board: str, **values: object) -> None:
        names = list(values)
        with self._db.connection() as conn:
            conn.execute("INSERT OR IGNORE INTO past_progress (board) VALUES (?)", (board,))
            conn.execute(
                f"UPDATE past_progress SET {', '.join(f'{n}=?' for n in names)} WHERE board=?",
                (*[values[n] for n in names], board),
            )
