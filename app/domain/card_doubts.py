"""상황 카드가 틀린 말을 하는지 본다. 학생이 보는 카드와 같은 자료(`PeriodFinder`)로 견준다."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.domain.journeys import Journey, JourneyBook
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice
from app.domain.periods import PeriodFinder, When
from app.domain.series import is_call
from app.domain.term import Term

ARRIVED_WITHIN_DAYS = 60
# 학생이 몰리는 날을 여는 상황. 여기서 찾는 마감이 처음 열리는 날마다 몰린다
CROWDED = "enroll/apply"
_STILL_OPEN = re.compile(r"신청해요|받아요|제출해요")


@dataclass(frozen=True, slots=True)
class Doubt:
    """화면에서 틀렸거나 틀릴 수 있는 한 자리. `id`는 까닭이 그대로면 날이 바뀌어도 같다."""

    id: str
    kind: str  # ended, dayless, stale, silent, busy
    title: str
    why: str
    day: str = ""
    url: str = ""


@dataclass(frozen=True, slots=True)
class Turn:
    """카드가 다음 날짜나 `마감`으로 넘어가는 때."""

    id: str
    title: str
    day: str
    url: str


def short_day(day: str) -> str:
    """`2026-12-18`을 `12.18`로."""
    _, month, on = day.split("-")
    return f"{int(month)}.{int(on)}"


def card_url(journey: Journey) -> str:
    return f"/theme/?id={journey.theme}&case={journey.id}"


class CardDoubts:
    def __init__(
        self,
        book: JourneyBook,
        dates: PeriodFinder,
        notices: Sequence[Notice],
        now: datetime,
    ) -> None:
        self._book = book
        self._dates = dates
        self._notices = notices
        # 결과 공지가 와도 끝난 신청은 끝난 것이다
        self._calls = [n for n in notices if is_call(n.title)]
        self._now = now

    def ended(self, journey: Journey, big: str) -> Doubt | None:
        """신청이 끝났고 다음 날도 모르는데 카드의 큰 말(`big`)이 아직 신청하라고 한다."""
        if not _STILL_OPEN.search(big):
            return None
        ended = [day for when in journey.leads() if (day := self._ended_on(when))]
        if not ended:
            return None
        day = max(ended)
        why = f"{short_day(day)} 마감"
        return Doubt(
            f"ended/{journey.key}/{day}", "ended", journey.label, why, day, card_url(journey)
        )

    def _ended_on(self, when: When) -> str:
        """이번 학기에 끝난 신청의 마지막 날. 이어서 신청할 날이나 다음 공지가 있으면 빈 글자다.

        카드를 만드는 `just_closed`를 부르지 않는다. 그것이 틀려도 여기서 알아보아야 한다.
        """
        told = [n for n in self._calls if when.cites(n.title)]
        past = [
            (end, n.posted_at, Term.named_in(n.title) or Term.at(end.date()))
            for n in told
            for d in n.actionable_deadlines()
            if _is_named(when, n, d) and (end := d.parse_end_datetime()) and end < self._now
        ]
        if not past:
            return ""
        end, posted_at, term = max(past, key=lambda found: found[:2])
        others = self._book.others(when)
        goes_on = any(
            d.kind is DeadlineKind.APPLY
            and (later := d.parse_end_datetime()) is not None
            and later >= self._now
            and not any(rule.in_notice(n.title) and rule.names(d.label) for rule in others)
            for n in told
            for d in n.actionable_deadlines()
        )
        ended = {n.id for n in told if any(_is_named(when, n, d) for d in n.actionable_deadlines())}
        # 날을 읽지 못한 다음 공지가 있으면 모른다. 같은 신청을 다시 안내한 글은 다음 공지가 아니다
        has_next = any(n.posted_at > posted_at and n.id not in ended for n in told)
        is_this_term = self._now.date().isoformat() <= term.ends_on
        if goes_on or has_next or not is_this_term:
            return ""
        return end.date().isoformat()

    def dayless(self) -> Iterator[Doubt]:
        """공지는 왔는데 날짜가 붙지 않은 단계. 오늘 올라온 것은 아직 읽는 중일 수 있다."""
        today = self._now.date()
        oldest = (today - timedelta(days=ARRIVED_WITHIN_DAYS)).isoformat()
        arrived = [
            n
            for n in self._calls
            if oldest <= n.posted_at[:10] < today.isoformat() and not n.eligibility.ended_quote
        ]
        told: set[tuple[str, str]] = set()
        for journey, place, when in self._book.places():
            here = [n for n in arrived if _is_dayless(when, n)]
            if not here or self._dates.find(when) is not None:
                continue
            for notice in here:
                if (key := (journey.key, notice.id)) in told:
                    continue
                told.add(key)
                yield Doubt(
                    f"dayless/{journey.key}/{notice.id}",
                    "dayless",
                    notice.title,
                    place,
                    notice.posted_at[:10],
                    f"/notice/?id={notice.id}",
                )

    def turns(self, until: date) -> list[Turn]:
        """앞으로 카드의 날짜가 바뀌는 날. 한 날에 끝나는 마감이 여럿이면 하나로 본다."""
        found: dict[tuple[str, str], Turn] = {}
        for journey in self._book.dated():
            for day in (d for when in journey.leads() for d in self._named(when)):
                end = day.parse_end_datetime()
                if end is None or not self._now <= end or end.date() > until:
                    continue
                on = day.ends_at[:10]
                turn = Turn(
                    f"turn/{journey.key}/{on}",
                    f"{journey.label}: {day.label} 끝",
                    on,
                    card_url(journey),
                )
                found.setdefault((journey.key, on), turn)
        return sorted(found.values(), key=lambda t: (t.day, t.id))

    def crowded_days(self) -> dict[str, str]:
        """앞으로 학생이 몰리는 날과 그 이름."""
        journey = self._book.get(CROWDED)
        if journey is None:
            return {}
        days: dict[str, str] = {}
        for when in journey.whens():
            for deadline in self._named(when):
                start = (deadline.starts_at or deadline.ends_at)[:10]
                if start >= self._now.date().isoformat():
                    days.setdefault(start, deadline.label)
        return days

    def _named(self, when: When | None) -> Iterator[DeadlineSpec]:
        for rule in when.chain() if when else ():
            for notice in self._notices:
                if rule.in_notice(notice.title):
                    yield from (d for d in notice.actionable_deadlines() if rule.names(d.label))


def _is_named(when: When, notice: Notice, day: DeadlineSpec) -> bool:
    return any(rule.in_notice(notice.title) and rule.names(day.label) for rule in when.chain())


def _is_dayless(when: When, notice: Notice) -> bool:
    """이 공지에서 날짜를 찾기로 했는데 그 이름의 날이 없다. 마감이 아예 없는 공지도 있다.

    `수강신청 기간(예정)`처럼 원문이 일정으로 적은 날은 이름을 알아본 것이다.
    """
    return when.cites(notice.title) and not any(
        _is_named(when, notice, d) for d in notice.deadlines
    )
