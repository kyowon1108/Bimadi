"""상황에 맞는 날짜를 지금 공지와 학사일정에서 찾는다. 못 찾으면 비운다. 지어내지 않는다."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any

from app.domain.deadline_audience import (
    grade_name,
    is_for,
    is_others_turn,
    is_same_turn,
    label_fits_grade,
    tight,
    whose,
    without_group,
)
from app.domain.deadline_label import TAKES_BACK
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice
from app.domain.plain_words import undot
from app.domain.term import Term

NEXT_WITHIN_DAYS = 7
CLOSED_FOR_DAYS = 30  # 학기가 곧 바뀌어도 끝난 신청은 이만큼 `마감`이라고 보인다
EXPECT_WITHIN_MONTHS = 6  # 이보다 먼 달은 학교가 해를 잘못 적은 것으로 본다
_NTH_ROUND = re.compile(r"\d차")
_NTH_DAY = re.compile(r"\d\s*일\s*차")


@dataclass(frozen=True, slots=True)
class Mention:
    """다른 공지가 `화도/동해장학금 신청 : 2027년 1월 예정`이라고 미리 알린 말을 찾는 법."""

    notice: str  # 그 말이 적힌 공지의 제목(정규식)
    says: str  # 달 바로 앞에 적힌 이름. 띄어쓰기는 견주지 않는다

    def month_in(self, body: str) -> tuple[int, int] | None:
        """(해, 달). `5월 예정`처럼 해가 없으면 어느 해인지 몰라 쓰지 않는다."""
        name = r"\s*".join(re.escape(letter) for letter in tight(self.says))
        found = re.search(
            rf"{name}\s*[:：]\s*(20\d\d)\s*년\s*(1[0-2]|0?[1-9])\s*월[^\n)]{{0,6}}예정", body
        )
        return (int(found[1]), int(found[2])) if found else None


@dataclass(frozen=True, slots=True)
class When:
    """날짜를 찾는 말. 공지에서 먼저 찾고, 끝났으면 `otherwise`를, 그래도 없으면 학사일정을 본다."""

    calendar: str = ""
    notice: str = ""  # 공지 제목(정규식)
    deadline: str = ""  # 마감 이름(정규식). 띄어쓰기는 견주지 않는다
    unless: str = ""  # 제목에 이 말이 있으면 다른 공지다
    note: str = ""  # 무엇의 날짜인지 날짜 옆에 붙이는 말
    expect: Mention | None = None  # 아직 공지가 없을 때 몇 월인지 알 수 있는 곳
    otherwise: When | None = None

    @classmethod
    def of(cls, raw: Mapping[str, Any] | None) -> When | None:
        if not raw:
            return None
        own = {k: v for k, v in raw.items() if k not in ("or", "expect")}
        expect = Mention(**raw["expect"]) if raw.get("expect") else None
        return cls(**own, expect=expect, otherwise=cls.of(raw.get("or")))

    def chain(self) -> Iterator[When]:
        at: When | None = self
        while at is not None:
            yield at
            at = at.otherwise

    def in_notice(self, title: str) -> bool:
        if not self.notice or re.search(self.notice, title) is None:
            return False
        return not self.unless or re.search(self.unless, title) is None

    def cites(self, title: str) -> bool:
        return any(w.in_notice(title) for w in self.chain())

    def in_event(self, title: str) -> bool:
        return bool(self.calendar) and self.calendar in title

    def names(self, label: str) -> bool:
        """`졸업연기`를 찾을 때 `졸업연기 취소`는 신청하는 날이 아니다."""
        if re.search(tight(self.deadline), tight(label)) is None:
            return False
        return TAKES_BACK.search(label) is None or TAKES_BACK.search(self.deadline) is not None

    def is_exactly(self, label: str) -> bool:
        return tight(self.deadline) == tight(label)


@dataclass(frozen=True, slots=True)
class Part:
    """단과대학마다 갈린 날 하나."""

    name: str
    starts_at: str
    ends_at: str

    def to_dict(self) -> dict[str, str]:
        return {"name": undot(self.name), "starts_at": self.starts_at, "ends_at": self.ends_at}


@dataclass(frozen=True, slots=True)
class Closed:
    """이번 학기에 끝난 신청."""

    ends_at: str
    nth: str  # `1차`. 다음 차수가 남았을 수 있어 `마감`이라고만 하지 않는다


def _is_named(notice: Notice, day: DeadlineSpec, whens: Iterable[When]) -> bool:
    return any(w.in_notice(notice.title) and w.names(day.label) for w in whens)


def _full_end(ends_at: str) -> str:
    return f"{ends_at}T23:59" if len(ends_at) == 10 else ends_at


def _parse_end(ends_at: str) -> datetime | None:
    try:
        return datetime.fromisoformat(_full_end(ends_at))
    except ValueError:
        return None


@dataclass(frozen=True, slots=True)
class Period:
    """찾아낸 날짜."""

    starts_at: str
    ends_at: str
    notice_id: str = ""
    deadline: str = ""  # 날이 갈려 있으면 비어 있다. 하나로 저장하면 안 된다
    note: str = ""
    parts: tuple[Part, ...] = ()

    def next_active_end(self, now: datetime) -> str:
        """갈린 날에서 아직 지나지 않은 첫 끝 시각. 모두 지났으면 마지막 끝 시각을 돌려준다."""
        if self.parts:
            for part in self.parts:
                end = _parse_end(part.ends_at)
                if end is not None and end >= now:
                    return _full_end(part.ends_at)
            return _full_end(self.parts[-1].ends_at)
        return _full_end(self.ends_at)

    def to_dict(self) -> dict[str, Any]:
        return {
            "starts_on": self.starts_at[:10],
            "starts_at": self.starts_at,
            "ends_at": self.ends_at,
            "notice_id": self.notice_id,
            "deadline": self.deadline,
            "note": self.note,
            "parts": [p.to_dict() for p in self.parts],
        }


@dataclass(frozen=True, slots=True)
class ExpectedMonth:
    """날은 모르고 달만 아는 것. 날짜인 척하지 않게 `Period`와 나눈다."""

    year: int
    month: int
    note: str
    notice_id: str  # 그렇게 적힌 공지

    @property
    def text(self) -> str:
        return f"{self.month}월 예정"

    @property
    def starts_at(self) -> str:
        return f"{self.year}-{self.month:02}-01"


class PeriodFinder:
    """`When`이 가리키는 날짜를 지금 공지와 학사일정에서 찾는다."""

    def __init__(
        self,
        notices: Sequence[Notice],
        events: Sequence[Any],
        now: datetime,
        college: str = "",
        grade: int = 0,
        full_body: Callable[[str], str] | None = None,
    ) -> None:
        """`notices`의 본문은 앞부분뿐일 수 있다. 끝까지 봐야 할 때는 `full_body`로 읽는다."""
        self._notices = notices
        self._events = events
        self._now = now
        self._college = college
        self._grade = grade
        self._full_body = full_body

    def find(self, when: When | None) -> Period | None:
        if when is None:
            return None
        planned = self._in_calendar(when)
        said = next((p for w in when.chain() if (p := self._in_notices(w, when)) is not None), None)
        if said is None and planned is not None and self._is_going_on(when, planned):
            return None
        if said is None or planned is None or said.starts_at:
            return said or planned
        # 공지가 끝나는 날만 적었으면 여는 날은 학사일정에서 가져온다
        same = said.ends_at[:10] == planned.ends_at[:10]
        return replace(said, starts_at=planned.starts_at) if same else said

    def is_over(self, when: When | None, since: str) -> bool:
        """`since` 뒤에 있던 날이 모두 지났는가. 지난 학기의 공지를 보고 지났다고 하지 않는다."""
        if when is None:
            return False
        today = self._now.date().isoformat()
        ended = (
            d.ends_at[:10]
            for w in when.chain()
            for n in self._notices
            if w.in_notice(n.title)
            for d in n.actionable_deadlines()
            if w.names(d.label) and not self._is_ahead(d)
        )
        planned = (e.end[:10] for e in self._events if when.in_event(e.title))
        return any(since <= day <= today for day in ended) or any(
            since <= day < today for day in planned
        )

    def just_closed(self, when: When | None, others: Sequence[When] = ()) -> Closed | None:
        """이번 학기에 끝난 신청. 이어서 신청할 날이 남았거나 다음 날을 알면 없다.

        `others`는 다른 단계가 맡은 날이다. 수강정정이 끝났는지 볼 때 수강포기는 세지 않는다.
        """
        if when is None or self.find(when) is not None or self._in_calendar(when) is not None:
            return None
        told = [n for n in self._notices if when.cites(n.title)]
        ended = [
            (_full_end(d.ends_at), n, d)
            for n in told
            for d in n.actionable_deadlines()
            if not self._is_ahead(d) and _is_named(n, d, when.chain())
        ]
        if not ended:
            return None
        _, notice, last = max(ended, key=lambda x: x[0])
        end = last.parse_end_datetime()
        if end is None or not self._stays_closed(notice.title, end):
            return None
        # 나중에 올라온 공지에서 날을 읽지 못했으면 다음 신청이 열렸는지 모른다
        if any(n.posted_at > notice.posted_at for n in told if n.id != notice.id):
            return None
        for n in told:
            for d in n.actionable_deadlines():
                # 서류를 내는 날은 신청하는 날이 아니다. 이름을 못 알아본 신청은 남은 것으로 본다
                if d.kind is DeadlineKind.APPLY and self._is_ahead(d):
                    if not _is_named(n, d, others):
                        return None
        nth = _NTH_ROUND.search(notice.title)
        return Closed(last.ends_at, nth.group() if nth else "")

    def _stays_closed(self, title: str, end: datetime) -> bool:
        """신청의 학기가 남았거나 막 끝났는가. 그 학기에는 `신청해요`로 되돌리지 않는다."""
        term = Term.named_in(title) or Term.at(end.date())
        in_term = self._now.date().isoformat() <= term.ends_on
        return in_term or end >= self._now - timedelta(days=CLOSED_FOR_DAYS)

    def has_posted(self, when: When) -> bool:
        """이번 학기에 이 공지가 올라왔는가."""
        term = Term.at(self._now.date())
        return any(when.cites(n.title) and term.has(n.title, n.posted_at) for n in self._notices)

    def expected(self, when: When | None) -> ExpectedMonth | None:
        """공지는 아직 없지만 학교가 다른 공지에 몇 월이라고 적어 둔 것. 지난 달은 쓰지 않는다."""
        if when is None or when.expect is None or self.find(when) is not None:
            return None
        for notice in self._notices:
            if re.search(when.expect.notice, notice.title) is None:
                continue
            body = self._full_body(notice.id) if self._full_body else notice.body_text
            said = when.expect.month_in(body)
            if said is None or not self._is_near(*said) or self._has_come(when, notice):
                continue
            return ExpectedMonth(*said, when.note, notice.id)
        return None

    def _is_near(self, year: int, month: int) -> bool:
        ahead = (year - self._now.year) * 12 + month - self._now.month
        return 0 <= ahead <= EXPECT_WITHIN_MONTHS

    def _has_come(self, when: When, told: Notice) -> bool:
        """미리 알린 공지가 이미 올라왔는가. 신청이 끝난 뒤 `1월 예정`이 되살아나지 않게 한다."""
        return any(
            when.in_notice(n.title) and n.posted_at[:10] >= told.posted_at[:10]
            for n in self._notices
        )

    def soonest(self, whens: Sequence[When]) -> Period | ExpectedMonth | None:
        """나란히 받는 신청들 가운데 먼저 챙길 것. 열린 것은 먼저 끝나는 것, 없으면 먼저 여는 것."""
        now = self._now.isoformat()

        def order(at: Period | ExpectedMonth) -> tuple[bool, str]:
            if isinstance(at, Period) and at.starts_at <= now:
                return False, at.ends_at
            return True, at.starts_at

        found = [at for w in whens if (at := self.find(w) or self.expected(w)) is not None]
        return min(found, key=order, default=None)

    def _is_going_on(self, when: When, planned: Period) -> bool:
        """이번 학기 신청이 아직 이어지는가. 그러면 학사일정의 날짜로 바꾸지 않는다.

        학사일정은 며칠을 `수강신청` 하나로 적어 끝난 날이 되살아난다. 공지마다 이름이 달라
        못 알아본 날도 있으므로, 끝난 뒤 한 주 안에 이어지는 날이 남아 있으면 비워 둔다.
        """
        for notice in self._notices:
            if not when.in_notice(notice.title):
                continue
            days = notice.actionable_deadlines()
            ended = [d.ends_at[:10] for d in days if when.names(d.label) and not self._is_ahead(d)]
            if not ended:
                continue
            last = max(ended)
            soon = (date.fromisoformat(last) + timedelta(days=NEXT_WITHIN_DAYS)).isoformat()
            if planned.starts_at[:10] <= last:
                return True
            if any(last < (d.starts_at or "")[:10] <= soon for d in days if self._is_ahead(d)):
                return True
        return False

    def _in_notices(self, when: When, first_choice: When) -> Period | None:
        found = [
            (n, d)
            for n in self._notices
            if when.in_notice(n.title) and not n.eligibility.ended_quote
            for d in self._days_left(n)
            if when.names(d.label)
        ]
        # `2~4학년 신청`처럼 차례를 알리는 단계는 누가 보아도 그날이다. 갈 곳이 더 있을 때만 거른다
        if first_choice.otherwise is not None:
            found = [(n, d) for n, d in found if label_fits_grade(d.label, self._grade)]
        if not found:
            return None
        # `신청`을 찾을 때 `추가 신청`보다 이름이 똑같은 마감이 먼저다
        exact = [(n, d) for n, d in found if when.is_exactly(d.label)]
        notice, first = min(exact or found, key=lambda x: x[1].ends_at)
        note = when.note
        if not exact:
            split = sorted((d for n, d in found if n.id == notice.id), key=lambda d: d.ends_at)
            mine = [d for d in split if self._is_mine(d)]
            if len(mine) == 1:
                return self._my_day(notice, mine[0], note)
            alike = [d for d in split if is_same_turn(d, first)]
            if len(alike) > 1:
                return self._several(notice, alike, note)
            if when is not first_choice:  # 앞엣것이 끝나 다음 것을 보이면 그 이름을 붙인다
                note = note or without_group(first.label)
            elif self._is_last_of_split_days(when, notice, first):
                note = note or whose(first)  # 다른 단과대학의 날은 이미 지났다
        return Period(first.starts_at or "", first.ends_at, notice.id, first.label, note)

    def _days_left(self, notice: Notice) -> list[DeadlineSpec]:
        """아직 남은 마감. 내 날이 지났으면 같은 신청의 다른 단과대학 날은 뺀다."""
        days = notice.actionable_deadlines()
        mine = (self._college,)
        return [
            d for d in days if self._is_ahead(d) and not is_others_turn(d, days, mine, self._now)
        ]

    @staticmethod
    def _is_last_of_split_days(when: When, notice: Notice, left: DeadlineSpec) -> bool:
        return any(
            d != left and when.names(d.label) and is_same_turn(d, left)
            for d in notice.actionable_deadlines()
        )

    def _my_day(self, notice: Notice, day: DeadlineSpec, note: str) -> Period:
        """내 단과대학의 날. 신입생은 날이 따로 있으므로 2학년부터만 이 마감이라고 정한다."""
        name = day.label if self._grade >= 2 else ""
        who = note or grade_name(day.label)
        if not note and who and self._grade > 4 and "5" not in who:
            who = ""  # `2~4학년(건축학과 5학년)`은 5학년의 날이기도 하다
        elif not who:
            who = re.sub(r"\s*(?:수강\s*)?신청$", "", without_group(day.label))
        return Period(day.starts_at or "", day.ends_at, notice.id, name, who)

    def _is_mine(self, deadline: DeadlineSpec) -> bool:
        return is_for(deadline, (self._college,))

    @staticmethod
    def _several(notice: Notice, days: Sequence[DeadlineSpec], note: str) -> Period:
        """이름이 같은 날 여럿. 단과대학마다 하루씩이면 나누고, 며칠에 걸친 한 신청이면 잇는다."""
        begins, ends_at = min(d.starts_at or "" for d in days), max(d.ends_at for d in days)
        in_a_row = all(_NTH_DAY.search(d.label) for d in days)
        one_day_each = all(d.starts_at and d.starts_at[:10] == d.ends_at[:10] for d in days)
        if in_a_row:
            return Period(begins, ends_at, notice.id, "", note)
        if not one_day_each:
            first = days[0]
            return Period(first.starts_at or "", first.ends_at, notice.id, first.label, note)
        parts = tuple(Part(whose(d), d.starts_at or "", d.ends_at) for d in days)
        return Period(begins, ends_at, notice.id, "", note, parts)

    def _is_ahead(self, deadline: DeadlineSpec) -> bool:
        end = deadline.parse_end_datetime()
        return end is not None and end >= self._now

    def _in_calendar(self, when: When) -> Period | None:
        today = self._now.date().isoformat()
        found = [
            Period(e.start, e.end, note=when.note)
            for e in self._events
            if when.in_event(e.title) and e.end[:10] >= today
        ]
        return min(found, key=lambda p: p.ends_at, default=None)
