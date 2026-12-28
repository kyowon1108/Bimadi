"""목록 응답. 바뀌지 않았으면 다시 보내지 않고, 같은 것을 거듭 만들지 않는다."""

from __future__ import annotations

import gzip
import hashlib
import json
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from dataclasses import dataclass

from fastapi import Request, Response

from app.domain.cache_stats import CacheStats

KEEP_S = 60.0  # 마감이 지났는지도 담겨 있어 오래 두지 않는다
MAX_REPLIES = 48


@dataclass(frozen=True, slots=True)
class Reply:
    """한 번 만들어 압축해 둔 응답."""

    packed: bytes
    tag: str

    @classmethod
    def of(cls, data: object) -> Reply:
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        tag = hashlib.sha256(body).hexdigest()[:20]
        return cls(gzip.compress(body, 6, mtime=0), f'W/"{tag}"')

    def respond(self, request: Request) -> Response:
        # 찜과 학과가 담겨 있어 브라우저에만 두고, 쓰기 전에 꼭 서버에 묻게 한다
        headers = {
            "ETag": self.tag,
            "Cache-Control": "private, no-cache",
            "Vary": "Cookie, Accept-Encoding",
        }
        known = {t.strip() for t in request.headers.get("if-none-match", "").split(",")}
        if self.tag in known:
            return Response(status_code=304, headers=headers)
        if "gzip" in request.headers.get("accept-encoding", "").lower():
            headers["Content-Encoding"] = "gzip"
            return Response(self.packed, media_type="application/json", headers=headers)
        return Response(
            gzip.decompress(self.packed), media_type="application/json", headers=headers
        )


class ReplyCache:
    """열쇠가 같으면 1분 동안 만들어 둔 응답을 준다. 오래 안 쓴 것부터 버린다."""

    def __init__(
        self,
        keep_s: float = KEEP_S,
        limit: int = MAX_REPLIES,
        *,
        stats: CacheStats | None = None,
    ) -> None:
        self._keep_s = keep_s
        self._limit = limit
        self._kept: OrderedDict[Hashable, tuple[float, Reply]] = OrderedDict()
        self._lock = threading.Lock()
        self._stats = stats or CacheStats()

    def get(self, key_now: Callable[[], Hashable], build: Callable[[], object]) -> Reply:
        key = key_now()
        with self._lock:
            found = self._kept.get(key)
            if found and time.monotonic() - found[0] < self._keep_s:
                self._kept.move_to_end(key)
                self._stats.hits += 1
                return found[1]
            self._stats.misses += 1
        started = time.perf_counter()
        reply = Reply.of(build())
        self._stats.built(time.perf_counter() - started)
        if key_now() != key:  # 만드는 사이에 찜하거나 공지가 바뀌었다. 옛 이름으로 두지 않는다
            return reply
        with self._lock:
            self._kept[key] = (time.monotonic(), reply)
            self._kept.move_to_end(key)
            while len(self._kept) > self._limit:
                self._kept.popitem(last=False)
        return reply
