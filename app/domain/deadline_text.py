"""마감과 행사의 때를 글자로 쓴다. 공유 설명, 달력 파일, 알림이 같은 규칙을 쓴다."""

from __future__ import annotations

from datetime import datetime

WEEKDAYS = "월화수목금토일"


def clock_of(moment: str | None) -> str:
    """`15:00`. 시각이 없거나 하루의 끝을 뜻하면 빈 글자다."""
    clock = (moment or "")[11:16]
    return "" if clock in ("00:00", "23:59") else clock


def one_day_window(starts_at: str | None, ends_at: str) -> str:
    """하루 안에 열고 닫으면 `10:00~15:00`, 닫는 시각을 모르면 `10:00~`. 아니면 빈 글자다."""
    opens, closes = clock_of(starts_at), clock_of(ends_at)
    if not opens or (starts_at or "")[:10] != ends_at[:10] or (closes and opens >= closes):
        return ""
    return f"{opens}~{closes}"


def has_opened(starts_at: str | None, now: datetime) -> bool:
    return not starts_at or starts_at[:16] <= now.strftime("%Y-%m-%dT%H:%M")[: len(starts_at)]


def due_text(starts_at: str | None, ends_at: str, now: datetime) -> str:
    """`~2.18 (목) 15:00`. 열리기 전에는 여는 때도 쓴다.

    하루면 `2.18 (목) 10:00~15:00`, 여러 날이면 `1.4 ~ 1.10 (일) 17:00`. 화면의 줄과 같은 글자다.
    """
    end = datetime.fromisoformat(ends_at[:10])
    day = f"{end.month}.{end.day} ({WEEKDAYS[end.weekday()]})"
    until = " ".join(part for part in (day, clock_of(ends_at)) if part)
    window = one_day_window(starts_at, ends_at)
    if not has_opened(starts_at, now):
        if window:
            return f"{day} {window}"
        begin = datetime.fromisoformat((starts_at or "")[:10])
        if begin < end:
            return f"{begin.month}.{begin.day} ~ {until}"
    return f"~{until}"
