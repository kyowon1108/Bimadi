"""접속을 센 값. 누가 왔는지는 모르고 숫자만 다룬다."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from app.domain.histogram import Histogram
from app.domain.metrics import Counter, Reading

# 걸린 시간을 나눠 담는 구간의 위쪽 끝(밀리초). 마지막 칸은 10초를 넘긴 것이다
BOUNDS_MS = (
    *(1, 2, 3, 5, 7, 10, 15, 20, 30, 50, 70, 100),
    *(150, 200, 300, 500, 700, 1000, 1500, 2000, 3000, 5000, 10000),
)
UNMATCHED = "(unmatched)"  # 없는 주소와 문 앞에서 돌려보낸 요청. 주소를 그대로 적지 않는다
SHED = "(shed)"  # 넘쳐서 받지 않은 요청
KEEP_MINUTES = 14 * 24 * 60


class Kind(StrEnum):
    API = "api"
    PAGE = "page"
    FILE = "file"  # 그림과 스크립트. 가벼워서 요청 수와 걸린 시간에는 넣지 않는다


@dataclass(frozen=True, slots=True)
class Seen:
    """끝난 요청 하나. `name`은 주소 틀이나 화면의 경로이고, 학생이 친 글자는 들어가지 않는다."""

    kind: Kind
    name: str
    status: int
    took_ms: float
    method: str = "GET"
    who: bytes = b""  # 화면을 열었을 때만. 방문자를 세고 바로 버린다
    shed: bool = False
    busy: bool = False  # 그림을 받는 줄이 길어 503을 준 것. 고장이 아니다


@dataclass(slots=True)
class RouteTally:
    count: int = 0
    failed: int = 0
    refused: int = 0
    total_ms: float = 0.0
    timings: Histogram = field(default_factory=lambda: Histogram(BOUNDS_MS))

    def add(self, other: RouteTally) -> None:
        self.count += other.count
        self.failed += other.failed
        self.refused += other.refused
        self.total_ms += other.total_ms
        self.timings.add(other.timings)


@dataclass(slots=True)
class Traffic:
    """얼마 동안의 접속과 서버 상태. 더하면 더 긴 동안의 것이 된다."""

    up_seconds: float = 0.0  # 이 가운데 서버가 켜져 있던 시간
    requests: int = 0
    statuses: list[int] = field(default_factory=lambda: [0, 0, 0, 0])  # 2xx, 3xx, 4xx, 5xx
    files: int = 0
    visitors: int = 0  # 그날 처음 온 사람만
    peak: int = 0
    memory_mb: float = 0.0
    timings: Histogram = field(default_factory=lambda: Histogram(BOUNDS_MS))
    routes: dict[str, RouteTally] = field(default_factory=dict)
    pages: dict[str, int] = field(default_factory=dict)
    server: Reading = field(default_factory=Reading)

    @property
    def refused(self) -> int:
        return self.statuses[2]

    @property
    def failed(self) -> int:
        return self.statuses[3]

    def record(self, seen: Seen) -> None:
        if seen.busy:
            self._count(Counter.IMAGE_BUSY)
            return
        if seen.shed:
            self._count(Counter.SHED)
        if seen.kind is Kind.FILE:  # 돌려보낸 파일도 요청 수와 오류율에는 넣지 않는다
            if seen.shed:
                self._count(Counter.SHED_FILES)
            else:
                self.files += 1
            return
        self.requests += 1
        group = min(max(seen.status // 100, 2), 5) - 2
        self.statuses[group] += 1
        if seen.status == 429:
            self._count(Counter.TOO_MANY)
        route = f"{seen.method} {seen.name}"
        tally = self.routes.get(route)
        if tally is None:
            tally = self.routes[route] = RouteTally()
        tally.count += 1
        tally.refused += group == 2
        tally.failed += group == 3
        if not seen.shed:  # 바로 돌려보낸 것까지 넣으면 넘칠 때 오히려 빨라 보인다
            self.timings.record(seen.took_ms)
            tally.total_ms += seen.took_ms
            tally.timings.record(seen.took_ms)
        if seen.kind is Kind.PAGE and seen.status == 200:
            self.pages[seen.name] = self.pages.get(seen.name, 0) + 1

    def _count(self, name: str) -> None:
        self.server.counters[name] = self.server.counters.get(name, 0.0) + 1

    def add(self, other: Traffic) -> None:
        self.up_seconds += other.up_seconds
        self.requests += other.requests
        self.statuses = [a + b for a, b in zip(self.statuses, other.statuses, strict=True)]
        self.files += other.files
        self.visitors += other.visitors
        self.peak = max(self.peak, other.peak)
        self.memory_mb = max(self.memory_mb, other.memory_mb)
        self.timings.add(other.timings)
        for name, tally in other.routes.items():
            if name not in self.routes:
                self.routes[name] = RouteTally()
            self.routes[name].add(tally)
        for name, count in other.pages.items():
            self.pages[name] = self.pages.get(name, 0) + count
        self.server.add(other.server)
