"""등록한 마감을 번호로 찾은 것과 이름과 때로 찾은 것이 다를 때, 왜 다른지 가린다."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from difflib import SequenceMatcher
from enum import StrEnum

from app.domain.deadline_audience import is_same_people
from app.domain.notice import (
    ALIKE,
    DeadlineKind,
    DeadlineSpec,
    Notice,
    has_ended,
    plain_label,
)
from app.domain.plain_words import undot
from app.domain.reminder import REMIND_BEFORE_DAYS, last_day
from app.domain.student import PickedDeadline

_NEARLY_SAME = 0.7  # `군입휴학연기 신청`과 `군입휴학연기 접수`


class Why(StrEnum):
    """관리자 화면에 그대로 보인다. `UNKNOWN`이 하나라도 있으면 번호로 찾지 않는다."""

    KEPT = "사라진 마감을 남김"
    NOT_ANOTHER_DAY = "다른 날로 넘기지 않음"
    NOT_ANOTHER_NAME = "같은 날의 다른 마감에 붙이지 않음"
    KNOWS_WHO = "누구의 날인지 알고 이음"
    THROUGH = "그사이의 읽기를 거쳐 이음"
    FOUND = "빠지던 것을 이음"
    SAME_NAME = "이름이 더 가까운 마감을 따라감"
    OWN = "고른 마감 그대로"
    UNKNOWN = "까닭 모름"


@dataclass(frozen=True, slots=True)
class Compared:
    """등록 하나. `why`가 비었으면 두 길이 같다."""

    has_number: bool
    why: Why | None
    told: bool  # 지금 길로 오늘 알릴 마감인가
    told_by_number: bool


def compare(notice: Notice, picks: Sequence[PickedDeadline], now: datetime) -> list[Compared]:
    by_name = replace(notice, follows_ids=False).deadlines_of(picks, now)
    by_number = replace(notice, follows_ids=True).deadlines_of(picks, now)
    out = []
    for (pick, one), (_, other) in zip(by_name, by_number, strict=True):
        old, new = _shown(pick, one, now), _shown(pick, other, now)
        is_same = _seen(old) == _seen(new)
        out.append(
            Compared(
                bool(pick.deadline_id),
                None if is_same else _why(notice, pick, old, new),
                _is_told(notice, pick, old, now),
                _is_told(notice, pick, new, now),
            )
        )
    return out


def _shown(pick: PickedDeadline, found: DeadlineSpec | None, now: datetime) -> DeadlineSpec | None:
    """화면에 보이는 것. 끝냈거나 지난 것은 공지에서 사라져도 적어 둔 대로 남는다."""
    if found is None and (pick.done_at or has_ended(pick.ends_at, now)):
        return DeadlineSpec(pick.label, DeadlineKind.APPLY, pick.ends_at)
    return found


def _seen(d: DeadlineSpec | None) -> tuple[str, str] | None:
    return (d.label, d.ends_at) if d else None


def _is_told(notice: Notice, pick: PickedDeadline, d: DeadlineSpec | None, now: datetime) -> bool:
    end = d.parse_end_datetime() if d and d.kind.is_actionable else None
    if end is None or end < now or pick.done_at or notice.eligibility.ended_quote:
        return False
    return (last_day(end) - now.date()).days in REMIND_BEFORE_DAYS


def _why(
    notice: Notice, pick: PickedDeadline, old: DeadlineSpec | None, new: DeadlineSpec | None
) -> Why:
    picked, number = (undot(pick.label), pick.ends_at), pick.deadline_id.rpartition(":")[2]
    is_still_there = any((undot(d.label), d.ends_at) == picked for d in notice.deadlines)
    if new is None or is_still_there:
        return Why.UNKNOWN  # 고른 마감이 그대로 있는데 번호가 다른 곳을 가리킨다
    if notice.ledger is None or not notice.ledger.ever_had(number, pick.label, pick.ends_at):
        return Why.UNKNOWN  # 이 번호는 학생이 고른 마감이었던 적이 없다
    known = notice.ledger.follow(number)
    keeps_day = new.ends_at[:10] == pick.ends_at[:10]
    if old is None:
        return Why.KEPT if known and known.lost else Why.FOUND
    if known and known.lost:
        is_other_day = old.ends_at[:10] != new.ends_at[:10]
        return Why.NOT_ANOTHER_DAY if is_other_day else Why.NOT_ANOTHER_NAME
    if _seen(old) == (pick.label, pick.ends_at):  # 이름만 봐서는 몰라 멈춘 것이다
        is_told_who = not is_same_people(pick.label, new, notice.deadlines)
        return Why.KNOWS_WHO if is_told_who else Why.THROUGH
    if old.ends_at[:10] != pick.ends_at[:10] and keeps_day:
        return Why.NOT_ANOTHER_DAY
    if new.ends_at == pick.ends_at:
        if _likeness(new, pick.label) > _likeness(old, pick.label):
            return Why.OWN
        # 하나로 합쳐 읽혔던 것이 다시 나뉘었다. 번호는 그 앞의 이름을 안다
        if known and any(_likeness(new, name) >= ALIKE for name, _ in known.names):
            return Why.THROUGH
    if _likeness(old, pick.label) < _likeness(new, pick.label) >= _NEARLY_SAME:
        return Why.SAME_NAME  # 때가 바뀐 마감이다. 옛길은 그때 끝나는 다른 일에 붙는다
    return Why.UNKNOWN


def _likeness(d: DeadlineSpec, label: str) -> float:
    return SequenceMatcher(None, plain_label(d.label), plain_label(label)).ratio()
