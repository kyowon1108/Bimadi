"""기다리던 공지가 올라오면 한 번 알린다."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from app.adapters.db.push_repository import SqlitePushRepository
from app.adapters.db.watch_repository import SqliteWatchRepository
from app.adapters.push.web_push import PushResult
from app.domain.notice import Notice
from app.domain.opening import Opened, Watch, find_opened, same_series
from app.domain.series import series_key
from app.domain.student import StudentProfile
from app.ports.repositories import NoticeRepository, StudentRepository
from app.services.past_service import PastNoticeService
from app.services.pauses import Gap
from app.services.reminder_service import PushSender

KST = ZoneInfo("Asia/Seoul")
FIRST_HOUR, LAST_HOUR = 8, 22  # 자는 시간에는 보내지 않는다
KEEP_S = 24 * 3600
RETRY_S = 1800.0  # 알림 서버에 닿지 않으면 그 사람은 30분 뒤에 다시 한다
MAX_FAILS = 48


class OpeningService:
    def __init__(
        self,
        watches: SqliteWatchRepository,
        students: StudentRepository,
        past: PastNoticeService,
        notices: NoticeRepository,
        devices: SqlitePushRepository,
        sender: PushSender,
        *,
        is_paused: Callable[[], bool] = lambda: False,
        gaps: Callable[[], Sequence[Gap]] = tuple,
        now: Callable[[], datetime] = lambda: datetime.now(KST),
    ) -> None:
        """`gaps`는 알림을 멈춰 두었던 때들."""
        self._is_paused = is_paused
        self._gaps = gaps
        self._watches = watches
        self._students = students
        self._past = past
        self._notices = notices
        self._devices = devices
        self._sender = sender
        self._now = now
        self._seen: object = None
        self._rest_until: dict[str, float] = {}
        self._fails: Counter[str] = Counter()

    def ids_of(self, profile: StudentProfile) -> list[str]:
        """화면에 보이는 예상 가운데 기다리는 것. 받을 기기가 없으면 켜진 것이 아니다."""
        if not self._devices.devices_of(profile.id):
            return []
        mine = self._watches.of(profile.id)
        return [
            u.last.id
            for u in self._past.expected()
            if any(self._is_same(w, u.last.id, series_key(u.last.title)) for w in mine)
        ]

    def start(self, profile: StudentProfile, upcoming_id: str) -> bool:
        """`미리 챙길 일정`에 보이는, 해마다 올라오는 공지만 기다릴 수 있다."""
        found = next((u for u in self._past.expected() if u.last.id == upcoming_id), None)
        key = series_key(found.last.title) if found else ""
        if found is None or not key:
            return False
        self._students.touch(profile.id)  # 쓰는 사람이다. 보관 기간을 오늘부터 다시 센다
        if not any(self._is_same(w, upcoming_id, key) for w in self._watches.of(profile.id)):
            since, expected = self._now().isoformat(), found.expected_on.isoformat()
            self._watches.add(Watch(profile.id, upcoming_id, key, since, expected))
        return True

    def stop(self, profile: StudentProfile, upcoming_id: str) -> None:
        found = next((u for u in self._past.expected() if u.last.id == upcoming_id), None)
        key = series_key(found.last.title) if found else ""
        for watch in self._watches.of(profile.id):
            if self._is_same(watch, upcoming_id, key):
                self._watches.remove(watch)

    @staticmethod
    def _is_same(watch: Watch, upcoming_id: str, key: str) -> bool:
        """날이 지나면 같은 공지를 대표하는 지난 공지가 바뀐다. 이름으로도 견준다."""
        return watch.id == upcoming_id or bool(key) and same_series(watch.name_key, key)

    def step(self) -> int:
        """공지나 기다림이 바뀌었을 때만 견준다. 알린 사람 수를 돌려준다."""
        now = self._now()
        if self._is_paused() or not FIRST_HOUR <= now.hour < LAST_HOUR:
            return 0
        waiting = self._watches.with_devices()
        state = (self._notices.revision(), tuple(waiting))
        if not waiting or state == self._seen:
            return 0
        live = self._live()
        told: set[str] = set()
        unsent = False
        for watch in waiting:
            opened = find_opened(watch, live)
            if opened is None:
                continue
            if self._is_paused():  # 보내는 도중에도 멈춘다
                unsent = True
                break
            if now.timestamp() < self._rest_until.get(watch.student_id, 0.0):
                unsent = True
            elif self.tell(watch.student_id, opened):
                self._watches.remove(watch)
                told.add(watch.student_id)
                self._rest_until.pop(watch.student_id, None)
            else:
                unsent = True
                self._rest_until[watch.student_id] = now.timestamp() + RETRY_S
        self._seen = None if unsent else state
        return len(told)

    def unsent(self) -> Iterator[tuple[str, Opened]]:
        """기다리던 공지가 올라왔는데 아직 알리지 못한 `(기기, 공지)`."""
        live = self._live()
        for watch in self._watches.with_devices():
            opened = find_opened(watch, live)
            for device in self._devices.devices_of(watch.student_id) if opened else ():
                if opened and self._devices.not_yet_sent(device.endpoint, [opened.as_sent()]):
                    yield device.endpoint, opened

    def _live(self) -> list[Opened]:
        """알릴 수 있는 공지. 알림을 멈춘 동안 신청이 끝난 것은 다시 켜도 알리지 않는다."""
        gaps = self._gaps()
        return [
            Opened(n.id, n.title, n.posted_at)
            for n in self._notices.list_cards()
            if not n.is_ad and not _closed_within(n, gaps)
        ]

    def has_new(self, student_id: str, opened: Opened) -> bool:
        """아직 이 공지를 알리지 않은 기기가 있는가."""
        devices = self._devices.devices_of(student_id)
        return any(self._devices.not_yet_sent(d.endpoint, [opened.as_sent()]) for d in devices)

    def tell(self, student_id: str, opened: Opened) -> bool:
        """한 기기에라도 전해졌거나 더 해 볼 것이 없으면 참이다."""
        record = opened.as_sent()
        reached = failed = False
        for device in self._devices.devices_of(student_id):
            if not self._devices.not_yet_sent(device.endpoint, [record]):
                reached = True
                continue
            # 먼저 적고 보낸다. 보낸 뒤에 적다가 멈추면 같은 알림이 되풀이된다
            day = self._now().date().isoformat()
            if not self._devices.mark_sent(device.endpoint, student_id, [record], day):
                reached = True  # 같은 때 다른 쪽이 먼저 알렸다
                continue
            result = self._sender.send(device, opened.message(), KEEP_S)
            if result is PushResult.SENT:
                reached = True
            elif result is PushResult.GONE:
                self._devices.remove(device.endpoint)
            else:
                failed = True
                self._devices.unmark_sent(device.endpoint, record)
        if reached or not failed:
            self._fails.pop(student_id, None)
            return reached
        self._fails[student_id] += 1
        return self._fails[student_id] >= MAX_FAILS


def _closed_within(notice: Notice, gaps: Sequence[Gap]) -> bool:
    """멈출 때는 신청할 수 있었는데 다시 켤 때는 끝난 공지."""
    return any(
        notice.is_closed(until.replace(tzinfo=None))
        and not notice.is_closed(since.replace(tzinfo=None))
        for since, until in gaps
    )
