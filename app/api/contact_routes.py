"""마감 알림 켜고 끄기, 오류와 의견 받기."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Cookie, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.adapters.ai.redactor import PiiRedactor
from app.adapters.push.web_push import MAX_ENDPOINT, BadSubscription
from app.api.guard import HOUR, RateLimiter, client_key
from app.container import AppContainer
from app.domain.reminder import PushSubscription
from app.domain.student import StudentProfile

SESSION_COOKIE = "bimadi_session"
REPORTS_PER_HOUR = 60  # 학교 와이파이는 모두 한 주소로 보인다
REPORTS_PER_DAY = 500
REPORTS_PER_CLIENT_A_DAY = 100  # 한 곳에서 하루치를 다 쓰지 못하게 한다
DAY = 24 * HOUR
TURNS_PER_HOUR = 300


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=80, max_length=100)
    auth: str = Field(min_length=20, max_length=32)


class PushPayload(BaseModel):
    endpoint: str = Field(min_length=12, max_length=MAX_ENDPOINT)
    keys: PushKeys


class EndpointPayload(BaseModel):
    endpoint: str = Field(min_length=12, max_length=MAX_ENDPOINT)


class ReportPayload(BaseModel):
    notice_id: str = Field(default="", max_length=120)
    kind: Literal["deadline", "benefit", "eligibility", "summary", "other"] = "other"
    detail: str = Field(default="", max_length=500)


def contact_router(
    container: AppContainer,
    limiter: RateLimiter,
    require_student: Callable[[str | None], StudentProfile],
    require_admin: Callable[[str], None],
) -> APIRouter:
    router = APIRouter()
    reminders = container.reminders
    redactor = PiiRedactor()

    def _count(rule: str, request: Request, limit: int, window: int = HOUR) -> None:
        client = client_key(request.client.host if request.client else "")
        if wait := limiter.hit(rule, client, limit, window):
            raise HTTPException(
                status_code=429,
                detail="요청이 많아요. 잠시 뒤 다시 해 주세요.",
                headers={"Retry-After": str(wait)},
            )

    @router.get("/api/v1/push/key")
    def push_key() -> dict[str, str]:
        return {"public_key": reminders.public_key}

    # 알림 주소를 아는 사람은 그 기기로 보낼 수 있다. 주소창과 기록에 남지 않게 본문으로 받는다
    @router.post("/api/v1/push/status")
    def push_status(
        payload: EndpointPayload,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, bool]:
        return {"on": reminders.is_on(require_student(session_cookie), payload.endpoint)}

    @router.put("/api/v1/push/subscription")
    def push_on(
        payload: PushPayload,
        request: Request,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, bool]:
        profile = require_student(session_cookie)
        _count("push", request, TURNS_PER_HOUR)
        device = PushSubscription(payload.endpoint, payload.keys.p256dh, payload.keys.auth)
        try:
            delivered = reminders.turn_on(profile, device)
        except BadSubscription as exc:
            raise HTTPException(
                status_code=400, detail="이 브라우저의 알림은 쓸 수 없어요."
            ) from exc
        if not delivered:
            raise HTTPException(status_code=502, detail="알림을 보내지 못했어요.")
        return {"on": True}

    @router.delete("/api/v1/push/subscription")
    def push_off(
        payload: EndpointPayload,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, bool]:
        reminders.turn_off(require_student(session_cookie), payload.endpoint)
        return {"on": False}

    @router.post("/api/v1/reports")
    def report(payload: ReportPayload, request: Request) -> dict[str, bool]:
        """누가 보냈는지는 적지 않는다."""
        detail = redactor.redact(payload.detail.strip())
        if payload.notice_id and container.notice_repo.get_by_id(payload.notice_id) is None:
            raise HTTPException(status_code=404, detail="공지를 찾을 수 없습니다.")
        if not payload.notice_id and not detail:
            raise HTTPException(status_code=400, detail="내용을 적어 주세요.")
        _count("report", request, REPORTS_PER_HOUR)
        _count("report-day", request, REPORTS_PER_CLIENT_A_DAY, DAY)
        now = datetime.now(UTC)
        if not container.counter.take("reports", now.date().isoformat(), REPORTS_PER_DAY):
            raise HTTPException(status_code=429, detail="요청이 많아요. 내일 다시 해 주세요.")
        container.reports.add(
            notice_id=payload.notice_id,
            kind=payload.kind,
            detail=detail,
            now_iso=now.isoformat(timespec="seconds"),
        )
        return {"received": True}

    @router.get("/api/v1/admin/reports")
    def list_reports(
        admin_token: str = Header(default="", alias="X-Admin-Token"),
    ) -> dict[str, Any]:
        require_admin(admin_token)
        return {"items": container.reports.recent()}

    return router
