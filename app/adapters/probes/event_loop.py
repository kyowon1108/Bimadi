"""이벤트 루프가 얼마나 늦게 도는지(loop lag)와 스레드풀이 얼마나 찼는지. 루프 안에서 잰다."""

from __future__ import annotations

import asyncio
import contextlib

from anyio import to_thread

from app.domain.metrics import Gauge, Level, Reading

EVERY_S = 0.25
POOL_SIZE = 40  # anyio 스레드풀의 기본 크기. 이벤트 루프 밖에서는 물을 수 없다


class EventLoopProbe:
    """0.25초마다 깨어난다. 늦게 깨어난 만큼 다른 요청도 기다린 것이다."""

    def __init__(self, every_s: float = EVERY_S) -> None:
        self._every_s = every_s
        self._levels: dict[str, Level] = {}
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        """이벤트 루프 안에서 부른다."""
        self._task = asyncio.get_running_loop().create_task(self._run(), name="loop-probe")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        pool = to_thread.current_default_thread_limiter()
        while True:
            due = loop.time() + self._every_s
            await asyncio.sleep(self._every_s)
            seen = pool.statistics()
            levels = self._levels
            for name, value in (
                (Gauge.LOOP_LAG_MS, max(loop.time() - due, 0.0) * 1000),
                (Gauge.THREADS_BUSY, seen.borrowed_tokens),
                (Gauge.THREADS_WAITING, seen.tasks_waiting),
            ):
                if name in levels:
                    levels[name].add(Level.of(value))
                else:
                    levels[name] = Level.of(value)

    def read(self) -> Reading:
        levels, self._levels = self._levels, {}
        return Reading(levels=levels)
