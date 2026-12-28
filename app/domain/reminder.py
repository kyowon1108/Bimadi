"""마감 알림. 언제 보내고 무엇이라고 쓰는지만 정한다."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.domain.deadline_text import one_day_window

REMIND_BEFORE_DAYS = (3, 1)  # 알림이 많으면 끈다. 마감 하나에 두 번만 보낸다
SAVED_ONLY_DAYS = (1,)  # 찜만 하고 일정에 등록하지 않은 공지
_LISTED = 3


@dataclass(frozen=True, slots=True)
class PushSubscription:
    """알림을 켠 기기 하나."""

    endpoint: str
    p256dh: str
    auth: str


@dataclass(frozen=True, slots=True)
class PushMessage:
    title: str
    body: str
    url: str
    tag: str

    def to_dict(self) -> dict[str, str]:
        return {"title": self.title, "body": self.body, "url": self.url, "tag": self.tag}


@dataclass(frozen=True, slots=True)
class DueNotice:
    notice_id: str
    title: str
    ends_at: str
    days_left: int
    starts_at: str = ""
    copies: frozenset[str] = frozenset()  # 다른 게시판에 올라온 같은 공지. 자신도 들어 있다

    @property
    def ends_on(self) -> str:
        """신청할 수 있는 마지막 날. 알린 기록의 열쇠라 0시 마감과 그날 저녁 마감이 갈려야 한다."""
        day = self.ends_at[:10]
        if self.ends_at[11:16] != "00:00":
            return day
        return (date.fromisoformat(day) - timedelta(days=1)).isoformat()

    @property
    def when(self) -> str:
        return "내일" if self.days_left == 1 else f"{self.days_left}일 뒤"

    @property
    def window(self) -> str:
        return one_day_window(self.starts_at, self.ends_at)

    @property
    def headline(self) -> str:
        """그날 여는 신청은 `내일 신청`, 나머지는 `내일 마감`."""
        return f"{self.when} {'신청' if self.window else '마감'}"

    @property
    def until(self) -> str:
        """`1월 7일 18:00까지`. 하루 안에 열고 닫으면 `2월 18일 10:00~15:00`."""
        _, month, day = self.ends_at[:10].split("-")
        if window := self.window:
            return f"{int(month)}월 {int(day)}일 {window}"
        clock = self.ends_at[11:16]
        shown = {"": "", "23:59": "", "00:00": " 0시"}.get(clock, f" {clock}")
        return f"{int(month)}월 {int(day)}일{shown}까지"


def last_day(end: datetime) -> date:
    """신청할 수 있는 마지막 날. 0시에 끝나면 그 전날이다."""
    return (end - timedelta(minutes=1)).date() if (end.hour, end.minute) == (0, 0) else end.date()


TURNED_ON = PushMessage(
    "마감 알림을 켰어요",
    "등록한 일정의 마감 3일 전과 하루 전에 알려 드려요",
    "/schedule/",
    "turned-on",
)


def compose(due: Sequence[DueNotice]) -> PushMessage:
    """하루치를 한 번에 알린다. 급한 것이 먼저다."""
    first, *rest = ordered = sorted(due, key=lambda d: (d.days_left, d.ends_at, d.title))
    tag = f"due-{first.ends_at[:10]}-{first.days_left}"
    if not rest:
        url = f"/notice/?id={first.notice_id}"
        return PushMessage(first.headline, f"{first.title}\n{first.until}", url, tag)
    lines = [f"{d.when} {d.title}" for d in ordered[:_LISTED]]
    if len(ordered) > _LISTED:
        lines.append(f"외 {len(ordered) - _LISTED}건")
    return PushMessage(f"곧 마감되는 공지 {len(ordered)}건", "\n".join(lines), "/saved/", tag)
