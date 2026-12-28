"""원문은 그대로인데 우리가 잘못 읽은 날을 바로잡았을 때, 어느 날이 어느 날이 되었는가."""

from __future__ import annotations

from app.domain.deadline_change import days_of
from app.domain.notice import Notice
from app.domain.reminder import DueNotice


def corrected_days(before: Notice, after: Notice) -> list[tuple[str, str]]:
    """(옛 마지막 날, 새 마지막 날). 이름이 같은 마감끼리, 하나씩뿐이면 이름이 달라도 잇는다."""
    was, now = days_of(before), days_of(after)
    pairs = [(was[name], now[name]) for name in was if name in now]
    if not pairs and len(was) == len(now) == 1:
        pairs = [(*was.values(), *now.values())]
    days = [(_last_day(old), _last_day(new)) for old, new in pairs]
    return [(old, new) for old, new in days if old != new]


def _last_day(ends_at: str) -> str:
    """알린 기록에 적힌 것과 같은 날."""
    return DueNotice("", "", ends_at, 0).ends_on
