"""FastAPI 애플리케이션 팩토리, REST API 라우터, 정적 프론트/동적 OG 서빙."""

from __future__ import annotations

import asyncio
import html
import json
import re
import secrets
import sqlite3
import sys
import threading
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from fastapi import Cookie, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from pydantic import AfterValidator, AwareDatetime, BaseModel, BeforeValidator, Field

from app.adapters.crawler.asset_reader import CARD_SUFFIX, UnreadableAssetError
from app.adapters.crawler.url_guard import UnsafeUrlError
from app.adapters.db.transfer import import_rows
from app.api.admin_door import AdminDoor, door_address, is_admin_path
from app.api.admin_routes import admin_router
from app.api.contact_routes import SESSION_COOKIE, contact_router
from app.api.guard import HOUR, RateLimiter, RequestGuard, client_key
from app.api.load_shedder import LoadShedder
from app.api.moving_routes import moving_page, moving_router
from app.api.opening_routes import opening_router
from app.api.operator_routes import operator_router
from app.api.replies import Reply, ReplyCache
from app.api.site import (
    NOT_FOUND_FILES,
    ShareMeta,
    SiteAddresses,
    moved_search_address,
    notice_share,
    page_share,
)
from app.api.term_routes import OLDEST, term_router
from app.api.traffic_middleware import TrafficWatch
from app.config import DEFAULT_PUBLIC_URL, AppConfig
from app.container import AppContainer
from app.domain.apply_link import pick_apply_link
from app.domain.attachment_order import link_of
from app.domain.departments import COLLEGES_AND_DEPARTMENTS
from app.domain.mail_address import without_mail
from app.domain.majors import TRACKS, second_majors
from app.domain.plain_words import without_dots
from app.domain.sources import NoticeScope, names_for
from app.domain.student import PickedDeadline
from app.seed.campus_catalog import BOOKING_LINKS, PURPOSE_OPTIONS
from app.services._sync_support import ImageBusyError
from app.services.campus_services import PENDING_SECONDS, NeedsTerms

OAUTH_STATE_COOKIE = "bimadi_oauth_state"
KAKAO_JOIN_COOKIE = "bimadi_kakao_join"
MAX_IMPORT_BYTES = 8 * 1024 * 1024
NEW_GUESTS_PER_HOUR = 1000  # 학교 와이파이는 모두 한 주소로 보인다


MOMENT_OR_EMPTY = r"^(\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?)?)?$"


class QuickStartPayload(BaseModel):
    nickname: str = Field(default="광운 학우", max_length=32)
    department: str = Field(default="", max_length=60)
    second_department: str | None = Field(default=None, max_length=60)
    enrollment: Literal["", "enrolled", "leave"] = ""
    grade: int = Field(default=0, ge=0, le=5)
    purposes: list[str] = Field(default_factory=list)
    agreed_terms: str = Field(default="", max_length=20)


class TermsPayload(BaseModel):
    agreed_terms: str = Field(min_length=1, max_length=20)


class ProfileUpdatePayload(BaseModel):
    nickname: str | None = Field(default=None, max_length=32)
    department: str | None = Field(default=None, max_length=60)
    second_department: str | None = Field(default=None, max_length=60)
    enrollment: Literal["", "enrolled", "leave"] | None = None
    grade: int | None = Field(default=None, ge=0, le=5)
    purposes: list[str] | None = None


def _real_day(moment: str) -> str:
    """`2027-02-30`은 모양만 맞는다."""
    if moment:
        datetime.fromisoformat(moment)
    return moment


Moment = Annotated[str, Field(max_length=40, pattern=MOMENT_OR_EMPTY), AfterValidator(_real_day)]


class DeadlinePick(BaseModel):
    label: str = Field(default="", max_length=80)
    ends_at: Moment = Field(min_length=1)
    # 뺐던 찜을 되돌릴 때 끝냈던 때
    done_at: Annotated[AwareDatetime | None, BeforeValidator(lambda at: at or None)] = Field(
        default=None, ge=OLDEST
    )

    def picked(self) -> PickedDeadline:
        at = min(self.done_at, datetime.now(UTC)).astimezone(UTC) if self.done_at else None
        return PickedDeadline(
            self.label, self.ends_at, at.isoformat(timespec="seconds") if at else ""
        )


class BookmarkPayload(BaseModel):
    notice_id: str = Field(min_length=1, max_length=120)
    deadline_label: str = Field(default="", max_length=80)
    ends_at: Moment = ""
    memo: str = Field(default="", max_length=200)
    # 등록할 마감 모두. 없으면 찜만 한다
    deadlines: list[DeadlinePick] | None = Field(default=None, max_length=20)
    # 빈 목록이 모두 해제하라는 뜻일 때. 배포 전 화면은 찜만 해도 빈 목록을 보낸다
    clear: bool = False

    @property
    def is_from_old_screen(self) -> bool:
        return self.deadlines == [] and not self.clear and not self.ends_at

    def picks(self) -> list[PickedDeadline] | None:
        if self.deadlines or self.clear:
            return [d.picked() for d in self.deadlines or ()]
        return [PickedDeadline(self.deadline_label, self.ends_at)] if self.ends_at else None


class AppliedPayload(BaseModel):
    applied: bool
    at: AwareDatetime | None = Field(default=None, ge=OLDEST)  # 뺐다가 되돌릴 때 처음 신청한 때


def _ask_terms(dest: str) -> str:
    """돌아갈 주소에 약관 동의 창을 띄우라는 표시를 붙인다."""
    parts = urlsplit(dest)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "kakao"]
    return urlunsplit(parts._replace(query=urlencode([*query, ("kakao", "terms")])))


def _safe_next(raw: str) -> str:
    """로그인 뒤에 갈 곳. 다른 사이트로 보내는 주소는 홈으로 바꾼다."""
    if not raw.startswith("/") or raw.startswith("//") or "\\" in raw or not raw.isprintable():
        return "/"
    return raw


def _set_session_cookie(response: Response, token: str, secure: bool) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=60 * 60 * 24 * 30,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


def _inject_meta(
    raw_html: str,
    *,
    config: AppConfig,
    visitor: str | None,
    came_from_old: bool = False,
    og_title: str | None = None,
    og_desc: str | None = None,
    og_url: str | None = None,
) -> str:
    safe_visitor = html.escape(visitor or "손님")
    safe_sha = html.escape(config.build_sha)
    safe_env = html.escape(config.environment)
    marker = (
        f'<meta name="bimadi-sha" content="{safe_sha}">'
        f'<meta name="bimadi-env" content="{safe_env}">'
        f'<meta name="bimadi-visitor" content="{safe_visitor}">'
    )
    if came_from_old:
        # 화면이 옛 주소를 몰라도 되게 서버가 알려 준다(features/moved/luggage.ts가 읽는다)
        marker += '<meta name="bimadi-came-from-old" content="1">'
    out = raw_html
    if og_title:
        safe_title = html.escape(og_title)
        out = re.sub(r'<meta (?:property="og|name="twitter):title"[^>]*>', "", out)
        if re.search(r"<title>.*?</title>", out, flags=re.S):
            out = re.sub(
                r"<title>.*?</title>",
                lambda _: f"<title>{safe_title}</title>",
                out,
                count=1,
                flags=re.S,
            )
        else:
            marker += f"<title>{safe_title}</title>"
        marker += (
            f'<meta property="og:title" content="{safe_title}">'
            f'<meta name="twitter:title" content="{safe_title}">'
        )
    if og_desc:
        safe_desc = html.escape(og_desc)
        out = re.sub(
            r'<meta (?:property="og:description"|name="(?:twitter:)?description")[^>]*>',
            "",
            out,
        )
        marker += (
            f'<meta name="description" content="{safe_desc}">'
            f'<meta property="og:description" content="{safe_desc}">'
            f'<meta name="twitter:description" content="{safe_desc}">'
        )
    if og_url:
        safe_url = html.escape(og_url)
        out = re.sub(r'<meta (?:property="og|name="twitter):url"[^>]*>', "", out)
        marker += f'<meta property="og:url" content="{safe_url}">'
    if (og_title or og_desc) and 'name="twitter:card"' not in out:
        marker += '<meta name="twitter:card" content="summary_large_image">'

    if "</head>" in out:
        out = out.replace("</head>", f"{marker}</head>", 1)
    else:
        out = marker + out
    # Tailscale 방문자 안전 노출 주석(XSS 검증 포함)
    return out


def _keep_for(path: str) -> dict[str, str]:
    """빌드한 파일은 이름에 내용이 들어 있어 영원히 두고, 그림은 하루 두고 뒤에서 새로 받는다."""
    if path.startswith("_next/static/"):
        return {"Cache-Control": "public, max-age=31536000, immutable"}
    if path.endswith((".webp", ".png", ".ico", ".svg", ".woff2")):
        return {"Cache-Control": "public, max-age=86400, stale-while-revalidate=604800"}
    return {"Cache-Control": "no-cache"}


def _fallback_html(config: AppConfig, visitor: str | None) -> str:
    safe_name = html.escape(config.app_name)
    safe_sha = html.escape(config.build_sha)
    safe_env = html.escape(config.environment)
    safe_visitor = html.escape(visitor or "손님")
    return (
        "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
        f"<title>{safe_name}</title></head>"
        f"<body><h1>{safe_name}</h1>"
        f"<ul><li>커밋: <code>{safe_sha}</code></li>"
        f"<li>환경: <code>{safe_env}</code></li>"
        f"<li>방문자: <span>{safe_visitor}</span></li></ul>"
        "<p>프론트엔드 빌드 산출물을 준비 중입니다. script/setup을 실행하세요.</p>"
        "</body></html>"
    )


def _not_found_fallback_html(config: AppConfig) -> str:
    safe_name = html.escape(config.app_name)
    return (
        "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
        f"<title>비마디</title></head>"
        f"<body><main data-name='{safe_name}'>"
        "<h2>페이지를 찾을 수 없어요</h2>"
        '<a href="/">홈</a>'
        "</main></body></html>"
    )


# 켜질 때 준비를 이만큼까지만 기다렸다가 문을 연다. 배포 확인이 시간을 넘기지 않게 한다
OPEN_BY_S = 8.0


def _warm(container: AppContainer, ready: threading.Event) -> None:
    """학생이 오기 전에 홈이 부르는 것과 검색 엔진을 만들어 둔다."""
    try:
        container.warm_screens(ready.set)
    except Exception as error:  # 첫 요청이 다시 만든다
        print(f"[warm] 준비하지 못했다: {type(error).__name__}", flush=True)
    finally:
        ready.set()


def create_app(config: AppConfig | None = None) -> FastAPI:
    cfg = config or AppConfig.from_env()
    container = AppContainer(cfg)
    secure_cookie = cfg.public_base_url.startswith("https://") and not cfg.testing
    site = SiteAddresses(
        cfg.kakao_redirect_uri,
        (cfg.public_base_url, DEFAULT_PUBLIC_URL, *cfg.old_public_urls),
        base=cfg.public_base_url,
        old=cfg.old_public_urls,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if not cfg.testing:
            ready = threading.Event()
            threading.Thread(target=_warm, args=(container, ready), daemon=True).start()
            # 준비가 끝나기 전에 문을 열면 첫 검색이 그만큼 기다린다. 길어지면 그냥 연다
            await asyncio.to_thread(ready.wait, OPEN_BY_S)
        container.watch_server()
        if cfg.sync_enabled:
            container.scheduler.start()
            container.reminder_loop.start()
            container.opening_loop.start()
            container.follow_up_loop.start()
            container.change_loop.start()
            container.compare_loop.start()
            container.board_loop.start()
            container.upkeep_loop.start()
        try:
            yield
        finally:
            if cfg.sync_enabled:
                container.scheduler.stop()
                container.reminder_loop.stop()
                container.follow_up_loop.stop()
                container.change_loop.stop()
                container.compare_loop.stop()
                container.board_loop.stop()
                container.upkeep_loop.stop()
                container.opening_loop.stop()
            await container.stop_watching()

    # API 문서는 밖에 보일 까닭이 없어 만들지 않는다
    app = FastAPI(
        title="bimadi", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.state.container = container
    limiter = RateLimiter()
    replies = ReplyCache(stats=container.reply_stats)
    app.add_middleware(RequestGuard, limiter=limiter, max_import_bytes=MAX_IMPORT_BYTES)
    # 나중에 더한 것이 바깥에 선다. 넘쳐서, 또는 문지기가 돌려보낸 요청도 센다
    app.add_middleware(
        LoadShedder,
        in_flight=lambda: container.traffic_meter.in_flight,
        connections=lambda: container.connections.count,
        admin_port=cfg.admin_port,
    )
    app.add_middleware(
        TrafficWatch,
        meter=container.traffic_meter,
        errors=container.errors,
        static_root=cfg.static_dir.resolve(),
        admin_port=cfg.admin_port,
    )

    app.add_middleware(AdminDoor, port=cfg.admin_port)

    def _current_student(token: str | None):
        return container.auth_service.resolve_student(token)

    def _require_student(token: str | None):
        student = container.auth_service.resolve_student(token)
        if student is None:
            raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
        return student

    def _require_admin(given: str) -> None:
        if not cfg.admin_token or not secrets.compare_digest(
            given.encode("utf-8"), cfg.admin_token.encode("utf-8")
        ):
            raise HTTPException(status_code=404, detail="없는 API 경로입니다.")

    app.include_router(contact_router(container, limiter, _require_student, _require_admin))
    # 전용 문은 Tailscale이 암호화하는 길 안의 http다. https 전용 쿠키는 저장되지 않는다
    admin_secure = secure_cookie and not cfg.admin_port
    app.include_router(admin_router(container, limiter, secure_cookie=admin_secure))
    app.include_router(
        operator_router(
            container.operator_alerts, limiter, _current_student, door_address(cfg.admin_port)
        )
    )
    app.include_router(opening_router(container.openings, _current_student, _require_student))
    app.include_router(term_router(container.term, _current_student, _require_student))
    app.include_router(
        moving_router(
            container.address_move,
            site,
            current_student=_current_student,
            sign_in=lambda response, who: _set_session_cookie(
                response, container.codec.sign(who.id), secure_cookie
            ),
            safe_next=_safe_next,
        )
    )

    # ── 헬스 체크 (외부 의존성 장애와 무관하게 항상 200) ─────────────────
    @app.api_route("/healthz", methods=["GET", "HEAD"], response_class=PlainTextResponse)
    async def healthz() -> PlainTextResponse:
        # 옛 주소의 화면이 새 주소가 살아 있는지 물어볼 수 있게 연다
        headers = {"Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"}
        return PlainTextResponse("ok\n", status_code=200, headers=headers)

    # ── 메타 & 설정 정보 ────────────────────────────────────────────────
    @app.get("/api/v1/meta")
    def get_meta(request: Request) -> dict[str, Any]:
        return {
            "name": cfg.app_name,
            "sha": cfg.build_sha,
            "env": cfg.environment,
            "public_base_url": cfg.public_base_url,
            "kakao_configured": cfg.kakao_configured,
            "kakao_redirect_uri": cfg.kakao_redirect_uri,
            "last_sync": container.campus_repo.last_sync(),
            "colleges": COLLEGES_AND_DEPARTMENTS,
            "tracks": TRACKS,
            "second_majors": second_majors(),
            "purposes": PURPOSE_OPTIONS,
        }

    # ── 카카오 OAuth & 로컬 프로필 세션 ──────────────────────────────────
    @app.get("/api/v1/auth/kakao/login")
    def kakao_login(
        request: Request, next_path: str = Query(default="/", alias="next")
    ) -> Response:
        if not container.auth_service.kakao_configured:
            return RedirectResponse(url="/me/?kakao=error", status_code=302)
        state = secrets.token_urlsafe(16)
        resp = RedirectResponse(
            url=container.auth_service.get_authorize_url(state, site.kakao_callback(request)),
            status_code=302,
        )
        # 상태값과 돌아갈 곳을 한 쿠키에 둔다. 돌아갈 곳은 이 사이트 안의 경로만 받는다
        resp.set_cookie(
            key=OAUTH_STATE_COOKIE,
            value=f"{state}|{quote(_safe_next(next_path), safe='')}",
            max_age=600,
            httponly=True,
            samesite="lax",
            secure=secure_cookie,
            path="/",
        )
        return resp

    @app.get("/api/v1/auth/kakao/callback")
    def kakao_callback(
        request: Request,
        code: str = Query(default=""),
        state: str = Query(default=""),
        error: str = Query(default=""),
        saved: str | None = Cookie(default=None, alias=OAUTH_STATE_COOKIE),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        saved_state, _, saved_next = (saved or "").partition("|")
        matched = bool(saved_state) and secrets.compare_digest(
            state.encode("utf-8"), saved_state.encode("utf-8")
        )
        token = pending = ""
        if matched and error == "access_denied":
            dest = "/me/?kakao=cancel"
        elif not matched or not code:
            dest = "/me/?kakao=error"
        else:
            try:
                _, token = container.auth_service.login_with_kakao_code(
                    code, site.kakao_callback(request), guest=_current_student(session_cookie)
                )
                dest = _safe_next(unquote(saved_next))
            except NeedsTerms as first_visit:
                pending = first_visit.pending
                dest = _ask_terms(_safe_next(unquote(saved_next)))
            except Exception as exc:
                print(f"[kakao] 로그인 실패: {type(exc).__name__}", file=sys.stderr, flush=True)
                dest = "/me/?kakao=error"
        resp = RedirectResponse(url=dest, status_code=302)
        if token:
            _set_session_cookie(resp, token, secure_cookie)
        if pending:
            resp.set_cookie(
                key=KAKAO_JOIN_COOKIE,
                value=pending,
                max_age=PENDING_SECONDS,
                httponly=True,
                samesite="lax",
                secure=secure_cookie,
                path="/",
            )
        else:
            resp.delete_cookie(KAKAO_JOIN_COOKIE, path="/")
        resp.delete_cookie(OAUTH_STATE_COOKIE, path="/")
        return resp

    @app.post("/api/v1/auth/kakao/join")
    def kakao_join(
        payload: TermsPayload,
        response: Response,
        pending: str | None = Cookie(default=None, alias=KAKAO_JOIN_COOKIE),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        """약관에 동의한 뒤 카카오 가입을 마친다."""
        joined = container.auth_service.join_with_kakao(
            pending, payload.agreed_terms, guest=_current_student(session_cookie)
        )
        if joined is None:
            raise HTTPException(status_code=410, detail="다시 로그인해 주세요.")
        profile, token = joined
        _set_session_cookie(response, token, secure_cookie)
        response.delete_cookie(KAKAO_JOIN_COOKIE, path="/")
        return {"student": profile.to_public_dict()}

    @app.post("/api/v1/auth/quick-start")
    def quick_start(
        payload: QuickStartPayload,
        request: Request,
        response: Response,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        existing = _current_student(session_cookie)
        if existing is None:
            # 새 손님을 만드는 것만 센다. 쓰던 사람이 고치는 것은 막지 않는다
            client = client_key(request.client.host if request.client else "")
            wait = limiter.hit("new-guest", client, NEW_GUESTS_PER_HOUR, HOUR)
            if wait:
                raise HTTPException(
                    status_code=429,
                    detail="요청이 많아요. 잠시 뒤 다시 해 주세요.",
                    headers={"Retry-After": str(wait)},
                )
        profile, token = container.auth_service.quick_start(
            existing_student_id=existing.id if existing else None,
            nickname=payload.nickname,
            department=payload.department,
            second_department=payload.second_department,
            enrollment=payload.enrollment,
            grade=payload.grade,
            purposes=payload.purposes,
            agreed_terms=payload.agreed_terms,
        )
        _set_session_cookie(
            response, token, cfg.public_base_url.startswith("https://") and not cfg.testing
        )
        return {"student": profile.to_public_dict()}

    @app.delete("/api/v1/auth/kakao/join")
    def cancel_kakao_join(response: Response) -> dict[str, bool]:
        """약관에 동의하지 않았다. 다음 사람이 이어서 가입하지 못하게 기다리던 것을 버린다."""
        response.delete_cookie(KAKAO_JOIN_COOKIE, path="/")
        return {"ok": True}

    @app.post("/api/v1/auth/logout")
    def logout(response: Response) -> dict[str, bool]:
        response.delete_cookie(SESSION_COOKIE, path="/")
        response.delete_cookie(KAKAO_JOIN_COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/v1/me")
    def get_me(
        response: Response,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        profile = _current_student(session_cookie)
        if fresh := container.auth_service.keep_signed_in(session_cookie):
            _set_session_cookie(response, fresh, secure_cookie)
        return {
            "authenticated": profile is not None,
            "student": profile.to_public_dict() if profile else None,
        }

    @app.put("/api/v1/me/terms")
    def agree_terms(
        payload: TermsPayload,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        """약관이 생기기 전에 온 사람이 동의한다."""
        profile = container.auth_service.agree(
            _require_student(session_cookie), payload.agreed_terms
        )
        if not profile.has_agreed:
            raise HTTPException(status_code=409, detail="새로고침한 뒤 다시 해 주세요.")
        return {"student": profile.to_public_dict()}

    @app.delete("/api/v1/me")
    def delete_me(
        response: Response,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, bool]:
        """탈퇴. 이 사람에 대해 저장한 것을 모두 지운다."""
        profile = _require_student(session_cookie)
        container.auth_service.delete_account(profile)
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"deleted": True}

    @app.put("/api/v1/me/profile")
    def update_me(
        payload: ProfileUpdatePayload,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        profile = _require_student(session_cookie)
        updated = container.auth_service.update_profile(
            profile,
            nickname=payload.nickname,
            department=payload.department,
            second_department=payload.second_department,
            enrollment=payload.enrollment,
            grade=payload.grade,
            purposes=payload.purposes,
        )
        return {"student": updated.to_public_dict()}

    # ── 공지 피드 · 상세 · 첨부 리다이렉트 · 이미지 프록시 ─────────────────
    @app.get("/api/v1/notices")
    def list_notices(
        request: Request,
        purpose: str = Query(default="all"),
        q: str = Query(default="", max_length=100),
        exact: bool = Query(default=False),
        scope: NoticeScope = NoticeScope.ALL,
        department: str = Query(default="", max_length=60),
        sort: str = Query(default="", pattern="^(custom|deadline|recent|match)?$"),
        include_closed: bool = Query(default=False),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        profile = _current_student(session_cookie)

        def build() -> dict[str, Any]:
            return container.feed_service.get_feed(
                profile,
                purpose_raw=purpose,
                query=q,
                exact=exact,
                scope=scope,
                department=department,
                sort_by=sort,
                include_closed=include_closed,
            )

        if q.strip():  # 검색어는 잠깐이라도 남기지 않는다
            return Reply.of(build()).respond(request)
        chosen = (purpose, scope, department, sort, include_closed)
        return replies.get(
            lambda: ("feed", container.feed_service.version(profile), *chosen), build
        ).respond(request)

    @app.get("/api/v1/notices/sources")
    def notice_sources(
        request: Request,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        profile = _current_student(session_cookie)
        found = replies.get(
            lambda: ("sources", container.feed_service.version(profile)),
            lambda: container.feed_service.get_sources(profile),
        )
        return found.respond(request)

    @app.get("/api/v1/search")
    def unified_search(
        request: Request,
        q: str = Query(default="", max_length=100),
        exact: bool = Query(default=False),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        profile = _current_student(session_cookie)
        payload = container.search.search_all(
            q,
            exact=exact,
            profile=profile,
            feed=container.feed_service,
            guide=container.guide,
            past_service=container.past_service,
        )
        return Reply.of(payload).respond(request)

    @app.get("/api/v1/search/suggest")
    def suggest(
        q: str = Query(default="", max_length=60), kinds: str = Query(default="", max_length=60)
    ) -> dict[str, Any]:
        return {"items": container.search.suggest(q, kinds.split(",") if kinds else [])}

    @app.get("/api/v1/notices/for-me")
    def notices_for_me(
        request: Request,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        profile = _current_student(session_cookie)
        found = replies.get(
            lambda: ("for-me", container.feed_service.version(profile)),
            lambda: container.feed_service.get_for_me(profile),
        )
        return found.respond(request)

    @app.get("/api/v1/notices/upcoming")
    def upcoming_notices(request: Request) -> Response:
        return Reply.of(container.past_service.upcoming()).respond(request)

    @app.get("/api/v1/notices/past/list")
    def past_list(request: Request, after: str = Query(default="", max_length=80)) -> Response:
        """지난 공지의 목록. 원문을 미리 읽는 도구가 학교 대신 여기에 묻는다."""
        return Reply.of(container.past_service.listed(after)).respond(request)

    @app.get("/api/v1/themes")
    def themes(
        request: Request,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        profile = _current_student(session_cookie)
        return replies.get(
            lambda: (
                "themes",
                datetime.now(ZoneInfo("Asia/Seoul")).date(),
                container.feed_service.version(profile),
            ),
            lambda: container.themes.overview(profile),
        ).respond(request)

    @app.get("/api/v1/themes/{theme_id}")
    def theme_detail(
        theme_id: str,
        request: Request,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        if not container.themes.has(theme_id):
            raise HTTPException(status_code=404, detail="없는 주제예요")
        profile = _current_student(session_cookie)
        return replies.get(
            lambda: (
                "theme",
                theme_id,
                datetime.now(ZoneInfo("Asia/Seoul")).date(),
                container.feed_service.version(profile),
            ),
            lambda: without_dots(container.themes.detail(theme_id, profile)),
        ).respond(request)

    @app.get("/api/v1/notices/past")
    def past_notices(
        q: str = Query(default="", max_length=60),
        page: int = Query(default=1, ge=1, le=100),
        exact: bool = Query(default=False),
        scope: NoticeScope = NoticeScope.ALL,
        department: str = Query(default="", max_length=60),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        student = _current_student(session_cookie)
        if not q.strip() and scope is not NoticeScope.ALL:
            names = names_for(student, scope, department)
            return container.past_service.posted_by(scope, names, page)
        if len(q.strip()) < 2:
            raise HTTPException(status_code=422, detail="두 글자부터 찾을 수 있어요")
        return container.past_service.search(container.search.read(q, exact), student, page)

    # ── 규정으로 답할 수 있는 질문 ──────────────────────────────────────
    @app.get("/api/v1/answers")
    def rule_answer(
        q: str = Query(max_length=100), exact: bool = Query(default=False)
    ) -> dict[str, Any]:
        found = container.rules.answer(q)
        word = container.search.read(q, exact).corrected or q
        return {
            "item": found.to_dict() if found else None,
            "questions": container.questions.shortcuts(word) or container.questions.nearest(word),
        }

    @app.get("/api/v1/questions")
    def list_questions(
        request: Request,
        q: str = Query(default="", max_length=100),
        exact: bool = Query(default=False),
    ) -> Response:
        if q.strip():
            corrected = container.search.read(q, exact).corrected
            found = container.questions.search(corrected or q, limit=100)
            return Reply.of({"items": found, "corrected": corrected}).respond(request)
        return Reply.of(container.questions.overview()).respond(request)

    @app.get("/api/v1/questions/{question_id}")
    def question_detail(
        question_id: str,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        near = container.guide.same_situation(question_id)
        found = container.questions.detail(question_id, near=near)
        if found is None:
            raise HTTPException(status_code=404, detail="없는 질문이에요")
        links = container.questions.notice_links(question_id)
        notices = container.feed_service.linked(
            links,
            _current_student(session_cookie),
            suits=lambda title: container.questions.suits(question_id, title),
            besides=(found["announcement"] or {}).get("title", ""),
        )
        guide = container.guide.for_question(question_id)
        return {**found, "notices": notices, "guide": guide}

    @app.get("/api/v1/notices/{notice_id}/related")
    def related_notices(
        notice_id: str,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        related = container.feed_service.get_related(notice_id, _current_student(session_cookie))
        if related is None:
            raise HTTPException(status_code=404, detail="공지를 찾을 수 없습니다.")
        notice = container.notice_repo.get_by_id(notice_id)
        related["past"] = (
            container.past_service.previous(notice.title, notice.posted_at) if notice else []
        )
        return related

    @app.get("/api/v1/notices/{notice_id}/deadline.ics")
    def deadline_ics(notice_id: str, ends_at: str = Query(max_length=40)) -> Response:
        ics = container.feed_service.export_deadline_ics(notice_id, ends_at, cfg.public_base_url)
        if ics is None:
            raise HTTPException(status_code=404, detail="마감을 찾을 수 없습니다.")
        return Response(
            content=ics.encode("utf-8"),
            media_type="text/calendar; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="bimadi.ics"'},
        )

    @app.get("/api/v1/notices/{notice_id}")
    def get_notice(
        notice_id: str,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        profile = _current_student(session_cookie)
        detail = container.feed_service.get_detail(notice_id, profile)
        if detail is None:
            raise HTTPException(status_code=404, detail="공지를 찾을 수 없습니다.")
        body = container.notice_repo.body(str(detail["id"]))
        apply_url = str(detail["apply_url"])
        # 본문에 걸린 신청 링크가 먼저다. 없으면 AI가 글과 첨부에서 옮긴 주소를 쓴다
        found = pick_apply_link(
            (body or {}).get("links", ()),
            str(detail["apply_method"]),
            body=body,
            body_text=str(detail["body_text"]),
        )
        detail["apply_url"] = found or apply_url
        guide = container.guide.for_notice(str(detail["title"]))
        # 학과 게시판에는 수정일이 없다. 마감이 바뀐 것을 알아챘으면 그것으로 안다
        detail["is_edited"] = detail["is_edited"] or container.deadline_changes.has_moved(notice_id)
        return {**without_dots(without_mail({**detail, "body": body})), "guide": guide}

    @app.get("/api/v1/notices/{notice_id}/attachments/{att_id}/open")
    def open_attachment(notice_id: str, att_id: str) -> Response:
        notice = container.notice_repo.get_by_id(notice_id)
        if notice is None:
            raise HTTPException(status_code=404, detail="공지를 찾을 수 없습니다.")
        att = next((a for a in notice.attachments if a.id == att_id), None)
        if att is None:
            raise HTTPException(status_code=404, detail="첨부파일을 찾을 수 없습니다.")
        try:
            safe_target = container.url_guard.validate(link_of(att), asset=True)
        except UnsafeUrlError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return RedirectResponse(url=safe_target, status_code=302)

    @app.get("/api/v1/notices/{notice_id}/images/{img_id}/view")
    def view_image(
        notice_id: str, img_id: str, card: int = Query(default=0, ge=0, le=99)
    ) -> Response:
        notice = container.notice_repo.get_by_id(notice_id)
        if notice is None:
            raise HTTPException(status_code=404, detail="공지를 찾을 수 없습니다.")
        img = next((i for i in notice.images if i.id == img_id), None)
        if img is None:
            raise HTTPException(status_code=404, detail="이미지를 찾을 수 없습니다.")
        try:
            # 파일에서 조금씩 보낸다. 느리게 받는 사람이 많아도 메모리에 쌓이지 않는다
            small = container.sync_service.card_image_file(img.source_url) if card else None
            cached = container.sync_service.cached_image_file(img.source_url)
            if cached is None and small is None:
                data, mime = container.sync_service.fetch_and_cache_image(img.source_url)
                cached = container.sync_service.cached_image_file(img.source_url)
                if card:
                    small = container.sync_service.card_image_file(img.source_url)
        except ImageBusyError as exc:
            raise HTTPException(
                status_code=503, detail=str(exc), headers={"Cache-Control": "no-store"}
            ) from exc
        except (UnsafeUrlError, UnreadableAssetError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        keep = {"Cache-Control": "public, max-age=86400"}
        if small is not None:
            # 옛 카드는 새 카드가 만들어질 때까지만 쓴다
            keep_s = 604800 if small.suffix == CARD_SUFFIX else 60
            keep = {"Cache-Control": f"public, max-age={keep_s}"}
            return FileResponse(small, media_type="image/webp", headers=keep)
        if cached is not None:
            return FileResponse(cached[0], media_type=cached[1], headers=keep)
        return Response(content=data, media_type=mime, headers=keep)

    # ── 북마크 · 통합 달력 · .ics 내보내기 ────────────────────────────────
    @app.get("/api/v1/bookmarks")
    def list_bookmarks(
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        profile = _current_student(session_cookie)
        return {"items": container.schedule_service.list_bookmarks(profile)}

    @app.post("/api/v1/bookmarks")
    def add_bookmark(
        payload: BookmarkPayload,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        profile = _require_student(session_cookie)
        before = container.schedule_service.stored(profile, payload.notice_id)
        if payload.is_from_old_screen:
            item = container.term.save_from_old_screen(profile, payload.notice_id)
        else:
            picks = payload.picks()
            item = container.term.save(profile, payload.notice_id, picks, payload.memo)
        if item is None:
            raise HTTPException(status_code=404, detail="공지를 찾을 수 없습니다.")
        return {"bookmark": item, "before": before.to_dict() if before else None}

    @app.put("/api/v1/bookmarks/{notice_id}/applied")
    def set_applied(
        notice_id: str,
        payload: AppliedPayload,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        profile = _require_student(session_cookie)
        item = container.term.set_applied(profile, notice_id, payload.applied, payload.at)
        if item is None:
            raise HTTPException(status_code=404, detail="찜한 공지가 아니에요")
        return {"bookmark": item}

    @app.delete("/api/v1/bookmarks/{notice_id}")
    def delete_bookmark(
        notice_id: str,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        profile = _require_student(session_cookie)
        item = container.term.remove(profile, notice_id)
        return {"removed": item is not None, "bookmark": item.to_dict() if item else None}

    @app.get("/api/v1/calendar")
    def get_calendar(
        start: str | None = Query(default=None),
        end: str | None = Query(default=None),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        profile = _current_student(session_cookie)
        found = container.schedule_service.get_calendar_view(profile, start=start, end=end)
        events = [
            {**e, "guide": container.guide.for_event(str(e["title"]))}
            for e in found["academic_events"]
        ]
        return {**found, "academic_events": events}

    @app.get("/api/v1/calendar.ics")
    def export_calendar_ics(
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        profile = _current_student(session_cookie)
        ics = container.schedule_service.export_ics(profile, cfg.public_base_url)
        return Response(
            content=ics.encode("utf-8"),
            media_type="text/calendar; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="bimadi-schedule.ics"'},
        )

    @app.get("/api/v1/booking-links")
    def booking_links() -> dict[str, Any]:
        return {"items": [link.to_dict() for link in BOOKING_LINKS]}

    # ── 학식 ────────────────────────────────────────────────────────────
    @app.get("/api/v1/meals")
    def get_meals(request: Request, week: str = Query(default="", max_length=10)) -> Response:
        return Reply.of(container.cafeteria_service.get_week(week)).respond(request)

    # ── 수동 동기화 트리거 ───────────────────────────────────────────────
    @app.post("/api/v1/admin/sync")
    def trigger_sync(
        admin_token: str = Header(default="", alias="X-Admin-Token"),
    ) -> dict[str, Any]:
        _require_admin(admin_token)
        return container.sync_service.sync_once(
            include_campus_portal=True, max_details=3, one_per_server=True
        )

    @app.post("/api/v1/admin/import")
    async def import_notices(
        request: Request, admin_token: str = Header(default="", alias="X-Admin-Token")
    ) -> dict[str, Any]:
        _require_admin(admin_token)
        raw = await request.body()
        if len(raw) > MAX_IMPORT_BYTES:
            raise HTTPException(status_code=413, detail="파일이 너무 큽니다.")
        try:
            payload = json.loads(raw)
            added = import_rows(container.db, payload)
        except (ValueError, TypeError, AttributeError, sqlite3.Error) as exc:
            raise HTTPException(status_code=400, detail="형식이 맞지 않습니다.") from exc
        if cfg.sync_enabled:
            threading.Thread(target=container.sync_service.warm_covers, daemon=True).start()
        return {"added": added}

    # ── 동적 OG 미리보기 + 정적 Next.js 파일 서빙 ─────────────────────────
    static_root = cfg.static_dir.resolve()
    # 늘 새로 묻되, 뒤로 가기에서는 브라우저가 들고 있던 화면을 바로 보여 준다
    page_headers = {"Cache-Control": "private, no-cache"}

    def _serve_html_file(
        file_path: Path,
        request: Request,
        *,
        share: ShareMeta | None = None,
        status_code: int = 200,
    ) -> HTMLResponse:
        visitor = site.tailscale_user(request)
        # 가입하던 사람은 가입 쿠키가 이 주소에 있어 끝난 뒤에 넘긴다. stay는 새 주소가 죽었을 때다
        asked = request.query_params
        stays = asked.get("kakao") == "terms" or "stay" in asked
        moved = site.has_moved(request) and not stays
        headers = page_headers
        raw = file_path.read_text(encoding="utf-8") if file_path.exists() else ""
        if moved or raw:
            if moved:
                here = f"{quote(request.url.path)}?{request.url.query}".rstrip("?")
                raw, policy = moving_page(site.base, here, raw)
                headers = {**page_headers, **policy}
            body = _inject_meta(
                raw,
                config=cfg,
                visitor=visitor,
                came_from_old=bool(site.came_from_old(request)),
                og_title=share.title if share else None,
                og_desc=share.description if share else None,
                og_url=share.url if share else None,
            )
            return HTMLResponse(body, status_code=200 if moved else status_code, headers=headers)
        if status_code == 404:
            body = _inject_meta(
                _not_found_fallback_html(cfg),
                config=cfg,
                visitor=visitor,
                came_from_old=bool(site.came_from_old(request)),
            )
            return HTMLResponse(body, status_code=404, headers=page_headers)
        return HTMLResponse(_fallback_html(cfg, visitor), headers=page_headers)

    def _serve_not_found(request: Request) -> HTMLResponse:
        for rel in ("404/index.html", "404.html", "_not-found/index.html"):
            target = static_root / rel
            if target.is_file():
                return _serve_html_file(target, request, status_code=404)
        return _serve_html_file(static_root / "404.html", request, status_code=404)

    @app.get("/notices/{notice_id}", response_class=HTMLResponse)
    @app.get("/notices/{notice_id}/", response_class=HTMLResponse)
    @app.get("/n/{notice_id}", response_class=HTMLResponse)
    @app.get("/n/{notice_id}/", response_class=HTMLResponse)
    def notice_og_page(notice_id: str, request: Request) -> HTMLResponse:
        share = notice_share(container, cfg.public_base_url, notice_id)
        return _serve_html_file(static_root / "notice" / "index.html", request, share=share)

    @app.get("/", response_class=HTMLResponse)
    def root_index(request: Request) -> HTMLResponse:
        return _serve_html_file(static_root / "index.html", request)

    @app.get("/{full_path:path}")
    def serve_static_or_page(full_path: str, request: Request) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="없는 API 경로입니다.")
        try:
            candidate = (static_root / full_path).resolve()
            inside = candidate.is_relative_to(static_root)
            candidate.is_file()  # 이름이 너무 길면 여기서 걸린다
        except (ValueError, OSError):
            return _serve_not_found(request)
        # `/x/..%2fadmin/`처럼 돌아서 온 것도 막는다. 관리자 화면은 제 주소로만 준다
        if inside and is_admin_path(f"/{candidate.relative_to(static_root).as_posix()}"):
            return _serve_not_found(request)
        if inside:
            rel = candidate.relative_to(static_root).as_posix()
            if rel in NOT_FOUND_FILES:
                return _serve_not_found(request)
            if (
                (static_root / "search" / "index.html").is_file()
                and not site.has_moved(request)
                and (moved := moved_search_address(rel, request.url.query))
            ):
                return RedirectResponse(url=moved, status_code=302, headers=page_headers)
            share = page_share(container, cfg.public_base_url, rel, request)
            if candidate.is_file() and candidate.suffix == ".html":
                return _serve_html_file(candidate, request, share=share)
            if candidate.is_file():
                return FileResponse(candidate, headers=_keep_for(full_path))
            index_in_dir = candidate / "index.html"
            if index_in_dir.is_file():
                return _serve_html_file(index_in_dir, request, share=share)
        return _serve_not_found(request)

    return app
