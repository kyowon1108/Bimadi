"""휴대폰 알림. 밖으로 보내지 않고 모아 둔다."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.adapters.push.web_push import PushResult, check_subscription
from app.domain.reminder import PushMessage, PushSubscription
from app.services import campus_services

KST = ZoneInfo("Asia/Seoul")
# RFC 8291 5절의 예시
P256DH = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
HOST = "https://fcm.googleapis.com/fcm/send/"


def device(name: str = "a") -> PushSubscription:
    return PushSubscription(HOST + name, P256DH, AUTH)


def device_body(name: str = "a") -> dict[str, object]:
    """브라우저가 `/api/v1/push/subscription`에 보내는 것."""
    return {"endpoint": HOST + name, "keys": {"p256dh": P256DH, "auth": AUTH}}


class FakeSender:
    public_key = "key"

    def __init__(self) -> None:
        self.sent: list[tuple[str, PushMessage]] = []
        self.answer = PushResult.SENT
        self.answers: dict[str, PushResult] = {}
        self.keep_s = 0

    def send(self, device: PushSubscription, message: PushMessage, keep_s: int = 0) -> PushResult:
        check_subscription(device)
        name = device.endpoint.removeprefix(HOST)
        self.sent.append((name, message))
        self.keep_s = keep_s
        return self.answers.get(name, self.answer)


def remind_at(client: TestClient, monkeypatch: pytest.MonkeyPatch, moment: str) -> int:
    """그때가 되어 마감을 알린다. 몇 건을 보냈는지 준다."""
    now = datetime.fromisoformat(moment).replace(tzinfo=KST)
    monkeypatch.setattr(campus_services, "_now_kst", lambda: now.replace(tzinfo=None))
    reminders = client.app.state.container.reminders  # type: ignore[attr-defined]
    reminders._now, reminders._looked_at = lambda: now, 0.0
    return reminders.step()
