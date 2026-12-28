"""보낼 알림이 있었는데 아무 기기에도 가지 않은 날을 찾는다. 읽기만 하고 보내지 않는다.

저녁에 기다리던 알림이 밤에도 그대로인지 본다. 그 사이에 알림을 켜거나 일정에 등록한 사람은
오늘 받을 차례가 없었으므로 저녁에 기다리던 것만 센다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime

from app.adapters.db.push_repository import SqlitePushRepository
from app.domain.card_doubts import Doubt
from app.domain.opening import OPENED_DAYS_LEFT
from app.services.follow_up_service import FollowUpService
from app.services.opening_service import OpeningService
from app.services.reminder_service import ReminderService


@dataclass(slots=True)
class _Waiting:
    """아직 가지 않은 알림 하나."""

    title: str
    copies: set[str]
    devices: set[str] = field(default_factory=set)


class SilentAlerts:
    def __init__(
        self,
        reminders: ReminderService,
        follow_ups: FollowUpService,
        openings: OpeningService,
        devices: SqlitePushRepository,
    ) -> None:
        self._reminders = reminders
        self._follow_ups = follow_ups
        self._openings = openings
        self._devices = devices

    def waiting(self, now: datetime) -> list[str]:
        """지금 한 기기에도 가지 않은 알림의 이름."""
        return [d.id for d in self.find(now)]

    def find(self, now: datetime) -> list[Doubt]:
        found: defaultdict[tuple[str, int], _Waiting] = defaultdict(lambda: _Waiting("", set()))
        for endpoint, due in self._reminders.unsent(now):
            one = found[due.notice_id, due.days_left]
            one.title = due.title
            one.copies |= {due.notice_id, *due.copies}
            one.devices.add(endpoint)
        for endpoint, opened in (*self._follow_ups.unsent(now), *self._openings.unsent()):
            one = found[opened.notice_id, OPENED_DAYS_LEFT]
            one.title = opened.title
            one.copies.add(opened.notice_id)
            one.devices.add(endpoint)
        day = now.date().isoformat()
        return [
            _doubt(notice_id, days_left, one, day)
            for (notice_id, days_left), one in found.items()
            if not self._was_heard(one.copies, days_left, day)
        ]

    def is_silent(self, doubt: Doubt) -> bool:
        """그 뒤에라도 갔으면 거짓. 마감 알림은 때를 놓치면 다시 가지 않는다."""
        _, notice_id, days_left = doubt.id.split("/")
        late = int(days_left) == OPENED_DAYS_LEFT
        return not (late and self._was_heard([notice_id], OPENED_DAYS_LEFT, doubt.day))

    def _was_heard(self, notice_ids: Collection[str], days_left: int, day: str) -> bool:
        """한 기기에라도 갔는가. 마감 알림은 오늘 것만, 새 공지 알림은 언제 갔든 센다."""
        since = "" if days_left == OPENED_DAYS_LEFT else day
        return self._devices.was_sent(notice_ids, days_left, since)


def _doubt(notice_id: str, days_left: int, one: _Waiting, day: str) -> Doubt:
    return Doubt(
        f"silent/{notice_id}/{days_left}",
        "silent",
        one.title,
        "발송 0건",
        day,
        f"/notice/?id={notice_id}",
    )
