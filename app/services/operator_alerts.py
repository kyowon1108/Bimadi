"""서비스가 멈추거나 AI가 막히면 운영자의 휴대폰으로 알린다.

관리자 화면에서 만든 1회용 링크를 휴대폰에서 열면 그 카카오 계정이 운영자가 된다.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections.abc import Callable
from enum import StrEnum
from typing import Protocol

from app.adapters.db.operator_repository import SqliteOperatorRepository
from app.adapters.db.push_repository import SqlitePushRepository
from app.adapters.push.web_push import PushResult
from app.domain.reminder import PushMessage, PushSubscription
from app.domain.student import StudentProfile

CODE_LIFE_S = 600.0
# 알림에는 이 주소만 싣는다. 관리자 문의 주소는 운영자로 로그인한 브라우저에만 알려 준다
TODAY = "/operator/today"
KEEP_S = 12 * 3600
# 사람이 움직여야 풀리는 것만. 잠깐 느려진 것까지 보내면 알림을 끄게 된다
WHAT_TO_DO = {
    "CrawlerStale": "1시간 넘게 새 공지를 받지 못했어요. 중계 서버와 학교 홈페이지를 확인하세요.",
    "AIFailing": "새 공지를 읽지 못하고 있어요. Anthropic 잔액과 키를 확인하세요.",
    "AIDailyCap": "오늘 쓸 수 있는 AI 호출이 거의 찼어요.",
    "RebuildHung": "새 공지가 화면에 나오지 않고 있어요. 서버를 다시 켜세요.",
    "JobFailing": "되풀이하는 작업이 세 번 넘게 실패했어요.",
    "High5xxRate": "학생 화면에서 오류가 나고 있어요.",
    "HighMemory": "메모리가 거의 찼어요. 곧 다시 켜질 수 있어요.",
    "DiskAlmostFull": "디스크가 거의 찼어요.",
}


class Sender(Protocol):
    def send(
        self, subscription: PushSubscription, message: PushMessage, keep_s: int = 3600
    ) -> PushResult: ...


class Paired(StrEnum):
    DONE = "done"
    NEEDS_ACCOUNT = "needs_account"
    NEEDS_DEVICE = "needs_device"
    EXPIRED = "expired"


def _mark(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


class OperatorAlerts:
    def __init__(
        self,
        operators: SqliteOperatorRepository,
        devices: SqlitePushRepository,
        sender: Sender,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._operators = operators
        self._devices = devices
        self._sender = sender
        self._clock = clock

    def new_code(self) -> str:
        code = secrets.token_urlsafe(24)
        self._operators.offer(_mark(code), self._clock() + CODE_LIFE_S)
        return code

    def pair(self, code: str, student: StudentProfile | None) -> Paired:
        """잇지 못한 까닭은 번호가 맞을 때만 알려 준다."""
        mark, now = _mark(code), self._clock()
        if not self._operators.is_offered(mark, now):
            return Paired.EXPIRED
        if student is None or student.auth_mode != "kakao":
            return Paired.NEEDS_ACCOUNT
        if not self._devices.devices_of(student.id):
            return Paired.NEEDS_DEVICE
        if not self._operators.claim(mark, now, student.id):
            return Paired.EXPIRED
        self._send("경고를 이 기기로 보내요", "수집이나 AI가 멈추면 알려 드려요.", "operator")
        return Paired.DONE

    def device_count(self) -> int:
        """0이면 아직 잇지 않았거나, 그 계정이 알림을 껐다."""
        student_id = self._operators.student_id()
        return len(self._devices.devices_of(student_id)) if student_id else 0

    @property
    def student_id(self) -> str:
        return self._operators.student_id()

    def is_operator(self, student: StudentProfile | None) -> bool:
        """아직 잇지 않았으면 이어 둔 이름이 비어 있다. 빈 것끼리 같다고 보지 않는다."""
        ours = self._operators.student_id()
        return bool(ours) and student is not None and student.id == ours

    def unpair(self) -> None:
        self._operators.forget()

    def tell(self, name: str, title: str, firing: bool) -> None:
        """5초마다 도는 감시를 붙잡지 않게 따로 보낸다."""
        if name not in WHAT_TO_DO:
            return
        head = f"비마디 경고: {title}" if firing else f"비마디 정상: {title}"
        body = WHAT_TO_DO[name] if firing else "다시 정상으로 돌아왔어요."
        threading.Thread(
            target=self._send, args=(head, body, f"operator-{name}"), daemon=True
        ).start()

    def notify(self, title: str, body: str, tag: str) -> bool:
        """감시 규칙 말고 따로 도는 일이 운영자에게 알린다. 한 대라도 받았으면 참."""
        return self._send(f"비마디 {title}", body, tag)

    def _send(self, title: str, body: str, tag: str) -> bool:
        was_heard = False
        try:
            student_id = self._operators.student_id()
            for device in self._devices.devices_of(student_id) if student_id else ():
                result = self._sender.send(device, PushMessage(title, body, TODAY, tag), KEEP_S)
                was_heard |= result is PushResult.SENT
                if result is PushResult.GONE:
                    self._devices.remove(device.endpoint)
        except Exception as error:  # 알리지 못해도 감시와 서비스는 돈다
            print(f"[alert] 운영자에게 보내지 못했다: {type(error).__name__}", flush=True)
        return was_heard
