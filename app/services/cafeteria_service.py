"""함지마루 주간 식단 조회."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.domain.campus import DailyCafeteriaMenu
from app.domain.meals import TERM_OVER, MealTable, next_term_after, open_day
from app.ports.repositories import CampusInfoRepository

KST = ZoneInfo("Asia/Seoul")
_SHEETS = 8  # 끼니 이름과 가격은 최근 두 달 표에서 읽는다


def _now_kst() -> datetime:
    return datetime.now(KST).replace(tzinfo=None)


class CafeteriaService:
    def __init__(self, campus_repo: CampusInfoRepository) -> None:
        self._campus = campus_repo

    def get_week(self, week: str = "", now: datetime | None = None) -> dict[str, object]:
        """한 주의 식단. 식단이 없어도 월~금 다섯 칸과 끼니 줄은 늘 준다."""
        now = now or _now_kst()
        # 표가 없던 날에 남은 빈 주는 없는 것으로 본다
        weeks = {
            week_key: found
            for week_key, found in self._campus.list_meal_weeks().items()
            if any(d.corners for d in found[0])
        }
        # 토·일에는 다음 주를 본다
        ahead = 7 - now.weekday() if now.weekday() >= 5 else -now.weekday()
        this_week = (now.date() + timedelta(days=ahead)).isoformat()
        monday = _monday_of(week) or this_week
        stored, updated_at = weeks.get(monday, ([], ""))
        table = _table(weeks, monday)
        days = _five_days(monday, stored, table)
        reasons = [d.note for d in days if d.note]
        if any(d.corners for d in days):  # 하루만 쉬는 까닭은 그날 칸에만 적는다
            reasons = [r for r in reasons if TERM_OVER.search(r)]
        elif not stored and weeks and monday > max(weeks):
            reasons = _term_over(weeks[max(weeks)][0], monday)
        known = {*weeks, this_week}
        first = date.fromisoformat(monday)
        return {
            "location": "복지관 3층 함지마루",
            "today": now.strftime("%Y-%m-%d"),
            "week": monday,
            "label": _week_label(first),
            "range": _span_text(first, first + timedelta(days=4)),
            "prev": max((w for w in known if w < monday), default=""),
            "next": min((w for w in known if w > monday), default=""),
            "this_week": this_week,
            "notice": Counter(reasons).most_common(1)[0][0] if reasons else "",
            "updated_at": updated_at,
            "rows": [r.to_dict() for r in table.rows],
            "days": [d.to_dict(now) for d in days],
        }


def _table(weeks: dict[str, tuple[list[DailyCafeteriaMenu], str]], monday: str) -> MealTable:
    """그 주까지의 최근 표. 그 앞에 표가 없으면 가장 이른 표에서 끼니를 읽는다."""
    before = sorted(w for w in weeks if w <= monday)[-_SHEETS:] or sorted(weeks)[:1]
    return MealTable([day for w in before for day in weeks[w][0]])


def _five_days(
    monday: str, stored: list[DailyCafeteriaMenu], table: MealTable
) -> list[DailyCafeteriaMenu]:
    by_date = {d.date: open_day(d) for d in stored}
    out = []
    for offset in range(5):
        day = (date.fromisoformat(monday) + timedelta(days=offset)).isoformat()
        found = by_date.get(day) or DailyCafeteriaMenu(day, "")
        served = {c.name for c in found.corners}
        closed = {
            row.name: why
            for row in table.rows
            if row.name not in served
            and (why := found.closed.get(row.name) or table.why_closed(row.name, day))
        }
        out.append(replace(found, weekday="월화수목금"[offset], closed=closed))
    return out


def _term_over(last_week: list[DailyCafeteriaMenu], monday: str) -> list[str]:
    """마지막 표가 `급식 종료`로 끝났으면 다음 학기 전까지 이어서 보여 준다."""
    last = open_day(last_week[-1])
    term = next_term_after(date.fromisoformat(last.date))
    friday = date.fromisoformat(monday) + timedelta(days=4)
    return [last.note] if TERM_OVER.search(last.note) and friday < term else []


def _monday_of(raw: str) -> str:
    try:
        day = date.fromisoformat(raw[:10])
    except ValueError:
        return ""
    return (day - timedelta(days=day.weekday())).isoformat()


def _week_label(monday: date) -> str:
    """목요일이 든 달의 몇째 주인지로 부른다. 12월 28일 주는 12월 다섯째 주다."""
    thursday = monday + timedelta(days=3)
    nth = ("첫째", "둘째", "셋째", "넷째", "다섯째")[(thursday.day - 1) // 7]
    return f"{thursday.year}년 {thursday.month}월 {nth} 주"


def _span_text(first: date, last: date) -> str:
    return f"{first.month}.{first.day} ~ {last.month}.{last.day}"
