"""옛 주소로 온 화면을 새 주소로 넘긴다. API와 healthz는 넘기지 않는다."""

from __future__ import annotations

import html
import json
import posixpath
import re
import secrets
from collections.abc import Callable
from pathlib import Path
from urllib.parse import unquote, urlencode, urlsplit

from fastapi import APIRouter, Cookie, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse

from app.api.contact_routes import SESSION_COOKIE
from app.api.site import SiteAddresses
from app.domain.student import StudentProfile
from app.services.address_move import AddressMove

NO_STORE = {"Cache-Control": "no-store"}

_PAGE = Path(__file__).with_name("moving_page.html").read_text(encoding="utf-8")


_SHARE_TAG = re.compile(r'<meta (?:property="og:|name="(?:twitter:|description"))[^>]*>')


def moving_page(new_base: str, path: str, page: str = "") -> tuple[str, dict[str, str]]:
    """로그인과 알림을 들고 새 주소로 가는 화면과 그 머리글.

    `page`는 원래 보일 화면이다. 메신저는 넘어가지 않고 이 화면을 읽으므로, 그 화면의
    미리보기 태그(제목, 설명, 그림)를 옮겨 둔다. 옛 링크를 보내도 그림이 나온다.

    주소에 적힌 글이 화면에 들어간다. 자리를 한 번에 채워 넣은 글이 다시 바뀌지 않게 하고,
    그래도 끼어든 스크립트는 이 화면의 것(nonce)이 아니라 돌지 않는다.
    """
    nonce = secrets.token_urlsafe(16)
    values = {
        "LINK": html.escape(f"{new_base}{path}", quote=True),
        "NEW": json.dumps(new_base).replace("<", "\\u003c"),
        "NONCE": nonce,
        "SHARE": "".join(_SHARE_TAG.findall(page)),
    }
    policy = (
        f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; "
        f"connect-src 'self' {new_base}; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    filled = re.sub(r"__(LINK|NEW|NONCE|SHARE)__", lambda found: values[found[1]], _PAGE)
    return filled, {"Content-Security-Policy": policy}


def moving_router(
    move: AddressMove,
    site: SiteAddresses,
    *,
    current_student: Callable[[str | None], StudentProfile | None],
    sign_in: Callable[[Response, StudentProfile], None],
    safe_next: Callable[[str], str],
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/v1/move/ticket")
    def ticket(
        request: Request,
        response: Response,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, str]:
        """새 주소로 가져갈 표. 옛 주소에서만 준다."""
        if not site.has_moved(request):
            raise HTTPException(status_code=404, detail="없는 API 경로입니다.")
        response.headers.update(NO_STORE)
        profile = current_student(session_cookie)
        return {"ticket": move.ticket_for(profile) if profile else ""}

    @router.get("/move")
    def arrive(
        request: Request,
        to: str = Query(default="/"),
        ticket: str = Query(default=""),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        """옛 주소에서 온 사람만 표로 들어온다. 다른 사이트가 쥐여 보낸 표는 받지 않는다."""
        path = _page_only(to)
        old = site.came_from_old(request)
        arrival = move.arrive(ticket, current_student(session_cookie)) if ticket and old else None
        if arrival is None:
            return RedirectResponse(path, status_code=302, headers=NO_STORE)
        # 옛 주소에 들러 그곳의 로그인을 지운다. 로그아웃한 뒤 옛 링크로 되살아나지 않는다
        back = f"{old}/api/v1/move/done?{urlencode({'proof': arrival.proof, 'to': path})}"
        response = RedirectResponse(back, status_code=302, headers=NO_STORE)
        sign_in(response, arrival.who)
        return response

    @router.get("/api/v1/move/done")
    def done(
        request: Request,
        proof: str = Query(default=""),
        to: str = Query(default="/"),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        """옛 주소의 로그인을 지우고 새 주소로 돌아간다. 옮긴 그 사람의 증서가 있을 때만 지운다."""
        if not site.has_moved(request):
            raise HTTPException(status_code=404, detail="없는 API 경로입니다.")
        response = RedirectResponse(
            f"{site.base}{_page_only(to)}", status_code=302, headers=NO_STORE
        )
        if move.may_forget(proof, session_cookie):
            response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    def _page_only(raw: str) -> str:
        """우리 화면의 주소만 받는다. 옮기는 주소나 API로 다시 보내지 않는다."""
        path = safe_next(raw)
        plain = posixpath.normpath(unquote(urlsplit(path).path)).lower()
        return "/" if plain in {"/move", "//move"} or plain.startswith("/api/") else path

    return router
