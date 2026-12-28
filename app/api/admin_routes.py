"""관리자 화면(`/admin/`)과 그 화면이 부르는 주소. 토큰을 정해 두지 않았으면 모두 404다."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from anyio import CapacityLimiter, to_thread
from fastapi import (
    APIRouter,
    Cookie,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.adapters.ai.fix_folder import BadFixError
from app.adapters.push.web_push import PushResult
from app.api.admin_door import came_by_private_door
from app.api.guard import MINUTE, RateLimiter, client_key
from app.container import AppContainer
from app.services.admin_access import SESSION_SECONDS
from app.services.pauses import Switch
from app.services.traffic_report import RANGES, Window

ADMIN_COOKIE = "bimadi_admin"
API = "/api/v1/admin"
TRIES, TRIES_WINDOW = 10, 10 * MINUTE
HEADER_TRIES = 20  # 머리글로 토큰을 보내는 요청. 1분에
NO_STORE = {"Cache-Control": "no-store"}


class LoginPayload(BaseModel):
    token: str = Field(min_length=1, max_length=400)


class DonePayload(BaseModel):
    done: bool


class PausePayload(BaseModel):
    paused: bool
    by: str = Field(default="", max_length=20)


class CheckedPayload(BaseModel):
    checked: bool


def admin_router(
    container: AppContainer, limiter: RateLimiter, *, secure_cookie: bool
) -> APIRouter:
    """전용 문으로 들어오면 토큰을 묻지 않는다(주인이 정했다). 문이 없는 개발에서는 묻는다."""
    router = APIRouter()
    access = container.admin_access
    own_threads = CapacityLimiter(2)
    static_root = (container.config.static_dir / "admin").resolve()
    door = container.config.admin_port

    def _limit(rule: str, request: Request, limit: int, window: int) -> None:
        client = client_key(request.client.host if request.client else "")
        if wait := limiter.hit(rule, client, limit, window):
            raise HTTPException(
                status_code=429,
                detail="요청이 많아요. 잠시 뒤 다시 해 주세요.",
                headers={"Retry-After": str(wait)},
            )

    async def _configured() -> None:
        if not access.configured:
            raise HTTPException(status_code=404, detail="없는 주소입니다.")

    async def _admin(
        request: Request,
        response: Response,
        given: str = Header(default="", alias="X-Admin-Token"),
        session: str | None = Cookie(default=None, alias=ADMIN_COOKIE),
    ) -> None:
        await _configured()
        response.headers.update(NO_STORE)
        if came_by_private_door(request.scope, door) or access.knows(session):
            return
        if given:
            _limit("admin-header", request, HEADER_TRIES, MINUTE)
            if access.matches(given):
                return
        raise HTTPException(status_code=401, detail="들어가지 않았어요.", headers=NO_STORE)

    # ── 들어가기와 나가기 ───────────────────────────────────────────────
    @router.post(f"{API}/session", dependencies=[Depends(_configured)])
    def enter(payload: LoginPayload, request: Request, response: Response) -> dict[str, bool]:
        # 맞은 것도 센다. 틀린 것만 세면 막힌 동안에도 맞는지 알아낼 수 있다
        _limit("admin-login", request, TRIES, TRIES_WINDOW)
        if not access.matches(payload.token.strip()):
            raise HTTPException(status_code=401, detail="토큰이 맞지 않아요.", headers=NO_STORE)
        response.set_cookie(
            key=ADMIN_COOKIE,
            value=access.issue(),
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="strict",
            secure=secure_cookie,
            path=API,
        )
        response.headers.update(NO_STORE)
        return {"ok": True}

    @router.delete(f"{API}/session", dependencies=[Depends(_configured)])
    def leave(response: Response) -> dict[str, bool]:
        response.delete_cookie(
            ADMIN_COOKIE, path=API, httponly=True, samesite="strict", secure=secure_cookie
        )
        return {"ok": True}

    # ── 대시보드 ────────────────────────────────────────────────────────
    @router.get(f"{API}/overview", dependencies=[Depends(_admin)])
    async def dashboard(
        request: Request,
        span: str = Query(default="1h", alias="range", pattern=f"^({'|'.join(RANGES)})$"),
        start: int | None = Query(default=None, alias="from", ge=0),
        end: int | None = Query(default=None, alias="to", ge=0),
    ) -> dict[str, Any]:
        now = time.time()
        window = (
            Window.last(RANGES[span], now)
            if start is None or end is None
            else Window.between(start, end, now)
        )
        # 학생의 요청으로 스레드풀이 가득 찬 때에도 봐야 한다. 줄을 따로 선다
        view = await to_thread.run_sync(container.dashboard.view, window, limiter=own_threads)
        return {**view, "needs_token": not came_by_private_door(request.scope, door)}

    # ── 의견함 ─────────────────────────────────────────────────────────
    @router.get(f"{API}/inbox", dependencies=[Depends(_admin)])
    def inbox(
        state: Literal["new", "checked"] = "new", limit: int = Query(default=50, ge=1, le=500)
    ) -> dict[str, Any]:
        return {
            "counts": container.reports.counts(),
            "items": container.reports.inbox(checked=state == "checked", limit=limit),
        }

    @router.put(f"{API}/inbox/{{report_id}}", dependencies=[Depends(_admin)])
    def set_checked(report_id: int, payload: CheckedPayload) -> dict[str, Any]:
        checked_at = datetime.now(UTC).isoformat(timespec="seconds") if payload.checked else ""
        if not container.reports.set_checked(report_id, checked_at):
            raise HTTPException(status_code=404, detail="없는 의견이에요.")
        return {"id": report_id, "checked_at": checked_at}

    # ── 다시 볼 답 ─────────────────────────────────────────────────────
    @router.get(f"{API}/answers", dependencies=[Depends(_admin)])
    def answers() -> dict[str, Any]:
        return {"items": container.questions.to_review()}

    @router.get(f"{API}/notices", dependencies=[Depends(_admin)])
    def notices() -> dict[str, Any]:
        return {"items": container.notice_review.items()}

    @router.get(f"{API}/deadline-ids", dependencies=[Depends(_admin)])
    def deadline_ids() -> dict[str, Any]:
        return container.deadline_compare.view()

    # ── 공지 하나 바로잡기 ──────────────────────────────────────────────
    @router.get(f"{API}/notices/{{notice_id}}", dependencies=[Depends(_admin)])
    def notice(notice_id: str) -> dict[str, Any]:
        found = container.fixes.view(notice_id)
        if found is None:
            raise HTTPException(status_code=404, detail="없는 공지예요.")
        return found

    @router.post(f"{API}/notices/{{notice_id}}/reread", dependencies=[Depends(_admin)])
    def reread(notice_id: str) -> dict[str, str]:
        state = container.fixes.reread(notice_id)
        if state is None:
            raise HTTPException(status_code=404, detail="다시 읽을 수 없는 공지예요.")
        return {"state": state}

    @router.delete(f"{API}/notices/{{notice_id}}/fix", dependencies=[Depends(_admin)])
    def remove_fix_of(notice_id: str) -> dict[str, bool]:
        if not container.fixes.remove_from(notice_id):
            raise HTTPException(status_code=404, detail="이 공지에는 고침이 없어요.")
        return {"ok": True}

    @router.get(f"{API}/fixes", dependencies=[Depends(_admin)])
    def fixes() -> dict[str, Any]:
        return {"items": container.fixes.items()}

    @router.put(f"{API}/fixes/{{name}}", dependencies=[Depends(_admin)])
    def put_fix(
        name: str, rows: list[dict[str, Any]], confirm: bool = Query(default=False)
    ) -> dict[str, Any]:
        try:
            return container.fixes.put(name, rows, is_confirmed=confirm)
        except BadFixError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.delete(f"{API}/fixes/{{name}}", dependencies=[Depends(_admin)])
    def remove_fix(name: str, every: bool = Query(default=False, alias="all")) -> dict[str, bool]:
        """묶음을 통째로 지운다. 한 묶음에 수십 건이 들어 있어 화면에서는 부르지 않는다."""
        if not every:
            raise HTTPException(status_code=409, detail="묶음을 모두 지우려면 all=1이 있어야 해요.")
        try:
            is_removed = container.fixes.remove(name)
        except BadFixError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not is_removed:
            raise HTTPException(status_code=404, detail="없는 고침이에요.")
        return {"ok": True}

    # ── 멈춤 단추 ───────────────────────────────────────────────────────
    @router.get(f"{API}/pauses", dependencies=[Depends(_admin)])
    def pauses() -> dict[str, Any]:
        return container.pauses.view()

    @router.put(f"{API}/pauses/{{name}}", dependencies=[Depends(_admin)])
    def set_paused(name: str, payload: PausePayload) -> dict[str, Any]:
        if name not in set(Switch):
            raise HTTPException(status_code=404, detail="없는 단추예요.")
        switch = Switch(name)
        by = " ".join(payload.by.split()) or "관리자 화면"
        container.pauses.press(switch, payload.paused, by)
        return container.pauses.view_of(switch)

    # ── 운영 달력 ───────────────────────────────────────────────────────
    @router.get(f"{API}/upkeep", dependencies=[Depends(_admin)])
    def upkeep() -> dict[str, Any]:
        return container.upkeep.view()

    @router.put(f"{API}/upkeep/{{task_id}}", dependencies=[Depends(_admin)])
    def set_done(task_id: str, payload: DonePayload) -> dict[str, str]:
        done_at = container.upkeep.set_done(task_id, payload.done)
        if done_at is None:
            raise HTTPException(status_code=404, detail="없는 할 일이에요.")
        return {"id": task_id, "done_at": done_at}

    # ── 경고 받을 휴대폰 ───────────────────────────────────────────────
    @router.get(f"{API}/operator", dependencies=[Depends(_admin)])
    def operator() -> dict[str, int]:
        return {"devices": container.operator_alerts.device_count()}

    @router.post(f"{API}/operator", dependencies=[Depends(_admin)])
    def operator_link() -> dict[str, str]:
        code = container.operator_alerts.new_code()
        return {"url": f"{container.config.public_base_url}/operator?code={code}"}

    @router.post(f"{API}/operator/deadline", dependencies=[Depends(_admin)])
    def operator_deadline() -> dict[str, int]:
        """마감 알림이 폰에 어떻게 뜨는지 본다."""
        results = container.reminders.rehearse(container.operator_alerts.student_id)
        if not results:
            raise HTTPException(status_code=404, detail="이어진 기기나 남은 마감이 없어요.")
        return {"devices": len(results), "sent": results.count(PushResult.SENT)}

    @router.delete(f"{API}/operator", dependencies=[Depends(_admin)])
    def operator_unlink() -> dict[str, bool]:
        container.operator_alerts.unpair()
        return {"ok": True}

    # ── 화면. 숫자는 들어 있지 않다 ─────────────────────────────────────
    @router.get("/admin", dependencies=[Depends(_configured)])
    @router.get("/admin/{name:path}", dependencies=[Depends(_configured)])
    def page(name: str = "") -> Response:
        file = _file_in(static_root, name)
        if file is None:
            raise HTTPException(status_code=404, detail="없는 주소입니다.")
        return FileResponse(file, headers=NO_STORE)

    return router


def _file_in(root: Path, name: str) -> Path | None:
    try:
        file = (root / (name or "index.html")).resolve()
        return file if file.is_relative_to(root) and file.is_file() else None
    except (ValueError, OSError):  # 이름이 너무 길거나 쓸 수 없는 글자가 있다
        return None
