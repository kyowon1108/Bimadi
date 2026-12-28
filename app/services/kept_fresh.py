"""만드는 데 오래 걸리는 값을 들고 있다가, 자료가 바뀌면 다시 만든다."""

from __future__ import annotations

import sys
import threading
import time
import traceback
from collections.abc import Callable, Hashable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from app.domain.cache_stats import CacheStats

# 느린 NAS에서도 한 번 만드는 데 몇 초다. 이만큼 넘으면 끝나지 않는 것으로 보고 다음 일을 보낸다
HUNG_S = 60.0


@dataclass(frozen=True, slots=True, eq=False)
class _Turn:
    name: str
    began: float
    thread: int


class Turns:
    """뒤에서 만드는 일은 한 번에 하나만 한다.

    공지가 바뀌면 홈, 예정, 답, 검색을 모두 다시 만드는데, 함께 돌면 그동안 온 학생의 요청이 그
    수만큼 밀린다. 다만 하나가 끝나지 않으면 나머지가 영영 옛 값이라 `hung_s`까지만 기다린다.
    끝나지 않는 일은 멈출 길이 없어 그대로 두고, 부른 쪽이 같은 일을 또 시작하지 않는다. 그래서
    겹쳐도 만드는 것의 가짓수를 넘지 않는다.
    """

    def __init__(self, hung_s: float = HUNG_S) -> None:
        self._hung_s = hung_s
        self._free = threading.Condition()
        self._now: _Turn | None = None
        self._hung: set[_Turn] = set()

    @contextmanager
    def turn(self, name: str) -> Iterator[None]:
        with self._free:
            while (ahead := self._now) is not None:
                left = ahead.began + self._hung_s - time.monotonic()
                if left > 0:
                    self._free.wait(left)
                    continue
                self._hung.add(ahead)
                self._now = None
                late = f"{ahead.name}: {self._hung_s:g}초를 넘겨 {name}부터 만든다"
                print(f"[fresh] {late}. {_where(ahead.thread)}", flush=True)
            mine = self._now = _Turn(name, time.monotonic(), threading.get_ident())
        try:
            yield
        finally:
            with self._free:
                if self._now is mine:
                    self._now = None
                self._hung.discard(mine)
                self._free.notify_all()

    def longest_s(self) -> float:
        """지금 만들고 있는 것 가운데 가장 오래된 것이 걸린 시간. 없으면 0."""
        with self._free:
            running = [*self._hung, *([self._now] if self._now else [])]
        return max((time.monotonic() - turn.began for turn in running), default=0.0)


def _where(thread: int) -> str:
    """멈춘 자리. 서버를 다시 켜면 까닭이 사라지므로 적어 둔다."""
    frame = sys._current_frames().get(thread)
    stack = traceback.extract_stack(frame)[-3:] if frame else []
    return " < ".join(f"{f.filename.rsplit('/', 1)[-1]}:{f.lineno}" for f in reversed(stack))


TURNS = Turns()


class KeptFresh[T]:
    """`behind`이면 새로 만드는 동안 옛 값으로 답해 학생이 기다리지 않는다."""

    def __init__(self, name: str, *, behind: bool = False, rest_s: float = 0.0) -> None:
        """`rest_s`는 한 번 만든 뒤 쉬는 시간. 자료가 잇달아 바뀔 때 계산만 하지 않게 한다."""
        self._name = name
        self._behind = behind
        self._rest_s = rest_s
        self._kept: tuple[Hashable, int, T] | None = None
        self._busy = False
        self._rest_until = 0.0
        self._lock = threading.Lock()
        self.stats = CacheStats()

    def get(self, key: Hashable, build: Callable[[], T]) -> T:
        return self.versioned(key, build)[1]

    def versioned(self, key: Hashable, build: Callable[[], T]) -> tuple[int, T]:
        """(몇 번째로 만든 값인지, 값)."""
        with self._lock:
            if self._kept is not None and self._kept[0] == key:
                self.stats.hits += 1
            else:
                self.stats.misses += 1
            if self._kept is None or (self._kept[0] != key and not self._behind):
                self._keep(key, self._timed(build))
            elif self._kept[0] != key and not self._busy and time.monotonic() >= self._rest_until:
                self._busy = True
                try:
                    threading.Thread(target=self._rebuild, args=(key, build), daemon=True).start()
                except RuntimeError:  # 스레드를 더 만들 수 없다. 다음에 다시 한다
                    self._busy = False
            assert self._kept is not None
            return self._kept[1], self._kept[2]

    def _timed(self, build: Callable[[], T]) -> T:
        started = time.perf_counter()
        value = build()
        self.stats.built(time.perf_counter() - started)
        return value

    def _keep(self, key: Hashable, value: T) -> None:
        self._kept = (key, self._kept[1] + 1 if self._kept else 1, value)

    def _rebuild(self, key: Hashable, build: Callable[[], T]) -> None:
        try:
            with TURNS.turn(self._name):
                value = self._timed(build)
            with self._lock:
                self._keep(key, value)
        except Exception as exc:  # 옛 값으로 계속 답한다
            print(f"[{self._name}] 다시 만들지 못했다: {type(exc).__name__}", flush=True)
        finally:
            self._rest_until = time.monotonic() + self._rest_s
            self._busy = False
