"""알림을 보낸 결과를 센다. 어느 기기로 보냈는지는 보지 않는다."""

from __future__ import annotations

import threading
from collections import Counter as Tally

from app.adapters.push.web_push import PushResult, WebPushSender
from app.domain.metrics import Counter, Reading
from app.domain.reminder import PushMessage, PushSubscription

_NAMES = {
    PushResult.SENT: Counter.PUSH_SENT,
    PushResult.FAILED: Counter.PUSH_FAILED,
    PushResult.GONE: Counter.PUSH_GONE,
}


class CountingPushSender:
    """진짜로 보내는 것을 감싸 결과만 센다."""

    def __init__(self, sender: WebPushSender) -> None:
        self._sender = sender
        self._lock = threading.Lock()
        self._seen: Tally[str] = Tally()

    @property
    def public_key(self) -> str:
        return self._sender.public_key

    def send(
        self, subscription: PushSubscription, message: PushMessage, keep_s: int = 3600
    ) -> PushResult:
        result = self._sender.send(subscription, message, keep_s)
        with self._lock:
            self._seen[_NAMES[result]] += 1
        return result

    def read(self) -> Reading:
        with self._lock:
            seen, self._seen = self._seen, Tally()
        return Reading(dict(seen))
