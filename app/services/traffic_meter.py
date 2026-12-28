"""접속을 메모리에서 세고 1분마다 한 번 적는다. 요청마다 DB를 열지 않는다.

메모리에서는 10초 칸에 담는다. 칸이 여섯 모여 1분이 끝나면 한 줄로 합쳐 적고, 방금 지난 15분은
10초 칸 그대로 들고 있어 최근을 자세히 볼 수 있다.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from app.domain.metrics import Gauge, Reading
from app.domain.traffic import KEEP_MINUTES, Seen, Traffic
from app.ports.traffic import TrafficRepository
from app.services.visitor_counter import VisitorCounter

KST = ZoneInfo("Asia/Seoul")
SLOT_S = 10
SLOTS_A_MINUTE = 60 // SLOT_S
RECENT_SLOTS = 16 * SLOTS_A_MINUTE
MAX_WAITING = 60 * SLOTS_A_MINUTE  # DB에 적지 못하는 동안 들고 있는 칸
MAX_PAUSE_S = 60.0  # 이보다 오래 멈췄다 깨어나면 그동안은 켜져 있던 것으로 치지 않는다


class TrafficMeter:
    def __init__(
        self,
        repo: TrafficRepository,
        visitors: VisitorCounter,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._repo = repo
        self._visitors = visitors
        self._clock = clock
        self._in_flight = 0
        self._waiting: dict[int, Traffic] = {}
        self._recent: dict[int, Traffic] = {}
        self._up_until = clock()
        self._lock = threading.Lock()  # 세는 동안. 아주 짧다
        self._saving = threading.Lock()  # 적거나 읽는 동안. 같은 분을 두 번 세지 않게 한다

    @property
    def in_flight(self) -> int:
        return self._in_flight

    def enter(self) -> None:
        with self._lock:
            self._in_flight += 1
            tally = self._slot(self._clock())
            if self._in_flight > tally.peak:
                tally.peak = self._in_flight

    def leave(self) -> None:
        with self._lock:
            try:
                self._slot(self._clock())  # 칸이 바뀐 사이에 처리 중이던 수도 남긴다
            finally:
                self._in_flight -= 1

    def note(self, seen: Seen) -> None:
        """끝난 요청을 센다. 답을 보내지 못하고 끊긴 요청은 부르지 않는다."""
        with self._lock:
            now = self._clock()
            tally = self._slot(now)
            tally.record(seen)
            if seen.who:
                tally.visitors += self._visitors.is_new(_day_of(now), seen.who)

    def absorb(self, reading: Reading) -> None:
        """서버의 상태를 지금 칸에 더한다."""
        with self._lock:
            tally = self._slot(self._clock())
            tally.server.add(reading)
            tally.memory_mb = max(tally.memory_mb, reading.peak(Gauge.RSS_MB) or 0.0)

    def _slot(self, now: float) -> Traffic:
        slot = int(now // SLOT_S)
        tally = self._waiting.get(slot)
        if tally is None:
            tally = self._waiting[slot] = Traffic(peak=self._in_flight)
        return tally

    def _note_uptime(self, now: float) -> None:
        """켜져 있던 시간을 칸마다 적는다. 아무도 오지 않은 때도 칸이 생겨 꺼진 때와 구별된다."""
        since, self._up_until = self._up_until, now
        if not 0 < now - since <= MAX_PAUSE_S:
            return
        while since < now:
            until = min((since // SLOT_S + 1) * SLOT_S, now)
            self._slot(since).up_seconds += until - since
            since = until

    def step(self) -> bool:
        """끝난 분을 적는다. 적었으면 참."""
        return self._write(int(self._clock() // 60))

    def close(self) -> None:
        """서버를 끌 때. 아직 안 끝난 분도 적고, 다시 켜지면 이어서 더한다."""
        self._write(int(self._clock() // 60) + 1)

    def _write(self, before: int) -> bool:
        with self._saving:
            with self._lock:
                now = self._clock()
                self._visitors.start_day(_day_of(now))
                self._note_uptime(now)
                ended = before * SLOTS_A_MINUTE
                done = {s: self._waiting.pop(s) for s in sorted(self._waiting) if s < ended}
            if not done:
                return False
            try:
                self._repo.save(_by_minute(done), forget_before=int(now // 60) - KEEP_MINUTES)
            except Exception:
                self._put_back(done)
                raise
            oldest = int(now // SLOT_S) - RECENT_SLOTS
            self._recent = {s: t for s, t in _joined(self._recent, done).items() if s > oldest}
            return True

    def _put_back(self, unsaved: dict[int, Traffic]) -> None:
        with self._lock:
            for slot, tally in unsaved.items():
                if late := self._waiting.pop(slot, None):
                    tally.add(late)
                self._waiting[slot] = tally
            for slot in sorted(self._waiting)[:-MAX_WAITING]:
                del self._waiting[slot]

    def _copies(self, since: int) -> dict[int, Traffic]:
        """아직 적지 않은 칸의 사본."""
        with self._lock:
            self._note_uptime(self._clock())
            found = {}
            for slot, tally in self._waiting.items():
                if slot >= since:
                    found[slot] = Traffic()
                    found[slot].add(tally)
            return found

    def recent(self, seconds: float) -> Traffic:
        """방금 지난 동안을 합친 값. DB를 열지 않는다. `steady` 안에서는 부르지 않는다."""
        first = int((self._clock() - seconds) // SLOT_S) + 1
        with self._saving:
            slots = _joined(self._recent, self._copies(first))
        whole = Traffic()
        for slot, tally in slots.items():
            if slot >= first:
                whole.add(tally)
        return whole

    @contextmanager
    def steady(self) -> Iterator[tuple[dict[int, Traffic], dict[int, Traffic]]]:
        """(아직 적지 않은 분, 최근 10초 칸). 이 안에서 DB를 읽으면 빠지거나 겹치는 분이 없다."""
        with self._saving:
            waiting = self._copies(0)
            yield _by_minute(waiting), _joined(self._recent, waiting)


def _joined(old: dict[int, Traffic], new: dict[int, Traffic]) -> dict[int, Traffic]:
    """끝에서 적은 칸에 조금 더 쌓였으면 둘을 더한다. 받은 것은 고치지 않는다."""
    found = old | new
    for slot in old.keys() & new.keys():
        found[slot] = Traffic()
        found[slot].add(old[slot])
        found[slot].add(new[slot])
    return found


def _by_minute(slots: dict[int, Traffic]) -> dict[int, Traffic]:
    found: dict[int, Traffic] = {}
    for slot, tally in sorted(slots.items()):
        found.setdefault(slot // SLOTS_A_MINUTE, Traffic()).add(tally)
    return found


def _day_of(now: float) -> str:
    return datetime.fromtimestamp(now, KST).date().isoformat()
