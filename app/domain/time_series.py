"""한 동안의 접속과 서버 상태에서 그래프의 점을 뽑는다. 이름이 화면의 시리즈 이름이다."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence

from app.domain.metrics import Counter, Gauge, Timing, cache_build_ms, cache_hits, cache_misses
from app.domain.traffic import Traffic

CACHES = ("reply", "feed", "forecast", "search")

type Read = Callable[[Traffic], float | None]


def _per_second(read: Callable[[Traffic], float]) -> Read:
    return lambda t: read(t) / t.up_seconds if t.up_seconds else None


def _share(part: Callable[[Traffic], float], whole: Callable[[Traffic], float]) -> Read:
    return lambda t: part(t) / whole(t) if whole(t) else None


def _count(name: str) -> Callable[[Traffic], float]:
    return lambda t: t.server.counter(name)


def _peak(name: str) -> Read:
    return lambda t: t.server.peak(name)


def _mean(name: str) -> Read:
    return lambda t: t.server.mean(name)


def _db(name: str, share: float) -> Read:
    return lambda t: t.server.percentile(name, share)


def _latency(share: float) -> Read:
    return lambda t: t.timings.percentile(share)


def _shed(t: Traffic) -> float:
    """일부러 준 503. 그림을 받는 줄이 길어 준 것도 여기에 보인다."""
    names = (Counter.SHED, Counter.SHED_BY_UVICORN, Counter.IMAGE_BUSY)
    return sum(t.server.counter(name) for name in names)


def _broken(t: Traffic) -> float:
    """돌려보낸 것을 뺀 5xx."""
    return t.failed - t.server.counter(Counter.SHED) + t.server.counter(Counter.SHED_FILES)


def _requests(t: Traffic) -> float:
    """uvicorn이 앱에 넘기기 전에 거절한 것까지 넣은 요청."""
    return t.requests + t.server.counter(Counter.SHED_BY_UVICORN)


def _errors(t: Traffic) -> float:
    return t.failed + t.server.counter(Counter.SHED_BY_UVICORN)


SERIES: dict[str, Read] = {
    "rps": _per_second(lambda t: t.requests),
    "rps_2xx": _per_second(lambda t: t.statuses[0]),
    "rps_3xx": _per_second(lambda t: t.statuses[1]),
    "rps_4xx": _per_second(lambda t: t.statuses[2]),
    "rps_5xx": _per_second(lambda t: t.statuses[3]),
    "page_views": lambda t: float(sum(t.pages.values())),
    "visitors": lambda t: float(t.visitors),
    "files": _per_second(lambda t: t.files),
    "p50": _latency(0.50),
    "p95": _latency(0.95),
    "p99": _latency(0.99),
    "error_share": _share(_errors, _requests),
    "client_error_share": _share(lambda t: t.refused, lambda t: t.requests),
    "count_5xx": _broken,
    "count_4xx": lambda t: t.refused - t.server.counter(Counter.TOO_MANY),
    "count_429": _count(Counter.TOO_MANY),
    "count_shed": _shed,
    "exceptions": _count(Counter.EXCEPTIONS),
    "in_flight": lambda t: float(t.peak),
    "connections": _peak(Gauge.CONNECTIONS),
    "loop_lag_max": _peak(Gauge.LOOP_LAG_MS),
    "loop_lag_avg": _mean(Gauge.LOOP_LAG_MS),
    "pool_busy": _peak(Gauge.THREADS_BUSY),
    "pool_waiting": _peak(Gauge.THREADS_WAITING),
    "cpu_cores": _per_second(_count(Counter.CPU_SECONDS)),
    "cpu_throttled": _share(_count(Counter.CPU_THROTTLED_PERIODS), _count(Counter.CPU_PERIODS)),
    "rss_mb": lambda t: t.memory_mb or None,
    "gc_pause_max": _peak(Gauge.GC_PAUSE_MS),
    "gc_pause_rate": _per_second(_count(Counter.GC_PAUSE_MS)),
    "fds": _peak(Gauge.FDS),
    "os_threads": _peak(Gauge.OS_THREADS),
    "db_mb": _peak(Gauge.DB_MB),
    "wal_mb": _peak(Gauge.WAL_MB),
    "disk_free": _mean(Gauge.DISK_FREE),
    "db_tx_p95": _db(Timing.DB_TRANSACTION, 0.95),
    "db_tx_p50": _db(Timing.DB_TRANSACTION, 0.50),
    "db_lock_p95": _db(Timing.DB_LOCK_WAIT, 0.95),
    "db_tx_rate": _per_second(
        lambda t: (
            t.server.timings[Timing.DB_TRANSACTION].total
            if Timing.DB_TRANSACTION in t.server.timings
            else 0
        )
    ),
    **{
        f"hit_{name}": _share(
            _count(cache_hits(name)),
            lambda t, name=name: (
                t.server.counter(cache_hits(name)) + t.server.counter(cache_misses(name))
            ),
        )
        for name in CACHES
    },
    **{f"build_{name}": _count(cache_build_ms(name)) for name in CACHES},
    "crawl_ok": _count(Counter.CRAWL_OK),
    "crawl_failed": _count(Counter.CRAWL_FAILED),
    "ai_ok": _count(Counter.AI_OK),
    "ai_failed": _count(Counter.AI_FAILED),
    "ai_input": _count(Counter.AI_INPUT),
    "ai_output": _count(Counter.AI_OUTPUT),
    "push_sent": _count(Counter.PUSH_SENT),
    "push_failed": _count(Counter.PUSH_FAILED),
    "push_gone": _count(Counter.PUSH_GONE),
}


# 비율이 아니라 센 수인 것. 점이 맡은 동안보다 긴 묶음을 빌려 오면 그만큼 나눈다
COUNTS = frozenset(
    name for name in SERIES if name.startswith(("count_", "build_", "crawl_", "ai_", "push_"))
) | {"page_views", "visitors", "exceptions"}


def columns(blocks: Sequence[Traffic | None], step_s: float) -> dict[str, list[float | None]]:
    """시리즈마다 점 하나씩. 서버가 꺼져 있던 때는 None이라 선이 끊긴다."""
    parts = [(b, step_part(b, step_s)) if b and b.up_seconds else None for b in blocks]
    return {
        name: [p and _short(read(p[0]), p[1] if name in COUNTS else 1.0) for p in parts]
        for name, read in SERIES.items()
    }


def step_part(block: Traffic, step_s: float) -> float:
    """10초를 그리는데 가진 것이 1분의 값뿐이면 6분의 1이다."""
    return min(step_s / block.up_seconds, 1.0) if block.up_seconds else 1.0


def _short(value: float | None, part: float) -> float | None:
    """소수를 줄여 답을 작게 한다."""
    return float(f"{value * part:.4g}") if value else value


def total(parts: Iterable[Traffic]) -> Traffic:
    whole = Traffic()
    for part in parts:
        whole.add(part)
    return whole
