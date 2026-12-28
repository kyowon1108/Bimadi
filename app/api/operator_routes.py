"""운영자의 휴대폰을 잇는 화면과, 그 휴대폰의 알림이 여는 주소.

잇는 링크는 관리자 화면에서만 만들고, 10분 동안 한 번만 쓴다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Cookie, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api.contact_routes import SESSION_COOKIE
from app.api.guard import MINUTE, RateLimiter, client_key
from app.domain.student import StudentProfile
from app.services.operator_alerts import TODAY, OperatorAlerts, Paired

TRIES_A_MINUTE = 10
_SAID = {
    Paired.DONE: "이어졌어요. 시험 알림을 보냈어요.",
    Paired.NEEDS_ACCOUNT: "이 브라우저에서 비마디에 카카오로 로그인한 뒤 링크를 다시 여세요.",
    Paired.NEEDS_DEVICE: "이 계정으로 마이에서 마감 알림을 켠 뒤 링크를 다시 여세요.",
    Paired.EXPIRED: "링크가 만료됐어요. 관리자 화면에서 새로 만드세요.",
}
_PAGE = """<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>비마디 운영자 알림</title>
<style>body{margin:0;min-height:100dvh;display:grid;place-content:center;gap:16px;padding:24px;
text-align:center;color-scheme:light dark;font:600 17px/1.5 system-ui,sans-serif}
a{color:inherit;padding:12px}</style></head>
<body><p role="status">__SAID__</p><a href="/me/">비마디 열기</a></body></html>"""
_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    ),
}


def operator_router(
    alerts: OperatorAlerts,
    limiter: RateLimiter,
    current_student: Callable[[str | None], StudentProfile | None],
    admin_address: str,
) -> APIRouter:
    router = APIRouter()

    @router.get("/operator", include_in_schema=False)
    def pair(
        request: Request,
        code: str = Query(default="", max_length=80),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Any:
        client = client_key(request.client.host if request.client else "")
        if wait := limiter.hit("operator", client, TRIES_A_MINUTE, MINUTE):
            raise HTTPException(
                status_code=429,
                detail="요청이 많아요. 잠시 뒤 다시 해 주세요.",
                headers={"Retry-After": str(wait)},
            )
        said = _SAID[alerts.pair(code, current_student(session_cookie))]
        return HTMLResponse(_PAGE.replace("__SAID__", said), headers=_HEADERS)

    @router.get(TODAY, include_in_schema=False)
    def today(
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> RedirectResponse:
        """운영자가 아니면 홈으로 보낸다. 관리자 문이 어디인지는 적지 않는다."""
        is_ours = alerts.is_operator(current_student(session_cookie))
        to = f"{admin_address}#today" if is_ours else "/"
        return RedirectResponse(to, status_code=302, headers=_HEADERS)

    return router
