"""`올라오면 알림` 켜고 끄기."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Cookie, HTTPException

from app.domain.student import StudentProfile
from app.services.opening_service import OpeningService

SESSION_COOKIE = "bimadi_session"
URL = "/api/v1/upcoming/watches"


def opening_router(
    openings: OpeningService,
    current_student: Callable[[str | None], StudentProfile | None],
    require_student: Callable[[str | None], StudentProfile],
) -> APIRouter:
    router = APIRouter()

    @router.get(URL)
    def watches(
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, list[str]]:
        profile = current_student(session_cookie)
        return {"ids": openings.ids_of(profile) if profile else []}

    @router.put(URL + "/{upcoming_id}")
    def start(
        upcoming_id: str,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, list[str]]:
        profile = require_student(session_cookie)
        if not openings.start(profile, upcoming_id):
            raise HTTPException(status_code=404, detail="기다릴 수 있는 공지가 아니에요")
        return {"ids": openings.ids_of(profile)}

    @router.delete(URL + "/{upcoming_id}")
    def stop(
        upcoming_id: str,
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, list[str]]:
        profile = require_student(session_cookie)
        openings.stop(profile, upcoming_id)
        return {"ids": openings.ids_of(profile)}

    return router
