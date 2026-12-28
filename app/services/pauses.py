"""알림, 유료 AI, 수집을 하나씩 멈추고 다시 켠다.

멈췄는지만 저장한다. 다시 켜면 설정과 한도가 정한 대로만 돌아가고, 설정으로 꺼 둔 것은 켜지지
않는다. 서버를 다시 켜도 멈춘 채로 있다.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from threading import Lock
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.card_doubts import Doubt
from app.ports.ops import OpsRepository

KST = ZoneInfo("Asia/Seoul")
STATE = "pauses"
KEPT = 100  # 멈추고 켠 기록. `올라오면 알림`이 기다리는 두 달보다 오래 남는다
TELL_AFTER = timedelta(days=1)


class Switch(StrEnum):
    ALERTS = "alerts"
    AI = "ai"
    CRAWL = "crawl"


NAMES = {Switch.ALERTS: "알림", Switch.AI: "유료 AI", Switch.CRAWL: "수집"}
Gap = tuple[datetime, datetime]


@dataclass(frozen=True, slots=True)
class Press:
    """단추를 한 번 누른 것."""

    id: str
    paused: bool
    at: str
    by: str


class Pauses:
    def __init__(
        self,
        repo: OpsRepository,
        *,
        off: Collection[Switch] = (),
        off_parts: Mapping[Switch, Collection[str]] | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(KST),
    ) -> None:
        """`off`와 `off_parts`는 설정으로 꺼 둔 것. 화면에 보이기만 한다."""
        self._repo = repo
        self._off = off
        self._off_parts = off_parts or {}
        self._now = now
        self._writing = Lock()
        saved = repo.load_state(STATE) or {}
        # 기록은 오래되면 지우므로 지금 상태는 따로 둔다
        self._last = {key: Press(**press) for key, press in saved.get("last", {}).items()}
        self._log = tuple(Press(**press) for press in saved.get("log", ()))

    def is_paused(self, switch: Switch) -> bool:
        last = self._last.get(switch)
        return last is not None and last.paused

    def running_since(self, switch: Switch) -> float | None:
        """다시 켠 때. 멈춘 적이 없으면 0, 멈춰 있으면 None."""
        last = self._last.get(switch)
        if last is None:
            return 0.0
        return None if last.paused else datetime.fromisoformat(last.at).timestamp()

    def gaps(self, switch: Switch) -> list[Gap]:
        """멈춰 있던 때들. 아직 멈춰 있으면 지금까지다."""
        found, began = [], None
        for press in self._log:
            if press.id != switch:
                continue
            at = datetime.fromisoformat(press.at)
            if press.paused:
                began = at
            elif began is not None:
                found.append((began, at))
                began = None
        return [*found, (began, self._now())] if began is not None else found

    def press(self, switch: Switch, paused: bool, by: str) -> None:
        """이미 그 상태면 그대로 둔다. 멈춘 때가 새로 적히면 하루가 지난 것을 모른다."""
        with self._writing:
            if self.is_paused(switch) == paused:
                return
            press = Press(switch.value, paused, self._now().isoformat(timespec="seconds"), by)
            last = {**self._last, switch.value: press}
            log = (*self._log, press)[-KEPT:]
            body = {
                "last": {key: asdict(one) for key, one in last.items()},
                "log": [asdict(one) for one in log],
            }
            self._repo.save_states({STATE: body})
            self._last, self._log = last, log
        print(f"[pause] {NAMES[switch]} {'멈춤' if paused else '다시 켬'} ({by})", flush=True)

    def view(self) -> dict[str, Any]:
        return {
            "items": [self.view_of(switch) for switch in Switch],
            "log": [asdict(press) for press in reversed(self._log)],
        }

    def view_of(self, switch: Switch) -> dict[str, Any]:
        last = self._last.get(switch) or Press(switch.value, False, "", "")
        return {
            **asdict(last),
            "off": switch in self._off,
            "off_parts": list(self._off_parts.get(switch, ())),
        }

    def forgotten(self, now: datetime) -> list[Doubt]:
        """멈춘 지 하루가 지난 것."""
        found = []
        for switch in Switch:
            last = self._last.get(switch)
            if last is None or not last.paused:
                continue
            at = datetime.fromisoformat(last.at)
            if now - at >= TELL_AFTER:
                since = f"{at.month}.{at.day} {at:%H:%M} 중지"
                key, day = f"paused/{switch}/{last.at}", at.date().isoformat()
                found.append(Doubt(key, "paused", NAMES[switch], since, day, "/admin/#server"))
        return found
