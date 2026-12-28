"""요청이 끝날 때마다 주소 틀, 상태, 걸린 시간을 재기에 넘긴다. 맨 바깥에 선다."""

from __future__ import annotations

import time
from collections.abc import Callable
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

from app.api.admin_door import came_by_admin_door, is_admin_path
from app.api.guard import STATIC_FILES, client_key
from app.api.load_shedder import SHED_MARK
from app.domain.traffic import SHED, UNMATCHED, Kind, Seen
from app.services.monitor.error_log import ErrorLog
from app.services.traffic_meter import TrafficMeter

SHARED_NOTICE = "/notices/{notice_id}"  # 메신저로 받은 공지 주소. `/n/`도 같은 화면이다
# 이 주소의 503은 학교 그림을 받는 줄이 길 때만 나온다(app_factory.py의 ImageBusyError)
IMAGE_ROUTE = "/api/v1/notices/{notice_id}/images/{img_id}/view"
FILES = (*STATIC_FILES, ".svg", ".json", ".xml", ".map")
METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
READS = frozenset({"GET", "HEAD", "OPTIONS"})


def known_pages(static_root: Path) -> frozenset[str]:
    """빌드한 화면의 주소. 여기 없는 주소는 이름을 적지 않는다."""
    found = {"/"}
    for index in static_root.rglob("index.html"):
        folder = index.parent.relative_to(static_root).as_posix()
        found.add("/" if folder == "." else f"/{folder}/")
    return frozenset(found)


class TrafficWatch:
    def __init__(
        self,
        app: Any,
        *,
        meter: TrafficMeter,
        errors: ErrorLog,
        static_root: Path,
        admin_port: int = 0,
    ) -> None:
        self._app = app
        self._meter = meter
        self._errors = errors
        self._admin_port = admin_port
        self._pages = known_pages(static_root)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or not self._is_measured(scope):
            await self._app(scope, receive, send)
            return
        started = time.perf_counter()
        status, took_ms = 0, 0.0

        async def watched_send(message: dict[str, Any]) -> None:
            nonlocal status, took_ms
            if message["type"] == "http.response.start":
                # 답을 내보내기 시작한 때까지 잰다. 느린 망에서 받는 시간은 서버 탓이 아니다
                status, took_ms = message["status"], (time.perf_counter() - started) * 1000
            await send(message)

        self._meter.enter()
        try:
            await self._app(scope, receive, watched_send)
        except Exception as error:
            if not status:
                status, took_ms = 500, (time.perf_counter() - started) * 1000
            self._quietly(self._note_error, error, scope, status, took_ms)
            raise
        finally:
            self._meter.leave()  # 무엇이 실패해도 처리 중인 수는 줄어야 한다
            if status:
                self._quietly(self._note, scope, status, took_ms)

    def _quietly(self, work: Callable[..., None], *given: Any) -> None:
        """재다가 난 예외가 학생의 응답을 망치지 않게 한다."""
        try:
            work(*given)
        except Exception as error:
            self._errors.record(error, "probe:TrafficWatch", withhold=True)

    def _note(self, scope: dict[str, Any], status: int, took_ms: float) -> None:
        self._meter.note(self._describe(scope, status, took_ms))

    def _is_measured(self, scope: dict[str, Any]) -> bool:
        """살아 있는지 묻는 요청과 관리자 화면은 학생이 온 것이 아니다."""
        path = scope["path"]
        return not (
            path == "/healthz" or is_admin_path(path) or came_by_admin_door(scope, self._admin_port)
        )

    def _note_error(
        self, error: Exception, scope: dict[str, Any], status: int, took_ms: float
    ) -> None:
        seen = self._describe(scope, status, took_ms)
        self._errors.record(
            error,
            f"{seen.method} {seen.name}",
            secrets=_words_in(scope),
            # 보낸 본문과 검색어는 모양이 바뀐 채 말에 섞일 수 있다. 하나씩 지우지 않고 다 가린다
            withhold=scope["method"] not in READS or bool(scope.get("query_string")),
        )

    def _describe(self, scope: dict[str, Any], status: int, took_ms: float) -> Seen:
        path: str = scope["path"]
        method = scope["method"] if scope["method"] in METHODS else "OTHER"
        is_file = not path.startswith(("/api/", "/notices/", "/n/")) and (
            path.startswith("/_next/") or path.lower().endswith(FILES)
        )
        if scope.get(SHED_MARK):
            kind = Kind.FILE if is_file else Kind.API
            return Seen(kind, SHED, status, took_ms, method, shed=True)
        template = getattr(scope.get("route"), "path", "")
        if path.startswith("/api/"):
            name = template if template.startswith("/api/") else UNMATCHED
            busy = name == IMAGE_ROUTE and status == 503
            return Seen(Kind.API, name, status, took_ms, method, busy=busy)
        if path.startswith(("/notices/", "/n/")):
            name = SHARED_NOTICE
        elif is_file:
            return Seen(Kind.FILE, "", status, took_ms)
        else:
            name = f"/{path.removesuffix('index.html').strip('/')}/".replace("//", "/")
            name = name if name in self._pages else UNMATCHED
        opened = status == 200 and method == "GET" and name != UNMATCHED
        return Seen(Kind.PAGE, name, status, took_ms, method, _visitor(scope) if opened else b"")


def _words_in(scope: dict[str, Any]) -> list[str]:
    """요청에 들어 있던 글자. 예외의 말에서 지울 때만 쓴다."""
    headers = dict(scope["headers"])
    query = (scope.get("query_string") or b"").decode("latin-1")
    words = [value for _, value in parse_qsl(query)] + [query]
    words += [str(value) for value in scope.get("path_params", {}).values()]
    words += [headers.get(name, b"").decode("latin-1") for name in (b"user-agent", b"cookie")]
    try:
        words += [m.value for m in SimpleCookie(words[-1]).values()]
    except CookieError:
        pass
    return [*words, (scope.get("client") or ("", 0))[0]]


def _visitor(scope: dict[str, Any]) -> bytes:
    """학교 와이파이는 모두 한 주소라 브라우저 이름을 함께 본다. 세고 바로 버린다."""
    host = (scope.get("client") or ("", 0))[0]
    agent = next((value for name, value in scope["headers"] if name == b"user-agent"), b"")
    return client_key(host).encode("utf-8") + b"|" + agent
