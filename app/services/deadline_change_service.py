"""일정에 등록한 마감이 원문에서 바뀌면, 그 마감을 등록한 사람에게 한 번 알린다.

먼저 등록한 마감을 공지의 지금 날로 옮기고, 그 사람의 기기마다 알릴 것을 남긴다. 둘은 한 번에
적는다. 보내는 것은 그 뒤다. 기기가 받지 못하거나 보내다 멈춰도 등록한 날은 맞고, 알릴 것은
남아 있다.
보내기 직전에 기기가 아는 날과 공지의 지금 날을 다시 견준다. 분명하지 않으면 보내지 않는다.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from app.adapters.ai.grounding import quote_appears_in_text
from app.adapters.crawler import asset_reader, board_parsers, body_blocks, small_boards
from app.adapters.db.deadline_change_repository import SqliteDeadlineChangeRepository
from app.adapters.db.push_repository import SqlitePushRepository
from app.adapters.documents import flow, hwp5, kinds, pdf, reader, xml_docs
from app.adapters.push.web_push import PushResult
from app.domain.deadline_change import (
    DeadlineChange,
    MovedDeadline,
    MovedDeadlines,
    Reading,
    changes_between,
    days_of,
    message_of,
    moves_from,
    same_moment,
)
from app.domain.notice import Notice, end_of, has_ended
from app.domain.plain_words import undot
from app.domain.reminder import PushMessage, last_day
from app.domain.student import BookmarkItem
from app.ports.repositories import BookmarkRepository, NoticeRepository, StudentRepository
from app.services.attachment_desk import READER_EDITION, WHOLE
from app.services.campus_services import ScheduleService
from app.services.reminder_service import FIRST_HOUR, PushSender

KST = ZoneInfo("Asia/Seoul")
LAST_HOUR = 22  # 자는 시간에는 보내지 않는다
KEEP_S = 12 * 3600
LOOK_EVERY_S = 300.0
SETTLE_S = 120  # 공지를 저장하는 중에 보지 않는다
SHOW_DAYS = 30  # 마감이 지나도 이만큼은 바뀐 기록을 둔다
MOST_TRIES = 6
READ_AT_ONCE = 50
_READERS = (
    asset_reader,
    board_parsers,
    body_blocks,
    small_boards,
    flow,
    hwp5,
    kinds,
    pdf,
    reader,
    xml_docs,
)


@dataclass(slots=True)
class _Tries:
    count: int = 0
    again_at: datetime | None = None


class DeadlineChangeService:
    def __init__(
        self,
        changes: SqliteDeadlineChangeRepository,
        notices: NoticeRepository,
        schedule: ScheduleService,
        bookmarks: BookmarkRepository,
        students: StudentRepository,
        devices: SqlitePushRepository,
        sender: PushSender,
        *,
        tells: bool = True,
        is_paused: Callable[[], bool] = lambda: False,
        now: Callable[[], datetime] = lambda: datetime.now(KST),
    ) -> None:
        """`tells`는 설정, `is_paused`는 잠깐 멈춘 것. 멈춘 동안에도 등록한 날은 옮긴다."""
        self._is_paused = is_paused
        self._changes = changes
        self._tells = tells
        self._notices = notices
        self._schedule = schedule
        self._bookmarks = bookmarks
        self._students = students
        self._devices = devices
        self._sender = sender
        self._now = now
        self._looked_at = 0.0
        self._tries: dict[tuple[str, PushMessage], _Tries] = {}
        self._edition = reader_edition()

    def step(self) -> int:
        """바뀐 것을 찾고, 보낼 때가 된 것을 보낸다. 알린 기기 수를 돌려준다.

        알림을 꺼 두었으면 찾아서 `(수정됨)`에만 쓰고, 등록한 날은 옮기지 않는다.
        """
        now = self._now()
        if now.timestamp() - self._looked_at < LOOK_EVERY_S:
            return 0
        self._looked_at = now.timestamp()
        self._look(now)
        if not self._tells:  # 닫아 두어야 켜는 날 묵은 것이 쏟아지지 않는다
            self._changes.close(self._changes.waiting())
            return 0
        if not FIRST_HOUR <= now.hour < LAST_HOUR:
            return 0
        due = [c for c in self._changes.waiting() if _is_due(c, now)]
        # 한 기기라도 앞의 것을 듣지 못했으면, 그사이 또 바뀌지 않았는지 본다
        waiting = {(one.student_id, one.notice_id) for one in self._devices.untold()}
        for change in due:
            copies = self._schedule.copies_of(change.notice_id)
            people = self._bookmarks.students_who_registered(copies)
            waiting |= {(student_id, change.notice_id) for student_id in people}
        for student_id, notice_id in waiting:
            self._follow(student_id, notice_id, now)
        self._changes.close(due)
        return self._tell(now)

    def moved(self) -> MovedDeadlines:
        return MovedDeadlines(self._changes.changes(), self._now().replace(tzinfo=None))

    def has_moved(self, notice_id: str) -> bool:
        return any(c.is_real for c in self._changes.changes_of({notice_id}))

    def _look(self, now: datetime) -> None:
        """앞서 읽은 때와 다른 공지를 견준다. 처음 보는 공지는 적어 두기만 한다."""
        self._changes.forget(
            (now - timedelta(days=SHOW_DAYS)).isoformat(), now.replace(tzinfo=None)
        )
        settled = (now.astimezone(UTC) - timedelta(seconds=SETTLE_S)).isoformat(timespec="seconds")
        waiting = self._changes.to_compare(settled)
        noticed_at = now.isoformat(timespec="seconds")
        ids = list(waiting)
        for at in range(0, len(ids), READ_AT_ONCE):
            some = ids[at : at + READ_AT_ONCE]
            before = self._changes.readings(some)
            for uid, notice in self._notices.get_many(some).items():
                if notice.content_hash != waiting[uid].content_hash:
                    continue  # 고르고 읽는 사이에 공지가 새로 저장됐다. 다음에 본다
                read = Reading.of(notice, self._edition, self._files_of(notice))
                was = before.get(uid)
                self._changes.remember(
                    read,
                    waiting[uid].raw_deadlines,
                    changes_between(was, read, notice, noticed_at, quote_appears_in_text)
                    if was
                    else [],
                )

    def _files_of(self, notice: Notice) -> str | None:
        """첨부에서 읽은 글 전부. 다 읽지 못했으면 None."""
        if not notice.attachments:
            return ""
        kept = self._notices.get_cached_analysis(notice.content_hash) or {}
        pairs = kept.get("attachment_texts")
        states = kept.get("attachment_states")
        if (
            kept.get("full_attachments_complete") is not True
            or kept.get("reader") != READER_EDITION
            or not isinstance(pairs, list)
            or not isinstance(states, dict)  # 열 수 있는 첨부가 없으면 비어 있다
            or any(state not in WHOLE for state in states.values())
        ):
            return None
        return "\n".join(str(p[1]) for p in pairs if isinstance(p, (list, tuple)) and len(p) == 2)

    def _follow(self, student_id: str, notice_id: str, now: datetime) -> None:
        """등록한 마감을 공지의 지금 날로 옮긴다.

        등록한 날에서 지금 날까지 기록이 이어지고, 그 가운데 원문이 바뀐 것이 있어야 한다.
        """
        found = self._saved(student_id, notice_id)
        if found is None:
            return
        saved, notice = found
        days, changes = days_of(notice), self._changes.changes_of({notice.id})
        moved = []
        for pick in saved.picks:
            day = days.get(undot(pick.label), "")
            moves = moves_from(changes, pick.label, pick.ends_at)
            if pick.done_at or not any(m.is_real for m in moves):
                continue
            # 앞당겨져 이미 지난 날이 되었으면 화면에만 보인다
            if same_moment(moves[-1].after, day) and not has_ended(day, now.replace(tzinfo=None)):
                moved.append(MovedDeadline(pick.label, pick.ends_at, day))
        copies = self._schedule.copies_of(notice.id)
        today = now.date().isoformat()
        self._bookmarks.move_deadlines(student_id, copies, moved, saved.notice_id, today)

    def _tell(self, now: datetime) -> int:
        """듣지 못한 기기마다 지금 날을 보낸다. 받지 못하면 간격을 늘려 가며 다시 보낸다."""
        told, seen = 0, {}
        for one in self._devices.untold():
            if self._is_paused():  # 남은 기기는 다시 켠 뒤에 그때의 날로 알린다
                return told
            found = self._saved(one.student_id, one.notice_id)
            if found is None:
                continue
            saved, notice = found
            days = days_of(notice)
            # 등록한 날이 공지의 지금 날과 다르면 아직 모르는 변경이 있다. 그것은 다음에 본다
            sure = {
                p.label: p.ends_at
                for p in saved.picks
                if p.label in one.heard
                and same_moment(p.ends_at, days.get(undot(p.label), ""))
                and not p.done_at
            }
            moved = [
                MovedDeadline(label, one.heard[label], day)
                for label, day in sure.items()
                if not same_moment(one.heard[label], day)
                and not has_ended(day, now.replace(tzinfo=None))
            ]
            if moved:
                message = message_of(moved, notice.id, notice.title)
                key = one.device.endpoint, message
                tries = seen[key] = self._tries.get(key, _Tries())
                if tries.again_at and now < tries.again_at:
                    continue
                result = self._sender.send(one.device, message, KEEP_S)
                told += result is PushResult.SENT
                if result is PushResult.GONE:
                    self._devices.remove(one.device.endpoint)
                if result is PushResult.FAILED:
                    tries.again_at = now + timedelta(seconds=LOOK_EVERY_S * 2**tries.count)
                    tries.count += 1
                    if tries.count < MOST_TRIES:
                        continue
            self._devices.settle(one, sure)
        self._tries = seen
        return told

    def _saved(self, student_id: str, notice_id: str) -> tuple[BookmarkItem, Notice] | None:
        profile = self._students.get_by_id(student_id)
        return self._schedule.saved(profile, notice_id) if profile else None


def reader_edition() -> str:
    """원문을 읽는 코드의 판. 고쳐서 배포하면 달라진다. 글이 달리 읽힌 것은 바뀐 것이 아니다."""
    code = b"".join(Path(str(m.__file__)).read_bytes() for m in _READERS)
    return hashlib.sha256(code).hexdigest()[:12]


def _is_due(change: DeadlineChange, now: datetime) -> bool:
    """아침 알림 때 보낸다. 새 마감이 오늘이나 내일이면 바로 보낸다."""
    end = end_of(change.after)
    if end and (last_day(end) - now.date()).days <= 1:
        return True
    morning = now.replace(hour=FIRST_HOUR, minute=0, second=0, microsecond=0)
    return datetime.fromisoformat(change.noticed_at) < morning
