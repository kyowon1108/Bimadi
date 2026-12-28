"""이번 학기 할 일: 보기, 단계 끝내기, 되돌리기, 신청 안 함."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Cookie, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, Field

from app.api.contact_routes import SESSION_COOKIE
from app.domain.student import StudentProfile
from app.services.term_service import TermService

OLDEST = datetime(2020, 1, 1, tzinfo=UTC)  # 시간대를 바꾸다 넘치는 때(0001년)를 받지 않는다


class StepPayload(BaseModel):
    key: str = Field(min_length=1, max_length=160)
    step: str = Field(min_length=1, max_length=80)
    done: bool
    at: AwareDatetime | None = Field(default=None, ge=OLDEST)  # 되돌릴 때 처음 끝낸 때


class TaskPayload(BaseModel):
    key: str = Field(min_length=1, max_length=160)
    step: str = Field(default="", max_length=80)  # 비어 있으면 이 일의 것 모두


class FollowPayload(BaseModel):
    key: str = Field(min_length=1, max_length=160)
    follow: bool


def term_router(
    term: TermService,
    current_student: Callable[[str | None], StudentProfile | None],
    require_student: Callable[[str | None], StudentProfile],
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v1/term")
    def view(
        response: Response,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return term.view(current_student(session_cookie))

    @router.put("/api/v1/term/steps")
    def mark(
        payload: StepPayload,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        profile = require_student(session_cookie)
        if not term.mark(profile, payload.key, payload.step, done=payload.done, at=payload.at):
            raise HTTPException(status_code=404, detail="이번 학기에 없는 일이에요")
        return term.view(profile)

    @router.put("/api/v1/term/give-up")
    def give_up(
        payload: TaskPayload,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        profile = require_student(session_cookie)
        if not term.give_up(profile, payload.key, payload.step):
            raise HTTPException(status_code=404, detail="등록한 마감이 없어요")
        return term.view(profile)

    @router.put("/api/v1/term/follow")
    def follow(
        payload: FollowPayload,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        profile = require_student(session_cookie)
        if not term.follow(profile, payload.key, on=payload.follow):
            raise HTTPException(status_code=404, detail="이번 학기에 없는 일이에요")
        return term.view(profile)

    return router
