"""만들어 둔 답을 얼마나 다시 썼는지와 새로 만드는 데 걸린 시간."""

from __future__ import annotations

from collections.abc import Mapping

from app.domain.cache_stats import CacheStats
from app.domain.metrics import Reading, cache_build_ms, cache_hits, cache_misses


class CacheProbe:
    def __init__(self, caches: Mapping[str, CacheStats]) -> None:
        self._caches = caches
        self._last = {name: (0, 0, 0.0) for name in caches}

    def read(self) -> Reading:
        counters: dict[str, float] = {}
        for name, stats in self._caches.items():
            now = (stats.hits, stats.misses, stats.build_ms)
            last, self._last[name] = self._last[name], now
            counters[cache_hits(name)] = now[0] - last[0]
            counters[cache_misses(name)] = now[1] - last[1]
            counters[cache_build_ms(name)] = now[2] - last[2]
        return Reading(counters)
