"""오늘 처음 온 사람인지 가린다. 알아볼 수 없는 값으로 바꿔 메모리에만 두고 날마다 버린다."""

from __future__ import annotations

import hashlib
import secrets

MAX_VISITORS = 50_000  # 메모리를 지킨다. 넘으면 더 세지 않는다


class VisitorCounter:
    def __init__(self) -> None:
        self._day = ""
        self._salt = b""
        self._seen: set[bytes] = set()

    def start_day(self, day: str) -> None:
        """날이 바뀌면 어제 것을 소금째 버린다. 어제 온 사람인지 더는 알 수 없다."""
        if day != self._day:
            self._day, self._salt, self._seen = day, secrets.token_bytes(32), set()

    def is_new(self, day: str, who: bytes) -> bool:
        self.start_day(day)
        mark = hashlib.blake2b(who, key=self._salt, digest_size=8).digest()
        if mark in self._seen or len(self._seen) >= MAX_VISITORS:
            return False
        self._seen.add(mark)
        return True
