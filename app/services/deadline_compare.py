"""번호로 찾기를 켜기 전에, 날마다 두 길을 견줘 다른 수와 까닭을 적는다.

학생의 번호나 이름은 적지 않는다. 남기는 것은 수와 공지 번호뿐이다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from time import perf_counter, sleep
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.deadline_compare import Why, compare
from app.ports.ops import OpsRepository
from app.ports.repositories import NoticeRepository
from app.services.campus_services import ScheduleService

KST = ZoneInfo("Asia/Seoul")
STATE = "deadline_compare"
FROM_HOUR = 8  # 9시 알림보다 먼저 본다
KEEP_DAYS = 30
REST_S = 1.0  # 번호를 붙이다 쉬는 동안 다른 요청이 지나간다
MOST_NOTICES = 5  # 까닭마다 적어 두는 공지


class DeadlineCompare:
    def __init__(
        self,
        schedule: ScheduleService,
        notices: NoticeRepository,
        state: OpsRepository,
        *,
        is_switched_on: bool,
        now: Callable[[], datetime] = lambda: datetime.now(KST),
        rest: Callable[[float], None] = sleep,
    ) -> None:
        self._schedule = schedule
        self._notices = notices
        self._state = state
        self._is_switched_on = is_switched_on
        self._now = now
        self._rest = rest
        self._linked_on = ""  # 등록에 번호가 있는지 마지막으로 본 날

    def step(self) -> bool:
        """번호가 없는 것에 붙이고, 하루에 한 번 견준다. 번호로 찾기 시작했으면 견줄 옛길이 없다."""
        self.number_missing()
        now = self._now()
        if self._is_switched_on or now.hour < FROM_HOUR:
            return False
        days = self._days()
        today = now.date().isoformat()
        if days and days[0]["day"] == today:
            return False
        since = str(days[0]["at"]) if days else ""
        oldest = (now.date() - timedelta(days=KEEP_DAYS)).isoformat()
        kept = [d for d in days if d["day"] > oldest]
        self._state.save_states({STATE: {"days": [self._compare(now, since), *kept]}})
        return True

    def number_missing(self) -> None:
        """새로 배포했거나 앞 판이 적은 것. 켤 때 하면 그만큼 사이트가 늦게 열려 뒤에서 한다."""
        numbered = 0
        while some := self._notices.number_deadlines():
            numbered += some
            self._rest(REST_S)
        today = self._now().date().isoformat()
        if not numbered and self._linked_on == today:
            return  # 새로 등록하는 것에는 그때 번호가 붙는다
        self._linked_on = today
        linked, left = self._schedule.number_saved()
        if numbered or linked:
            print(f"[db] 마감 번호: 공지 {numbered}, 등록 {linked}, 잇지 않은 {left}", flush=True)

    def view(self) -> dict[str, Any]:
        """새 날이 앞이다."""
        return {"is_switched_on": self._is_switched_on, "days": self._days()}

    def _days(self) -> list[dict[str, Any]]:
        return list((self._state.load_state(STATE) or {}).get("days", []))

    def _compare(self, now: datetime, since: str) -> dict[str, Any]:
        began, at = perf_counter(), datetime.now(UTC).isoformat(timespec="seconds")
        count: Counter[str] = Counter()
        why: dict[Why, Counter[str]] = {}
        for bm, notice in self._schedule.everyone_registered():
            for one in compare(notice, bm.picks, now.replace(tzinfo=None)):
                count["registered"] += 1
                count["without_number"] += not one.has_number
                count["told"] += one.told
                count["told_differently"] += one.told != one.told_by_number
                if one.why:
                    why.setdefault(one.why, Counter())[notice.id] += 1
        reasons = [
            {
                "why": reason.value,
                "count": found.total(),
                "notices": [uid for uid, _ in found.most_common(MOST_NOTICES)],
            }
            for reason, found in sorted(why.items(), key=lambda x: -x[1].total())
        ]
        return {
            "day": now.date().isoformat(),
            "at": at,
            "registered": count["registered"],
            "without_number": count["without_number"],
            "different": sum(found.total() for found in why.values()),
            "unknown": why[Why.UNKNOWN].total() if Why.UNKNOWN in why else 0,
            "reasons": reasons,
            "told": count["told"],
            "told_differently": count["told_differently"],
            # 그사이 다시 읽힌 것이 없으면 두 길이 같아도 견준 것이 아니다. 첫날은 모른다
            "handed_down": self._notices.numbers_handed_down(since) if since else None,
            "took_ms": round((perf_counter() - began) * 1000),
        }
