"""캐시 하나의 성적. 캐시가 스스로 세고 관리자 화면이 읽는다."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class CacheStats:
    hits: int = 0
    misses: int = 0
    build_ms: float = 0.0

    def built(self, took_s: float) -> None:
        self.build_ms += took_s * 1000
