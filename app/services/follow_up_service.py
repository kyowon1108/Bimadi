"""등록하거나 신청한 뒤에 남은 단계를 알린다. 서류 마감이 다가오거나, 다음 공지가 올라왔을 때다."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.adapters.db.push_repository import SqlitePushRepository
from app.domain.opening import SEEN_LATE_DAYS, Opened
from app.domain.reminder import REMIND_BEFORE_DAYS, DueNotice, last_day
from app.domain.student import StudentProfile
from app.ports.repositories import StudentRepository
from app.services.campus_services import NoticeFeedService, ScheduleService
from app.services.opening_service import (
    FIRST_HOUR,
    LAST_HOUR,
    MAX_FAILS,
    RETRY_S,
    OpeningService,
)
from app.services.term_service import TermService

KST = ZoneInfo("Asia/Seoul")


class FollowUpService:
    def __init__(
        self,
        term: TermService,
        schedule: ScheduleService,
        openings: OpeningService,
        feed: NoticeFeedService,
        students: StudentRepository,
        devices: SqlitePushRepository,
        *,
        is_paused: Callable[[], bool] = lambda: False,
        now: Callable[[], datetime] = lambda: datetime.now(KST),
    ) -> None:
        self._is_paused = is_paused
        self._term = term
        self._schedule = schedule
        self._openings = openings
        self._feed = feed
        self._students = students
        self._devices = devices
        self._now = now
        self._seen: object = None
        self._rest_until: dict[str, float] = {}
        self._fails: Counter[tuple[str, str]] = Counter()

    def due(self, profile: StudentProfile, now: datetime) -> list[DueNotice]:
        """앞 단계를 마친 일에서 지금 단계의 마감. 하루만 여는 신청은 열리기 전에 알린다."""
        out = []
        for begun in self._term.begun(profile):
            at = begun.steps.current()
            step = begun.steps.steps[at] if at >= 0 else None
            period = step.period if step and step.waits_for_day else None
            if step is None or period is None or not period.notice_id or not period.ends_at:
                continue
            days_left = (last_day(_end(period.ends_at)) - now.date()).days
            if days_left in REMIND_BEFORE_DAYS:
                copies = self._schedule.copies_of(period.notice_id)
                title = f"{begun.name} {step.title}"
                out.append(
                    DueNotice(
                        period.notice_id,
                        title,
                        period.ends_at,
                        days_left,
                        period.starts_at,
                        copies,
                    )
                )
        return out

    def finished(self, profile: StudentProfile) -> set[tuple[str, str, str]]:
        return self._term.finished(profile)

    def step(self) -> int:
        """기다리던 다음 공지가 올라왔는지 본다. 알린 사람 수를 돌려준다."""
        now = self._now()
        if self._is_paused() or not FIRST_HOUR <= now.hour < LAST_HOUR:
            return 0
        waiting = self._devices.students_who_wait()
        # 공지 목록은 뒤에서 새로 고친다. 저장된 것이 아니라 실제로 읽는 목록의 판을 본다
        state = (self._feed.version(None), now.date(), tuple(waiting.items()))
        if not waiting or state == self._seen:
            return 0
        told, settled = 0, True
        for student_id in waiting:
            if self._is_paused():  # 보내는 도중에도 멈춘다
                settled = False
                break
            if now.timestamp() < self._rest_until.get(student_id, 0.0):
                settled = False
                continue
            profile = self._students.get_by_id(student_id)
            for opened in self._opened(profile, now) if profile else ():
                if not self._openings.has_new(student_id, opened):
                    continue
                told += self._openings.tell(student_id, opened)
                if self._openings.has_new(student_id, opened):  # 닿지 않은 기기가 남았다
                    self._fails[student_id, opened.notice_id] += 1
                    if self._fails[student_id, opened.notice_id] < MAX_FAILS:
                        self._rest_until[student_id] = now.timestamp() + RETRY_S
                        settled = False
        self._seen = state if settled else None
        return told

    def unsent(self, now: datetime) -> Iterator[tuple[str, Opened]]:
        """기다리던 다음 공지가 올라왔는데 아직 알리지 못한 `(기기, 공지)`."""
        for student_id in self._devices.students_who_wait():
            profile = self._students.get_by_id(student_id)
            for opened in self._opened(profile, now) if profile else ():
                for device in self._devices.devices_of(student_id):
                    if self._devices.not_yet_sent(device.endpoint, [opened.as_sent()]):
                        yield device.endpoint, opened

    def _opened(self, profile: StudentProfile, now: datetime) -> list[Opened]:
        """찜하거나 신청한 뒤에 올라온 것만. 그 전 것은 그때 이미 화면에 보였다."""
        oldest = (now.date() - timedelta(days=SEEN_LATE_DAYS)).isoformat()
        out = []
        for begun in self._term.awaiting(profile):
            since = max(oldest, _day_in_seoul(begun.since))
            at = begun.steps.current()
            for step in begun.steps.steps[at:] if at >= 0 else ():
                news = step.news
                if news and not step.done_at and news.posted_at[:10] >= since:
                    out.append(Opened(news.id, news.title, news.posted_at))
        return out


def _end(ends_at: str) -> datetime:
    return datetime.fromisoformat(ends_at if len(ends_at) > 10 else f"{ends_at}T23:59")


def _day_in_seoul(at: str) -> str:
    when = datetime.fromisoformat(at)
    aware = when if when.tzinfo else when.replace(tzinfo=UTC)
    return aware.astimezone(KST).date().isoformat()
