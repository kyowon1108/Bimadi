"""서버를 재는 값의 이름과 한 번 읽은 묶음. 이름은 Prometheus의 관례를 따른다."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.histogram import Histogram

# SQLite 트랜잭션과 잠금 기다림(밀리초). 대부분 1ms 아래라 더 잘게 나눈다
DB_BOUNDS_MS = (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000)


class Counter:
    """쌓이는 값. 1분마다 그동안 늘어난 만큼만 적는다."""

    SHED = "shed"  # 그림과 스크립트까지 모두
    SHED_FILES = "shed_files"
    IMAGE_BUSY = "image_busy"  # 학교 그림을 받는 줄이 길어 다음에 오라고 한 것
    SHED_BY_UVICORN = "shed_uvicorn"
    TOO_MANY = "http_429"
    EXCEPTIONS = "exceptions"
    CPU_SECONDS = "cpu_s"
    CPU_PERIODS = "cpu_periods"
    CPU_THROTTLED_PERIODS = "cpu_throttled"
    GC_PAUSE_MS = "gc_pause_ms"
    GC_RUNS = "gc_runs"
    AI_OK = "ai_ok"
    AI_FAILED = "ai_failed"
    AI_INPUT = "ai_input"
    AI_OUTPUT = "ai_output"
    PUSH_SENT = "push_sent"
    PUSH_FAILED = "push_failed"
    PUSH_GONE = "push_gone"
    CRAWL_OK = "crawl_ok"
    CRAWL_FAILED = "crawl_failed"


class Gauge:
    """그때그때의 값. 1분 동안의 최대와 평균을 적는다."""

    LOOP_LAG_MS = "loop_lag_ms"
    THREADS_BUSY = "pool_busy"
    THREADS_WAITING = "pool_waiting"
    CONNECTIONS = "connections"
    RSS_MB = "rss_mb"
    FDS = "fds"
    OS_THREADS = "os_threads"
    GC_PAUSE_MS = "gc_pause_max_ms"
    DB_MB = "db_mb"
    WAL_MB = "wal_mb"
    DISK_FREE = "disk_free"  # 0에서 1


class Timing:
    DB_TRANSACTION = "db_tx"
    DB_LOCK_WAIT = "db_lock"


def cache_hits(name: str) -> str:
    return f"cache_hit:{name}"


def cache_misses(name: str) -> str:
    return f"cache_miss:{name}"


def cache_build_ms(name: str) -> str:
    return f"cache_build_ms:{name}"


@dataclass(slots=True)
class Level:
    """게이지 하나의 최대와 평균."""

    peak: float
    total: float
    count: int = 1

    @classmethod
    def of(cls, value: float) -> Level:
        return cls(value, value)

    @property
    def mean(self) -> float:
        return self.total / self.count

    def add(self, other: Level) -> None:
        self.peak = max(self.peak, other.peak)
        self.total += other.total
        self.count += other.count


@dataclass(slots=True)
class Reading:
    """재는 것(probe) 하나가 지난번에 읽은 뒤로 본 것. 더하면 더 긴 동안의 것이 된다."""

    counters: dict[str, float] = field(default_factory=dict)
    levels: dict[str, Level] = field(default_factory=dict)
    timings: dict[str, Histogram] = field(default_factory=dict)

    def add(self, other: Reading) -> None:
        for name, value in other.counters.items():
            if value:
                self.counters[name] = self.counters.get(name, 0.0) + value
        for name, level in other.levels.items():
            if name in self.levels:
                self.levels[name].add(level)
            else:
                self.levels[name] = Level(level.peak, level.total, level.count)
        for name, timing in other.timings.items():
            if name in self.timings:
                self.timings[name].add(timing)
            else:
                self.timings[name] = Histogram(timing.bounds, list(timing.counts))

    def counter(self, name: str) -> float:
        return self.counters.get(name, 0.0)

    def peak(self, name: str) -> float | None:
        level = self.levels.get(name)
        return level.peak if level else None

    def mean(self, name: str) -> float | None:
        level = self.levels.get(name)
        return level.mean if level else None

    def percentile(self, name: str, share: float) -> float | None:
        timing = self.timings.get(name)
        return timing.percentile(share) if timing else None
