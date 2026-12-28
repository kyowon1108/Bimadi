"""밖에서 오는 요청을 거르는 문지기. 횟수, 본문 크기, 보안 머리글을 맡는다."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from starlette.middleware.gzip import GZipMiddleware

from app.adapters.ai.fix_folder import MOST_BYTES

MAX_BODY_BYTES = 64 * 1024
MAX_URL_BYTES = 4096
BODY_TIMEOUT_S = 15.0
MAX_IN_FLIGHT_PER_CLIENT = 120
STATIC_FILES = (".webp", ".png", ".ico", ".js", ".css", ".txt", ".webmanifest", ".woff2")
MINUTE = 60
HOUR = 3600

SECURITY_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    (
        b"content-security-policy",
        b"frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'",
    ),
    (b"strict-transport-security", b"max-age=2592000"),
    # 학교 공지를 옮겨 보여 주는 비공식 서비스라 검색 결과에는 나오지 않게 한다
    (b"x-robots-tag", b"noindex"),
)


class RateLimiter:
    """정해진 시간 동안의 횟수를 주소별로 센다.

    주소는 켤 때마다 바뀌는 열쇠로 알아볼 수 없게 바꿔 메모리에만 둔다.
    """

    def __init__(
        self, *, max_keys: int = 10_000, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._max_keys = max_keys
        self._clock = clock
        self._lock = threading.Lock()
        self._sweep_at = 0.0
        self._salt = secrets.token_bytes(32)
        self._windows: OrderedDict[tuple[str, bytes], tuple[float, int, int]] = OrderedDict()

    def hit(self, rule: str, client: str, limit: int, window: int) -> int:
        """허용하면 0, 넘었으면 다시 해도 되는 때까지 남은 초."""
        digest = hashlib.blake2b(client.encode("utf-8"), key=self._salt, digest_size=16).digest()
        key, now = (rule, digest), self._clock()
        with self._lock:
            started, count, _ = self._windows.pop(key, (now, 0, window))
            if now - started >= window:
                started, count = now, 0
            self._windows[key] = (started, count + 1, window)
            if now >= self._sweep_at or len(self._windows) > self._max_keys:
                self._sweep(now)
        return 0 if count < limit else max(1, int(started + window - now))

    def _sweep(self, now: float) -> None:
        self._sweep_at = now + MINUTE
        for key in [k for k, (at, _, span) in self._windows.items() if now - at >= span]:
            del self._windows[key]
        while len(self._windows) > self._max_keys:
            self._windows.popitem(last=False)


def client_key(host: str) -> str:
    """IPv6은 한 사람이 주소를 많이 갖는다. 앞 64비트를 한 사람으로 본다."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host or "unknown"
    if address.version == 6:
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network((address, 64), strict=False).network_address)
    return str(address)


_ADMIN_SCREENS = (
    "overview",
    "inbox",
    "upkeep",
    "answers",
    "notices",
    "fixes",
    "pauses",
    "deadline-ids",
)
_FIXES = "/api/v1/admin/fixes/"


def rule_for(method: str, path: str) -> tuple[str, int, int] | None:
    """(이름, 횟수, 초). 학교 와이파이는 여럿이 한 주소를 쓰므로 넉넉하게 잡는다."""
    if not path.startswith("/api/"):
        # 그림과 스크립트는 파일을 그대로 보내 가볍다. 만들어 보내는 화면만 센다
        is_file = path.startswith("/_next/") or path.lower().endswith(STATIC_FILES)
        return None if path == "/healthz" or is_file else ("page", 1200, MINUTE)
    if path.startswith(tuple(f"/api/v1/admin/{name}" for name in _ADMIN_SCREENS)):
        return "admin-screen", 120, MINUTE  # 들어온 뒤에 되풀이해 읽고 의견을 확인하는 곳
    if path.startswith("/api/v1/admin/"):
        return "admin", 20, MINUTE
    if path.startswith("/api/v1/auth/kakao/"):
        return "kakao", 200, MINUTE
    if path.endswith("/view"):
        return "image", 3000, MINUTE
    if path.startswith(("/api/v1/questions", "/api/v1/answers")):
        return "questions", 600, MINUTE
    if method in {"GET", "HEAD"}:
        return "read", 1800, MINUTE
    return "write", 300, MINUTE


class RequestGuard:
    """모든 요청 앞에 서는 ASGI 미들웨어."""

    def __init__(self, app: Any, *, limiter: RateLimiter, max_import_bytes: int) -> None:
        self._app = app
        self._limiter = limiter
        self._gzip = GZipMiddleware(app, minimum_size=1000, compresslevel=5)
        self._max_import = max_import_bytes
        self._in_flight: dict[str, int] = {}

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        started = False

        async def send_with_headers(message: dict[str, Any]) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                sent = {name.lower() for name, _ in message.get("headers", [])}
                message["headers"] = [
                    *message.get("headers", []),
                    *(h for h in SECURITY_HEADERS if h[0] not in sent),
                ]
            await send(message)

        path = scope["path"]
        headers = dict(scope["headers"])
        if (
            len(scope.get("raw_path") or b"") + len(scope.get("query_string") or b"")
            > MAX_URL_BYTES
        ):
            await _reply(send_with_headers, 414, "주소가 너무 깁니다.")
            return
        # 다른 사이트가 방문자 모르게 로그아웃이나 저장을 시키지 못하게 한다
        if scope["method"] not in {"GET", "HEAD", "OPTIONS"} and (
            headers.get(b"sec-fetch-site") == b"cross-site"
        ):
            await _reply(send_with_headers, 403, "다른 사이트에서 보낸 요청입니다.")
            return

        client = client_key((scope.get("client") or ("", 0))[0])
        rule = rule_for(scope["method"], path)
        if rule:
            wait = self._limiter.hit(rule[0], client, rule[1], rule[2])
            if wait:
                await _reply(send_with_headers, 429, "요청이 많아요. 잠시 뒤 다시 해 주세요.", wait)
                return

        limit = MAX_BODY_BYTES
        if path == "/api/v1/admin/import":
            limit = self._max_import
        elif path.startswith(_FIXES):
            limit = MOST_BYTES
        length = headers.get(b"content-length", b"")
        if length.isdigit() and int(length) > limit:
            await _reply(send_with_headers, 413, "보낸 내용이 너무 큽니다.")
            return

        received, body_done = 0, False
        loop = asyncio.get_running_loop()
        # 자료 넣기는 토큰을 가진 운영자만 쓰고 크다. 시간을 넉넉히 준다
        allowed_s = BODY_TIMEOUT_S * 20 if limit == self._max_import else BODY_TIMEOUT_S
        body_deadline = loop.time() + allowed_s

        async def limited_receive() -> dict[str, Any]:
            nonlocal received, body_done
            if body_done:
                return await receive()
            try:
                message = await asyncio.wait_for(receive(), max(0.0, body_deadline - loop.time()))
            except TimeoutError:
                raise _BodyTooSlow from None
            if message["type"] == "http.request":
                body_done = not message.get("more_body", False)
                received += len(message.get("body", b""))
                if received > limit:
                    raise _BodyTooLarge
            return message

        # 큰 그림을 느리게 받는 요청이 쌓이지 않게 한다. 화면과 API는 막지 않는다
        counted = path.endswith("/view")
        if counted and self._in_flight.get(client, 0) >= MAX_IN_FLIGHT_PER_CLIENT:
            await _reply(send_with_headers, 429, "요청이 많아요. 잠시 뒤 다시 해 주세요.", 5)
            return
        if counted:
            self._in_flight[client] = self._in_flight.get(client, 0) + 1
        try:
            app = self._gzip if _is_text(path) else self._app
            await app(scope, limited_receive, send_with_headers)
        except _BodyTooLarge:
            if not started:
                await _reply(send_with_headers, 413, "보낸 내용이 너무 큽니다.")
        except _BodyTooSlow:
            if not started:
                await _reply(send_with_headers, 408, "요청이 끊겼습니다.")
        finally:
            if counted:
                left = self._in_flight[client] - 1
                if left:
                    self._in_flight[client] = left
                else:
                    del self._in_flight[client]


class _BodyTooLarge(Exception):
    """길이를 밝히지 않고 보낸 본문이 한도를 넘었다."""


class _BodyTooSlow(Exception):
    """본문을 정해진 시간 안에 다 보내지 않았다."""


def _is_text(path: str) -> bool:
    """이미 압축된 그림과 글꼴은 다시 압축하지 않는다."""
    if path.startswith("/api/"):
        return not path.endswith("/view")
    name = path.rsplit("/", 1)[-1]
    return "." not in name or name.rsplit(".", 1)[-1] in {"html", "js", "css", "json", "txt", "svg"}


async def _reply(send: Any, status: int, detail: str, retry_after: int = 0) -> None:
    body = json.dumps({"detail": detail}, ensure_ascii=False).encode("utf-8")
    headers = [
        (b"content-type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(body)).encode("ascii")),
        (b"cache-control", b"no-store"),
    ]
    if retry_after:
        headers.append((b"retry-after", str(retry_after).encode("ascii")))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})
