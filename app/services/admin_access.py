"""운영자가 맞는지 본다. 토큰은 서버의 환경 변수에만 있고 브라우저에는 짧은 표만 준다."""

from __future__ import annotations

import hashlib
import hmac

from app.adapters.auth.kakao_oauth import SessionTokenCodec

SESSION_SECONDS = 2 * 60 * 60
_OWNER = "admin"


class AdminAccess:
    def __init__(self, admin_token: str, session_secret: str) -> None:
        self._token = admin_token.encode("utf-8")
        # 학생 쿠키와 열쇠를 나눈다. 토큰을 바꾸면 나가 있던 표도 모두 못 쓴다
        key = hmac.new(session_secret.encode("utf-8"), b"admin:" + self._token, hashlib.sha256)
        self._codec = SessionTokenCodec(key.hexdigest())

    @property
    def configured(self) -> bool:
        return bool(self._token)

    def matches(self, given: str) -> bool:
        """길이도 드러나지 않게 요약값끼리 상수 시간으로 견준다."""
        mine = hashlib.sha256(self._token).digest()
        theirs = hashlib.sha256(given.encode("utf-8")).digest()
        return hmac.compare_digest(mine, theirs) and self.configured

    def issue(self) -> str:
        return self._codec.sign(_OWNER, SESSION_SECONDS)

    def knows(self, session: str | None) -> bool:
        return self.configured and self._codec.verify(session) == _OWNER
