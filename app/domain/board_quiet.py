"""게시판이 끊겼는지, 원래 조용한지. 지난 1년에 글이 올라온 간격으로 가른다."""

from __future__ import annotations

import math
from collections.abc import Collection
from datetime import date, datetime, timedelta

FEWEST_DAYS = 10  # 1년에 글이 올라온 날이 이보다 적으면 평소 간격을 알 수 없다
SHORTEST, LONGEST = 21, 60
OVER_THE_WORST = 1.5  # 방학마다 조용한 곳이 있어, 지난해 가장 긴 침묵도 훌쩍 넘어야 한다
# 게시판을 보는 시간과 주기. 교직원이 글을 올리는 낮에 자주 보고, 저녁에는 한 시간에 한 번만 본다
OPENS, EVENING, CLOSES = 9, 18, 23
MAIN_EVERY_S = 10 * 60.0  # 낮의 학교 본부
LIST_EVERY_S = 30 * 60.0  # 낮의 학과와 부서
EVENING_EVERY_S = 60 * 60.0  # 저녁의 모든 게시판


def quiet_limit(posted: Collection[date], today: date) -> int | None:
    """새 글이 며칠 넘게 없으면 이상한가. 알 수 없으면 None."""
    year = sorted({d for d in posted if today - timedelta(days=365) <= d <= today})
    if len(year) < FEWEST_DAYS:
        return None
    gaps = sorted((b - a).days for a, b in zip(year, year[1:], strict=False))
    usual = gaps[math.ceil(len(gaps) * 0.9) - 1]
    limit = min(LONGEST, max(SHORTEST, usual * 3))
    return max(limit, math.floor(gaps[-1] * OVER_THE_WORST))


def quiet_days(posted: Collection[date], today: date) -> int:
    """새 글이 끊긴 것으로 보이면 며칠째인지. 아니면 0."""
    limit = quiet_limit(posted, today)
    silent = (today - max((d for d in posted if d <= today), default=today)).days
    return silent if limit is not None and silent > limit else 0


def daytime_hours(start: datetime, end: datetime) -> float:
    """두 때 사이에서 게시판을 보는 시간만 센다."""
    hours, day = 0.0, start.date()
    while day <= end.date():
        opens = datetime(day.year, day.month, day.day, OPENS, tzinfo=start.tzinfo)
        shuts = opens.replace(hour=CLOSES)
        hours += max(0.0, (min(end, shuts) - max(start, opens)).total_seconds()) / 3600
        day += timedelta(days=1)
    return hours
