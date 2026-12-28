"""알림을 켠 기기와 보낸 알림. 사람을 지울 때 함께 지운다(`repositories._delete_all`)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass

from app.adapters.db.connection import SqliteManager
from app.domain.reminder import DueNotice, PushSubscription

MAX_DEVICES = 5
SENT_KEEP_DAYS = 30
# `push_sent.days_left`가 이것이면 바뀐 마감을 아직 알리지 못한 것이다. 알리면 지운다.
# `ends_on`에는 `[이름, 이 기기가 아는 때]`를 적는다
UNTOLD = -2
# 기기를 지웠거나 다른 사람이 쓰게 되었으면 그 기기에 알릴 것도 없다
_DROP_STRAYS = (
    f"DELETE FROM push_sent WHERE days_left={UNTOLD} AND NOT EXISTS ("
    "SELECT 1 FROM push_subscriptions p "
    "WHERE p.endpoint=push_sent.endpoint AND p.student_id=push_sent.student_id)"
)


@dataclass(frozen=True, slots=True)
class Untold:
    """한 공지에서 바뀐 마감 가운데 이 기기에 아직 알리지 못한 것."""

    student_id: str
    device: PushSubscription
    notice_id: str
    heard: dict[str, str]  # 등록한 이름마다 이 기기가 아는 때


def pick_mark(label: str, ends_at: str) -> str:
    return json.dumps([label, ends_at], ensure_ascii=False)


def leave_untold(
    conn: sqlite3.Connection, student_id: str, notice_id: str, old: Mapping[str, str], day: str
) -> None:
    """이 사람의 기기마다 알릴 것을 적는다. 앞의 것도 듣지 못한 기기에는 그때 알던 날이 남는다.

    찜과 한 번에 적게 `conn`을 받는다.
    """
    conn.executemany(
        "INSERT INTO push_sent (endpoint, student_id, notice_id, ends_on, days_left, sent_on) "
        "SELECT p.endpoint, p.student_id, :notice, :mark, :untold, :day FROM push_subscriptions p "
        "WHERE p.student_id=:student AND NOT EXISTS (SELECT 1 FROM push_sent s "
        "WHERE s.endpoint=p.endpoint AND s.notice_id=:notice AND s.days_left=:untold "
        "AND json_extract(s.ends_on, '$[0]')=:label)",
        [
            {
                "student": student_id,
                "notice": notice_id,
                "label": label,
                "mark": pick_mark(label, ends_at),
                "untold": UNTOLD,
                "day": day,
            }
            for label, ends_at in old.items()
        ],
    )


def drop_untold(
    conn: sqlite3.Connection, student_id: str, notice_id: str, left: Iterable[str] = ()
) -> None:
    """등록에서 뺐거나 끝낸 마감은 알릴 것도 지운다. `left`는 아직 등록해 둔 이름이다."""
    conn.execute(
        "DELETE FROM push_sent WHERE student_id=? AND notice_id=? AND days_left=? "
        "AND json_extract(ends_on, '$[0]') NOT IN (SELECT value FROM json_each(?))",
        (student_id, notice_id, UNTOLD, json.dumps(list(left))),
    )


class SqlitePushRepository:
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def owner_of(self, endpoint: str) -> str:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT student_id FROM push_subscriptions WHERE endpoint=?", (endpoint,)
            ).fetchone()
        return str(row["student_id"]) if row else ""

    def save(self, student_id: str, device: PushSubscription, now_iso: str) -> None:
        """한 기기는 한 사람의 것이다. 다른 사람이 켜면 그 사람의 것이 된다."""
        with self._db.connection() as conn:
            conn.execute(
                "INSERT INTO push_subscriptions (endpoint, student_id, p256dh, auth, created_at) "
                "SELECT ?, id, ?, ?, ? FROM students WHERE id=? "
                "ON CONFLICT(endpoint) DO UPDATE SET student_id=excluded.student_id, "
                "p256dh=excluded.p256dh, auth=excluded.auth, created_at=excluded.created_at",
                (device.endpoint, device.p256dh, device.auth, now_iso, student_id),
            )
            conn.execute(
                "DELETE FROM push_subscriptions WHERE student_id=? AND endpoint NOT IN ("
                "SELECT endpoint FROM push_subscriptions WHERE student_id=? "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?)",
                (student_id, student_id, MAX_DEVICES),
            )
            conn.execute(_DROP_STRAYS)

    def remove(self, endpoint: str) -> bool:
        with self._db.connection() as conn:
            cur = conn.execute("DELETE FROM push_subscriptions WHERE endpoint=?", (endpoint,))
            conn.execute(_DROP_STRAYS)
            return cur.rowcount > 0

    def devices_of(self, student_id: str) -> list[PushSubscription]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT endpoint, p256dh, auth FROM push_subscriptions WHERE student_id=?",
                (student_id,),
            ).fetchall()
        return [PushSubscription(r["endpoint"], r["p256dh"], r["auth"]) for r in rows]

    def students_who_saved(self, notice_ids: Iterable[str]) -> list[str]:
        """알림을 켠 사람 가운데 이 공지들을 찜했고 끝내지 않은 마감이 있을 수 있는 사람."""
        wanted = json.dumps(sorted(notice_ids))
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT DISTINCT b.student_id FROM bookmarks b "
                "JOIN push_subscriptions p ON p.student_id=b.student_id "
                "WHERE (b.applied_at='' OR b.more_json!='[]') "
                "AND b.notice_id IN (SELECT value FROM json_each(?))",
                (wanted,),
            ).fetchall()
        return [str(r["student_id"]) for r in rows]

    def students_who_began(self) -> list[str]:
        """알림을 켠 사람 가운데 신청을 마쳤거나 할 일의 단계를 하나라도 끝낸 사람."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT DISTINCT p.student_id FROM push_subscriptions p WHERE EXISTS "
                "(SELECT 1 FROM bookmarks b WHERE b.student_id=p.student_id AND b.applied_at!='') "
                "OR EXISTS (SELECT 1 FROM term_steps t WHERE t.student_id=p.student_id) "
                "ORDER BY p.student_id"
            ).fetchall()
        return [str(r["student_id"]) for r in rows]

    def students_who_wait(self) -> dict[str, tuple[object, ...]]:
        """알림을 켠 사람 가운데 일정에 등록했거나 할 일을 시작한 사람.

        함께 주는 것은 그 사람이 기다리는 것이 바뀌었는지 보는 데 쓴다. 수만 세면 하나를 빼고
        다른 하나를 등록한 것을 놓친다.
        """
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM (SELECT p.student_id, GROUP_CONCAT(p.endpoint) AS devices, "
                "(SELECT GROUP_CONCAT(b.notice_id || b.selected_deadline_label || "
                "b.selected_ends_at || b.applied_at || b.more_json) FROM bookmarks b "
                "WHERE b.student_id=p.student_id "
                "AND (b.applied_at!='' OR b.selected_ends_at!='')) AS saved, "
                "(SELECT GROUP_CONCAT(t.task_key || t.step || t.done_at) FROM term_steps t "
                "WHERE t.student_id=p.student_id) AS steps, "
                "(SELECT s.department || s.college || s.second_department || s.second_college "
                "|| s.enrollment || s.grade FROM students s "
                "WHERE s.id=p.student_id) AS who "
                "FROM push_subscriptions p GROUP BY p.student_id) "
                "WHERE saved IS NOT NULL OR steps IS NOT NULL ORDER BY student_id"
            ).fetchall()
        return {str(r["student_id"]): tuple(r)[1:] for r in rows}

    def hand_over(self, from_student: str, to_student: str) -> None:
        """손님으로 켠 알림을 로그인한 계정으로 옮긴다."""
        with self._db.connection() as conn:
            for table in ("push_subscriptions", "push_sent"):
                conn.execute(
                    f"UPDATE OR IGNORE {table} SET student_id=? WHERE student_id=?",
                    (to_student, from_student),
                )

    def not_yet_sent(self, endpoint: str, due: Iterable[DueNotice]) -> list[DueNotice]:
        """이 기기에 아직 알리지 않은 것. 같은 공지의 다른 사본으로 알렸으면 알린 것이다."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT notice_id, ends_on, days_left FROM push_sent WHERE endpoint=?", (endpoint,)
            ).fetchall()
        done = {(r["notice_id"], r["ends_on"], int(r["days_left"])) for r in rows}
        return [d for d in due if not any((i, d.ends_on, d.days_left) in done for i in d.copies)]

    def mark_sent(self, endpoint: str, student_id: str, due: Iterable[DueNotice], day: str) -> int:
        """새로 적은 수. 다른 쪽이 먼저 적었으면 0이다."""
        with self._db.connection() as conn:
            before = conn.total_changes
            conn.executemany(
                "INSERT OR IGNORE INTO push_sent (endpoint, student_id, notice_id, ends_on, "
                "days_left, sent_on) SELECT ?, id, ?, ?, ?, ? FROM students WHERE id=?",
                [(endpoint, d.notice_id, d.ends_on, d.days_left, day, student_id) for d in due],
            )
            return conn.total_changes - before

    def was_sent(self, notice_ids: Iterable[str], days_left: int, since: str = "") -> bool:
        """이 공지들의 이 알림이 `since`부터 한 기기에라도 갔는가."""
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM push_sent WHERE days_left=? AND sent_on>=? "
                "AND notice_id IN (SELECT value FROM json_each(?)) LIMIT 1",
                (days_left, since, json.dumps(sorted(notice_ids))),
            ).fetchone()
        return row is not None

    def carry_sent(self, notice_ids: Collection[str], old: str, new: str, today: str) -> None:
        """잘못 읽은 날을 바로잡았다. 옛 날로 이미 알린 기기에는 새 날로 또 알리지 않는다."""
        marks = ",".join("?" for _ in notice_ids)
        with self._db.connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO push_sent (endpoint, student_id, notice_id, ends_on, "
                "days_left, sent_on) SELECT endpoint, student_id, notice_id, ?, days_left, ? "
                f"FROM push_sent WHERE notice_id IN ({marks}) AND ends_on=? AND days_left>0",
                (new, today, *notice_ids, old),
            )

    def unmark_sent(self, endpoint: str, due: DueNotice) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "DELETE FROM push_sent WHERE endpoint=? AND notice_id=? AND ends_on=? "
                "AND days_left=?",
                (endpoint, due.notice_id, due.ends_on, due.days_left),
            )

    def untold(self) -> list[Untold]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT s.student_id, s.endpoint, p.p256dh, p.auth, s.notice_id, s.ends_on "
                "FROM push_sent s JOIN push_subscriptions p USING (endpoint, student_id) "
                "WHERE s.days_left=?",
                (UNTOLD,),
            ).fetchall()
        found: dict[tuple[str, str], Untold] = {}
        for student_id, endpoint, p256dh, auth, notice_id, mark in rows:
            device = PushSubscription(endpoint, p256dh, auth)
            one = found.setdefault((endpoint, notice_id), Untold(student_id, device, notice_id, {}))
            label, ends_at = json.loads(mark)
            one.heard[label] = ends_at
        return list(found.values())

    def settle(self, one: Untold, labels: Iterable[str]) -> None:
        """알렸거나, 알릴 것이 없거나, 더 보내지 않는다."""
        with self._db.connection() as conn:
            conn.executemany(
                "DELETE FROM push_sent WHERE endpoint=? AND notice_id=? AND days_left=? "
                "AND ends_on=?",
                [
                    (one.device.endpoint, one.notice_id, UNTOLD, pick_mark(n, one.heard[n]))
                    for n in labels
                ],
            )

    def forget_old(self, today: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "DELETE FROM push_sent WHERE sent_on < date(?, ?)",
                (today, f"-{SENT_KEEP_DAYS} day"),
            )
