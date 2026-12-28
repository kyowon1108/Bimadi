"""브라우저 알림 보내기 (RFC 8030, 8188, 8291, 8292). 내용은 받는 기기만 풀 수 있게 잠근다."""

from __future__ import annotations

import base64
import binascii
import json
import os
import time
from collections.abc import Callable
from enum import StrEnum
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.domain.reminder import PushMessage, PushSubscription

RECORD_SIZE = 4096
TIMEOUT_S = 8.0
TOKEN_LIFE_S = 6 * 3600
MAX_ENDPOINT = 1024
_P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
# 기기가 알려 준 주소로 서버가 요청을 보낸다. 브라우저 회사의 알림 서버만 받는다
_HOSTS = frozenset({"fcm.googleapis.com", "jmt17.google.com"})
_HOST_ENDS = (".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")


class PushResult(StrEnum):
    SENT = "sent"
    GONE = "gone"  # 기기에서 알림을 껐거나 앱을 지웠다
    FAILED = "failed"


class BadSubscription(ValueError):
    """브라우저가 만든 것이 아니거나 모르는 알림 서버의 주소다."""


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def unb64url(text: str) -> bytes:
    try:
        return base64.b64decode(
            text.rstrip("=") + "=" * (-len(text.rstrip("=")) % 4), altchars=b"-_", validate=True
        )
    except (binascii.Error, ValueError) as exc:
        raise BadSubscription("열쇠를 읽을 수 없습니다.") from exc


def _public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def _hkdf(length: int, salt: bytes, info: bytes, secret: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def _device_key(subscription: PushSubscription) -> ec.EllipticCurvePublicKey:
    raw = unb64url(subscription.p256dh)
    if len(raw) != 65:
        raise BadSubscription("열쇠의 길이가 다릅니다.")
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    except ValueError as exc:
        raise BadSubscription("열쇠가 맞지 않습니다.") from exc


def check_subscription(subscription: PushSubscription) -> None:
    url = subscription.endpoint
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError as exc:
        raise BadSubscription("주소가 맞지 않습니다.") from exc
    known = host in _HOSTS or host.endswith(_HOST_ENDS)
    plain = url.isascii() and url.isprintable() and " " not in url and "\\" not in url
    if (
        len(url) > MAX_ENDPOINT
        or not plain
        or parts.scheme != "https"
        or port not in {None, 443}
        or parts.username is not None
        or not known
        or parts.fragment
        or (host in _HOSTS and parts.query)  # 덧붙인 글자로 한 기기를 여럿으로 등록하지 못하게 한다
    ):
        raise BadSubscription("알 수 없는 알림 서버입니다.")
    _device_key(subscription)
    if len(unb64url(subscription.auth)) != 16:
        raise BadSubscription("열쇠의 길이가 다릅니다.")


def encrypt(
    plain: bytes,
    subscription: PushSubscription,
    *,
    sender: ec.EllipticCurvePrivateKey | None = None,
    salt: bytes | None = None,
) -> bytes:
    """aes128gcm 한 덩어리. `sender`와 `salt`는 시험에서만 정해 준다."""
    device = _device_key(subscription)
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    sender_public = _public_bytes(sender.public_key())
    shared = sender.exchange(ec.ECDH(), device)
    info = b"WebPush: info\x00" + _public_bytes(device) + sender_public
    secret = _hkdf(32, unb64url(subscription.auth), info, shared)
    key = _hkdf(16, salt, b"Content-Encoding: aes128gcm\x00", secret)
    nonce = _hkdf(12, salt, b"Content-Encoding: nonce\x00", secret)
    sealed = AESGCM(key).encrypt(nonce, plain + b"\x02", None)
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(sender_public)]) + sender_public
    return header + sealed


class ServerIdentity:
    """알림 서버에 우리가 누구인지 밝히는 열쇠(VAPID).

    로그인 쿠키의 비밀값에서 만들어 내므로 따로 보관할 비밀값이 늘지 않는다.
    """

    def __init__(self, secret: str, contact: str) -> None:
        seed = _hkdf(48, b"bimadi", b"web push identity v1", secret.encode("utf-8"))
        number = int.from_bytes(seed, "big") % (_P256_ORDER - 1) + 1
        self._key = ec.derive_private_key(number, ec.SECP256R1())
        self._contact = contact
        self.public_key = b64url(_public_bytes(self._key.public_key()))

    def authorization(self, endpoint: str, now: float) -> str:
        parts = urlsplit(endpoint)
        claims = {
            "aud": f"{parts.scheme}://{parts.netloc}",
            "exp": int(now) + TOKEN_LIFE_S,
            "sub": self._contact,
        }
        head = b64url(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
        body = f"{head}.{b64url(json.dumps(claims).encode())}"
        r, s = decode_dss_signature(self._key.sign(body.encode("ascii"), ec.ECDSA(hashes.SHA256())))
        signature = b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        return f"vapid t={body}.{signature}, k={self.public_key}"


class WebPushSender:
    def __init__(
        self,
        identity: ServerIdentity,
        *,
        transport: httpx.BaseTransport | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._identity = identity
        self._client = httpx.Client(
            transport=transport, timeout=TIMEOUT_S, follow_redirects=False, trust_env=False
        )
        self._now = now

    @property
    def public_key(self) -> str:
        return self._identity.public_key

    def send(
        self, subscription: PushSubscription, message: PushMessage, keep_s: int = 3600
    ) -> PushResult:
        """기기가 꺼져 있으면 알림 서버가 `keep_s`초까지 들고 있다가 전해 준다."""
        try:
            check_subscription(subscription)
        except BadSubscription:
            return PushResult.GONE
        plain = json.dumps(message.to_dict(), ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": self._identity.authorization(subscription.endpoint, self._now()),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(keep_s),
            "Urgency": "normal",
        }
        try:
            reply = self._client.post(
                subscription.endpoint, content=encrypt(plain, subscription), headers=headers
            )
        except httpx.HTTPError as exc:
            print(f"[push] 보내지 못했다: {type(exc).__name__}", flush=True)
            return PushResult.FAILED
        if reply.is_success:
            return PushResult.SENT
        if reply.status_code in {404, 410}:
            return PushResult.GONE
        print(f"[push] 알림 서버의 답: {reply.status_code}", flush=True)
        return PushResult.FAILED
