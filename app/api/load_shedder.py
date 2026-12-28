"""넘치는 요청을 일찍 돌려보낸다(load shedding). 뒤에 줄을 세우면 모두가 느려진다.

uvicorn도 한도를 넘으면 503을 주지만 앱에 알리지 않아 보이지 않는다. 그보다 낮은 문턱에서 먼저
돌려보내고 센다. uvicorn의 한도(HARD_CONNECTIONS)는 마지막 방어선으로만 둔다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from starlette.responses import HTMLResponse, JSONResponse, Response

from app.api.admin_door import came_by_admin_door, is_admin_path
from app.domain.capacity import MAX_CONNECTIONS, MAX_IN_FLIGHT

RETRY_AFTER_S = 2
SHED_MARK = "bimadi.shed"
# 넘칠 때 주는 것이라 다른 파일을 부르지 않는다
BUSY_PAGE = (
    '<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>비마디</title>'
    '<meta name="viewport" content="width=device-width"><meta name="color-scheme" '
    'content="light dark"></head><body style="font-family:system-ui;padding:24px">'
    "<h1>잠시 뒤 다시 열어 주세요</h1></body></html>"
)


class LoadShedder:
    def __init__(
        self,
        app: Any,
        *,
        in_flight: Callable[[], int],
        connections: Callable[[], int],
        admin_port: int,
        max_in_flight: int = MAX_IN_FLIGHT,
        max_connections: int = MAX_CONNECTIONS,
    ) -> None:
        self._app = app
        self._in_flight = in_flight
        self._connections = connections
        self._admin_port = admin_port
        self._max_in_flight = max_in_flight
        self._max_connections = max_connections

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "http" and self._is_full() and not self._always_served(scope):
            scope[SHED_MARK] = True
            headers = {
                "Retry-After": str(RETRY_AFTER_S),
                "Connection": "close",  # 쉬는 연결을 줄인다
                "Cache-Control": "no-store",
            }
            if scope["path"].startswith("/api/"):
                busy = {"detail": "접속이 많아요. 잠시 뒤 다시 해 주세요."}
                answer: Response = JSONResponse(busy, status_code=503, headers=headers)
            else:
                answer = HTMLResponse(BUSY_PAGE, status_code=503, headers=headers)
            await answer(scope, receive, send)
            return
        await self._app(scope, receive, send)

    def _is_full(self) -> bool:
        return self._in_flight() > self._max_in_flight or (
            self._connections() > self._max_connections
        )

    def _always_served(self, scope: dict[str, Any]) -> bool:
        """넘칠 때일수록 봐야 하는 것. 살아 있는지 묻는 주소와 관리자 화면."""
        path = scope["path"]
        return (
            path == "/healthz" or is_admin_path(path) or came_by_admin_door(scope, self._admin_port)
        )
