"""고정 구간에 센 값의 분포. 합쳐도 백분위가 맞는다."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(slots=True)
class Histogram:
    bounds: tuple[float, ...]  # 칸마다 위쪽 끝. 마지막 칸은 이보다 큰 것이다
    counts: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.counts:
            self.counts = [0] * (len(self.bounds) + 1)

    @classmethod
    def from_sparse(cls, bounds: tuple[float, ...], sparse: Mapping[str, int]) -> Histogram:
        found = cls(bounds)
        for i, count in sparse.items():
            found.counts[int(i)] = count
        return found

    def sparse(self) -> dict[int, int]:
        return {i: n for i, n in enumerate(self.counts) if n}

    @property
    def total(self) -> int:
        return sum(self.counts)

    def record(self, value: float) -> None:
        self.counts[bisect_left(self.bounds, value)] += 1

    def add(self, other: Histogram) -> None:
        self.counts = [a + b for a, b in zip(self.counts, other.counts, strict=True)]

    def percentile(self, share: float) -> float | None:
        """`share`가 0.95면 스물 가운데 열아홉이 이 값 안에 든다."""
        total = self.total
        if not total:
            return None
        rank, before = share * total, 0
        for i, count in enumerate(self.counts[:-1]):
            if count and before + count >= rank:
                low = self.bounds[i - 1] if i else 0.0
                return low + (self.bounds[i] - low) * (rank - before) / count
            before += count
        return float(self.bounds[-1])
