"""시간대별 차등 동기화 스케줄러 (평일 낮 20분/저녁 30분/07:35, 주말 2시간, 심야 중지)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.services.monitor.job_board import JobBoard
from app.services.sync_service import CampusSyncService

KST = ZoneInfo("Asia/Seoul")


class SyncScheduler:
    """백그라운드 데몬 스레드로 학교 서버 예절에 맞춘 증분 동기화를 실행한다."""

    def __init__(
        self,
        sync_service: CampusSyncService,
        *,
        run_startup_sync: bool = True,
        night_step: Callable[[], None] | None = None,
        daily_step: Callable[[], object] | None = None,
        catch_up: Callable[[], object] | None = None,
        jobs: JobBoard | None = None,
    ) -> None:
        self._sync = sync_service
        self._run_startup = run_startup_sync
        self._night_step = night_step
        self._daily_step = daily_step
        self._catch_up = catch_up
        self._jobs = jobs
        self._last_daily = ""
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_slot = ""

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop, name="bimadi-sync-scheduler", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def should_run_startup_sync(self, now: datetime | None = None) -> bool:
        """심야 중지 시간대에는 상세를 읽은 공지가 0건일 때만 초기 1회 실행한다."""
        if self._sync.count_detailed_notices() == 0:
            return True
        if not self._run_startup:
            return False
        current = now or datetime.now(KST)
        slot, _ = self._decide_slot(current)
        return bool(slot)

    def _run_daily(self, now: datetime) -> None:
        """하루에 한 번 하는 정리. 수집이 실패해도 따로 돈다."""
        day = now.strftime("%Y-%m-%d")
        if self._daily_step is None or self._last_daily == day:
            return
        self._last_daily = day
        try:
            with self._watched("daily-cleanup"):
                self._daily_step()
        except Exception as exc:
            print(f"[scheduler] 하루 정리 실패: {type(exc).__name__}", flush=True)

    def _loop(self) -> None:
        try:
            now = datetime.now(KST)
            if self.should_run_startup_sync(now) and not self._stop_event.is_set():
                slot, _ = self._decide_slot(now)
                if slot:
                    self._last_slot = slot
                with self._watched("board-sync"):
                    self._sync.sync_once(
                        include_campus_portal=True, max_details=4, one_per_server=True
                    )
        except Exception as exc:
            print(f"[scheduler] 초기 동기화 실패: {type(exc).__name__}", flush=True)

        while not self._stop_event.is_set():
            self._run_daily(datetime.now(KST))
            try:
                now = datetime.now(KST)
                slot, include_portal = self._decide_slot(now)
                if slot and slot != self._last_slot:
                    self._last_slot = slot
                    with self._watched("board-sync"):
                        self._sync.sync_once(
                            include_campus_portal=include_portal,
                            max_details=3,
                            one_per_server=True,
                            lists_watched=self._catch_up is not None,
                        )
                # 새 공지를 읽지 않는 새벽 1~6시에 지난 공지를 채운다
                if self._night_step is not None and 1 <= now.hour < 6:
                    with self._watched("night-backfill"):
                        self._night_step()
                if self._catch_up is not None:
                    self._catch_up()
            except Exception as exc:
                print(f"[scheduler] 주기 실행 오류: {type(exc).__name__}", flush=True)
            self._plan_next(datetime.now(KST))
            if self._stop_event.wait(30):
                break

    def _watched(self, name: str) -> AbstractContextManager[None]:
        return self._jobs.run(name) if self._jobs is not None else nullcontext()

    def _plan_next(self, now: datetime) -> None:
        """다음 수집이 언제인지 적는다. 주말 밤에는 열한 시간 뒤일 수도 있다."""
        if self._jobs is None:
            return
        at = now.replace(second=0, microsecond=0)
        for _ in range(24 * 60):
            at += timedelta(minutes=1)
            slot, _ = self._decide_slot(at)
            if slot and slot != self._last_slot:
                self._jobs.plan("board-sync", at.timestamp())
                return

    @staticmethod
    def _decide_slot(now: datetime) -> tuple[str, bool]:
        weekday = now.weekday() < 5
        hm = now.hour * 60 + now.minute
        day_key = now.strftime("%Y-%m-%d")

        if weekday:
            # 평일 07:35 학식 + 학사일정 갱신
            if now.hour == 7 and 35 <= now.minute <= 45:
                return f"{day_key}-portal", True
            # 평일 낮 08:55 ~ 19:05 (20분 간격, 총 31회로 일일 한도 내 여유 확보)
            if 8 * 60 + 55 <= hm <= 19 * 60 + 5:
                slot_idx = (hm - (8 * 60 + 55)) // 20
                return f"{day_key}-d-{slot_idx:02d}", False
            # 평일 저녁 19:30 ~ 23:55 (30분 간격, 총 9회)
            if 19 * 60 + 30 <= hm <= 23 * 60 + 55:
                return f"{day_key}-e-{now.hour:02d}-{now.minute // 30}", False
            return "", False

        # 주말 09:00 ~ 22:00 (2시간 간격)
        if 9 <= now.hour <= 22:
            return f"{day_key}-w-{now.hour // 2}", False
        return "", False
