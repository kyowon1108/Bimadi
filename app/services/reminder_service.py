"""마감 알림. 일정에 등록한 마감은 3일 전과 하루 전, 찜만 한 공지는 하루 전 아침에 한 번이다."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from app.adapters.db.push_repository import SqlitePushRepository
from app.adapters.push.web_push import PushResult, check_subscription
from app.domain.notice import DeadlineSpec, Notice
from app.domain.reminder import (
    REMIND_BEFORE_DAYS,
    SAVED_ONLY_DAYS,
    TURNED_ON,
    DueNotice,
    PushMessage,
    PushSubscription,
    compose,
    last_day,
)
from app.domain.student import StudentProfile
from app.ports.repositories import StudentRepository
from app.services.campus_services import ScheduleService

KST = ZoneInfo("Asia/Seoul")
FIRST_HOUR, LAST_HOUR = 9, 21  # 아침에 서버가 꺼져 있었으면 저녁까지 보낸다
LOOK_EVERY_S = 600.0
MAX_FAILS_A_DAY = 6
FAILS_IN_A_ROW = 5  # 알림 서버에 닿지 않는다. 이번에는 그만두고 10분 뒤에 다시 한다


class PushSender(Protocol):
    @property
    def public_key(self) -> str: ...

    def send(
        self, subscription: PushSubscription, message: PushMessage, keep_s: int = 3600
    ) -> PushResult: ...


class FollowUps(Protocol):
    """앞 단계를 마친 사람에게 남은 마감. 찜에는 신청했다고만 적혀 있어 따로 찾는다."""

    def due(self, profile: StudentProfile, now: datetime) -> list[DueNotice]: ...

    def finished(self, profile: StudentProfile) -> set[tuple[str, str, str]]: ...


class ReminderService:
    def __init__(
        self,
        students: StudentRepository,
        schedule: ScheduleService,
        devices: SqlitePushRepository,
        sender: PushSender,
        *,
        is_paused: Callable[[], bool] = lambda: False,
        now: Callable[[], datetime] = lambda: datetime.now(KST),
    ) -> None:
        self._is_paused = is_paused
        self._students = students
        self._schedule = schedule
        self._devices = devices
        self._sender = sender
        self._now = now
        self.follow_ups: FollowUps | None = None
        self._looked_at = 0.0
        self._fails: Counter[tuple[str, str]] = Counter()

    @property
    def public_key(self) -> str:
        return self._sender.public_key

    def is_on(self, profile: StudentProfile, endpoint: str) -> bool:
        return self._devices.owner_of(endpoint) == profile.id

    def turn_on(self, profile: StudentProfile, device: PushSubscription) -> bool:
        """켰다는 알림이 실제로 전해질 때만 켠다. 주소가 이상하면 BadSubscription."""
        check_subscription(device)
        if not self.is_on(profile, device.endpoint):
            if self._sender.send(device, TURNED_ON) is not PushResult.SENT:
                return False
            self._students.touch(profile.id)  # 쓰는 사람이다. 보관 기간을 오늘부터 다시 센다
        self._devices.save(profile.id, device, datetime.now(UTC).isoformat(timespec="seconds"))
        return True

    def turn_off(self, profile: StudentProfile, endpoint: str) -> bool:
        return self.is_on(profile, endpoint) and self._devices.remove(endpoint)

    def step(self) -> int:
        """10분에 한 번 살핀다. 알린 기기 수를 돌려준다."""
        now = self._now()
        if self._is_paused() or not FIRST_HOUR <= now.hour < LAST_HOUR:
            return 0
        if now.timestamp() - self._looked_at < LOOK_EVERY_S:
            return 0
        self._looked_at = now.timestamp()
        day = now.date().isoformat()
        self._fails = Counter({k: n for k, n in self._fails.items() if k[1] == day})
        sent = failed = 0
        near = self._schedule.notices_ending_on(
            {now.date() + timedelta(days=n) for n in REMIND_BEFORE_DAYS}
        )
        began = self._devices.students_who_began() if near and self.follow_ups else []
        for student_id in dict.fromkeys([*self._devices.students_who_saved(near), *began]):
            if self._is_paused():  # 보내는 도중에도 멈춘다
                return sent
            for result in self._remind(student_id, now):
                sent += result is PushResult.SENT
                failed = failed + 1 if result is PushResult.FAILED else 0
                if failed >= FAILS_IN_A_ROW:
                    return sent
        return sent

    def _remind(self, student_id: str, now: datetime) -> Iterator[PushResult]:
        """기기마다 따로 센다. 하나가 실패해도 다른 기기에 알린 것을 되풀이하지 않는다."""
        profile = self._students.get_by_id(student_id)
        due = self._due(profile, now) if profile else []
        if not due:
            return
        day = now.date().isoformat()
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        keep_s = int((midnight - now).total_seconds())  # 하루가 지나면 `내일`이 틀린 말이 된다
        for device in self._devices.devices_of(student_id):
            key = (device.endpoint, day)
            fresh = self._devices.not_yet_sent(device.endpoint, due)
            if not fresh or self._fails[key] >= MAX_FAILS_A_DAY:
                continue
            result = self._sender.send(device, compose(fresh), keep_s)
            if result is PushResult.SENT:
                self._devices.mark_sent(device.endpoint, student_id, fresh, day)
            elif result is PushResult.GONE:
                self._devices.remove(device.endpoint)
            else:
                self._fails[key] += 1
            yield result

    def unsent(self, now: datetime) -> Iterator[tuple[str, DueNotice]]:
        """오늘 알려야 하는데 아직 알리지 못한 `(기기, 마감)`. 보내지 않고 보기만 한다."""
        near = self._schedule.notices_ending_on(
            {now.date() + timedelta(days=n) for n in REMIND_BEFORE_DAYS}
        )
        began = self._devices.students_who_began() if near and self.follow_ups else []
        for student_id in dict.fromkeys([*self._devices.students_who_saved(near), *began]):
            profile = self._students.get_by_id(student_id)
            due = self._due(profile, now) if profile else []
            for device in self._devices.devices_of(student_id) if due else ():
                for one in self._devices.not_yet_sent(device.endpoint, due):
                    yield device.endpoint, one

    def rehearse(self, student_id: str) -> list[PushResult]:
        """가장 가까운 내 마감을 지금 알려 본다. 적어 두지 않아 진짜 알림은 제때 또 간다."""
        if (profile := self._students.get_by_id(student_id)) is None:
            return []
        local = self._now().replace(tzinfo=None)
        ahead = []
        for _, notice, deadline in self._schedule.open_deadlines(profile, local):
            end = deadline.parse_end_datetime()
            if end is not None and (days := (last_day(end) - local.date()).days) > 0:
                ahead.append(self._due_notice(notice, deadline, days))
        if not ahead:
            return []
        message = compose([min(ahead, key=lambda d: d.ends_at)])
        return [self._sender.send(d, message) for d in self._devices.devices_of(student_id)]

    def _due_notice(self, notice: Notice, deadline: DeadlineSpec, days_left: int) -> DueNotice:
        return DueNotice(
            notice.id,
            notice.title,
            deadline.ends_at,
            days_left,
            deadline.starts_at or "",
            self._schedule.copies_of(notice.id),
        )

    def _due(self, profile: StudentProfile, now: datetime) -> list[DueNotice]:
        this_morning = now.replace(hour=FIRST_HOUR, minute=0, second=0, microsecond=0)
        local = now.replace(tzinfo=None)  # 공지의 마감에는 시간대가 없다
        found: dict[tuple[str, str], DueNotice] = {}
        finished: set[tuple[str, str, str]] | None = None
        for saved, notice, deadline in self._schedule.open_deadlines(profile, local):
            end = deadline.parse_end_datetime()
            if end is None or _moment(saved.created_at) >= this_morning:
                continue  # 오늘 보고 찜한 것은 이미 안다
            days_left = (last_day(end) - local.date()).days
            if days_left in (REMIND_BEFORE_DAYS if saved.is_registered else SAVED_ONLY_DAYS):
                if finished is None:
                    finished = self.follow_ups.finished(profile) if self.follow_ups else set()
                if (notice.id, deadline.label, deadline.ends_at) in finished:
                    continue
                # 같은 날 끝나는 신청과 서류는 한 줄로 알린다
                found.setdefault(
                    (notice.id, last_day(end).isoformat()),
                    self._due_notice(notice, deadline, days_left),
                )
        out = list(found.values())
        if self.follow_ups is None:
            return out
        told = {(i, d.ends_on) for d in out for i in d.copies}
        ahead = self.follow_ups.due(profile, local)
        return out + [d for d in ahead if (d.notice_id, d.ends_on) not in told]


def _moment(raw: str) -> datetime:
    try:
        at = datetime.fromisoformat(raw)
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return at if at.tzinfo else at.replace(tzinfo=UTC)
