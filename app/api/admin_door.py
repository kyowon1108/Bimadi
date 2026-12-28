"""관리자 화면은 따로 연 포트로만 들어온다. 누구나 오는 포트에서는 없는 주소다."""

from __future__ import annotations

import ipaddress

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_ROOTS = ("/admin", "/api/v1/admin")
_NAME = "bimadi"
_OURS = frozenset({_NAME, "localhost"})
# 전용 문에는 프록시가 없다. 이런 머리글이 있으면 누가 공개 주소를 이 문에 잘못 이은 것이다
_PROXIED = (b"x-forwarded-for", b"forwarded", b"cf-connecting-ip", b"tailscale-funnel-request")


def is_admin_path(path: str) -> bool:
    path = path.removesuffix(".html")
    return any(path == root or path.startswith(f"{root}/") for root in _ROOTS)


def door_address(port: int) -> str:
    """운영자의 기기에서 문을 여는 주소. 긴 이름은 브라우저가 https로 바꿔 열리지 않는다."""
    return f"http://{_NAME}:{port}/admin/" if port else "/admin/"


def came_by_admin_door(scope: Scope, port: int) -> bool:
    """전용 문으로 온 요청. 화면의 스크립트 파일도 이 문으로 온다.

    머리글은 지어낼 수 있어 보지 않는다. 어느 소켓으로 들어왔는지는 서버가 안다.
    """
    return bool(port) and (scope.get("server") or ("", 0))[1] == port


def came_by_private_door(scope: Scope, port: int) -> bool:
    """전용 문으로, 우리 이름을 불러 들어왔는가. 이 문은 Tailscale 안에서만 닿는다.

    남의 사이트가 제 이름을 이 서버의 주소로 바꿔 놓고 브라우저를 시켜 읽는 길(DNS 되돌리기)이
    있어 이름도 본다. `bimadi`, ts.net 이름, 숫자 주소만 우리 것이다.
    """
    if not came_by_admin_door(scope, port):
        return False
    headers = dict(scope["headers"])
    if any(name in headers for name in _PROXIED):
        return False
    host = headers.get(b"host", b"").decode("latin-1").lower()
    name = host if host.endswith("]") else host.rsplit(":", 1)[0]
    return name in _OURS or name.endswith(".ts.net") or _is_number(name.strip("[]"))


def _is_number(name: str) -> bool:
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


class AdminDoor:
    """`port`가 0이면 나누지 않는다(개발과 시험)."""

    def __init__(self, app: ASGIApp, port: int) -> None:
        self._app = app
        self._port = port

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and self._port and is_admin_path(scope["path"]):
            if not came_by_admin_door(scope, self._port):
                gone = JSONResponse({"detail": "없는 주소입니다."}, status_code=404)
                await gone(scope, receive, send)
                return
        await self._app(scope, receive, send)
