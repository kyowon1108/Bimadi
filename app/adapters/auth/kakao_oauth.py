"""카카오 OAuth 2.0 어댑터 및 서명된 세션 토큰 유틸."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import httpx

from app.config import AppConfig
from app.ports.gateways import OAuthProviderGateway


class KakaoOAuthAdapter(OAuthProviderGateway):
    """카카오 표준 OAuth 2.0 인가 코드 교환 및 프로필 조회."""

    AUTH_URL = "https://kauth.kakao.com/oauth/authorize"
    TOKEN_URL = "https://kauth.kakao.com/oauth/token"
    USER_ME_URL = "https://kapi.kakao.com/v2/user/me"

    def __init__(self, config: AppConfig) -> None:
        self._client_id = config.kakao_client_id
        self._client_secret = config.kakao_client_secret

    @property
    def configured(self) -> bool:
        return bool(self._client_id)

    def build_authorize_url(self, state: str, redirect_uri: str) -> str:
        params = {
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "state": state,
        }
        return f"{self.AUTH_URL}?{urlencode(params)}"

    def exchange_code_and_fetch_profile(self, code: str, redirect_uri: str) -> tuple[str, str]:
        data = {
            "grant_type": "authorization_code",
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "code": code,
        }
        if self._client_secret:
            data["client_secret"] = self._client_secret

        with httpx.Client(timeout=10.0) as client:
            tok_resp = client.post(self.TOKEN_URL, data=data)
            tok_resp.raise_for_status()
            access_token = tok_resp.json()["access_token"]

            me_resp = client.get(
                self.USER_ME_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            me_resp.raise_for_status()
            payload = me_resp.json()

        kakao_id = str(payload["id"])
        profile = (
            (payload.get("kakao_account") or {}).get("profile") or payload.get("properties") or {}
        )
        nickname = str(profile.get("nickname") or "")[:32]
        return kakao_id, nickname


SESSION_SECONDS = 30 * 24 * 60 * 60


class SessionTokenCodec:
    """HMAC-SHA256 기반 HttpOnly 세션 쿠키 서명·검증."""

    def __init__(self, secret: str) -> None:
        self._key = secret.encode("utf-8")

    def sign(self, student_id: str, ttl_seconds: int = SESSION_SECONDS) -> str:
        payload = {"sid": student_id, "exp": int(time.time()) + ttl_seconds}
        body = (
            base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8"))
            .decode("ascii")
            .rstrip("=")
        )
        sig = hmac.new(self._key, body.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{body}.{sig}"

    def seconds_left(self, token: str) -> int:
        """`verify`를 지난 표가 앞으로 쓸 수 있는 시간."""
        body = token.rsplit(".", 1)[0]
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return int(payload["exp"]) - int(time.time())

    def verify(self, token: str | None) -> str | None:
        if not token or "." not in token:
            return None
        body, sig = token.rsplit(".", 1)
        expected = hmac.new(self._key, body.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        try:
            padded = body + "=" * (-len(body) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
            if int(payload.get("exp", 0)) < int(time.time()):
                return None
            sid = str(payload.get("sid") or "")
            return sid or None
        except (ValueError, UnicodeDecodeError):
            return None
