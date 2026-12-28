"""적힌 날짜 가운데 아직 신청하지 않은 학생에게 마감인 것을 가린다."""

from __future__ import annotations

import calendar
import re
from dataclasses import replace

from app.domain.notice import DeadlineKind, DeadlineSpec
from app.domain.written_date import date_appears_in_text

# `미선발자`와 `불합격자`는 뽑히지 않은 사람이라 아직 신청할 수 있다
_CHOSEN = re.compile(r"(?<![미불비])(?<!예비)(?<!예비\s)(?:합격|선발|선정)자")
# `정시 합격자 기숙사 신청`은 다른 전형으로 들어온 사람의 신청이다
_CAME_IN = re.compile(r"(?:정시|수시|편입|신입)[^\s]*\s*합격자")
_CAME_IN_WORD = re.compile(r"정시|수시|편입|신입")
# `소득구간 발표`는 뽑는 발표가 아니다
_PICKED = re.compile(r"합격|선발|선정|최종|면접|전형|심사|당첨")
_PLAIN_RESULT = re.compile(r"(?:\d\s*차\s*)?(?:결과\s*)?(?:발표|결과)")
_ANOTHER_ROUND = re.compile(r"\d\s*차|추가|재모집|잔여|결원|신청|접수|지원|모집")
_MORE_PLACES = re.compile(r"추가|재모집|잔여|결원|[2-9]\s*차")
_MONTH_END = re.compile(r"말일|말(?:까지|\s|\)|$)|월\s*말")


def without_later_steps(
    title: str, deadlines: tuple[DeadlineSpec, ...]
) -> tuple[DeadlineSpec, ...]:
    """뽑힌 사람만 하는 일은 신청 마감이 아니라 일정이다.

    `합격자 등록`을 마감으로 두면 접수가 끝난 공지가 그날까지 열린 것으로 보인다.
    반대로 잘못 빼면 신청할 수 있는 공지가 닫히니, 분명하지 않으면 마감으로 둔다.
    """
    if is_chosen(title):  # 뽑힌 사람에게 알리는 공지에서는 그것이 마감이다
        return deadlines
    # `편입학 모집요강`의 `편입 합격자`는 다른 전형이 아니라 이 공지에서 뽑힌 사람이다
    here = _CAME_IN_WORD.search(title) is not None

    def is_picked(label: str) -> bool:
        return bool(_CHOSEN.search(label)) if here else is_chosen(label)

    opening = [d for d in deadlines if d.kind.is_actionable and not is_picked(d.label)]
    if not opening:
        return deadlines
    results = [
        d.ends_at[:10]
        for d in deadlines
        if d.kind is DeadlineKind.RESULT
        and (_PLAIN_RESULT.fullmatch(d.label) or _PICKED.search(f"{d.label} {d.evidence_quote}"))
    ]
    applied_before = bool(results) and any(
        d.kind is DeadlineKind.APPLY and d.ends_at[:10] <= min(results) for d in opening
    )

    def is_later(d: DeadlineSpec) -> bool:
        if not d.kind.is_actionable or not applied_before:
            return False  # 발표일을 모르면 누구의 마감인지 알 수 없다
        begins = (d.starts_at or d.ends_at)[:10]
        if is_picked(d.label):
            return begins >= min(results)
        return (
            d.kind is DeadlineKind.DOCUMENT
            and not _ANOTHER_ROUND.search(d.label)
            and not _MORE_PLACES.search(d.evidence_quote)
            and begins >= max(results)
        )

    return tuple(replace(d, kind=DeadlineKind.EVENT) if is_later(d) else d for d in deadlines)


def is_chosen(text: str) -> bool:
    return bool(_CHOSEN.search(text)) and not _CAME_IN.search(text)


def keep_as_deadlines(
    new: tuple[DeadlineSpec, ...], old: tuple[DeadlineSpec, ...]
) -> tuple[DeadlineSpec, ...]:
    """전에 마감이던 날을 새 답이 일정으로 낮췄으면 마감으로 둔다.

    마감이 사라지면 학생이 놓친다. 뽑힌 사람만 하는 일은 `without_later_steps`가 보일 때 가린다.
    근거에 언제까지라는 말이 없으면 행사를 마감으로 잘못 읽었던 것이니 새 답을 따른다.
    """
    due = {d.ends_at[:10]: d.kind for d in old if d.kind.is_actionable}
    still = {d.ends_at[:10] for d in new if d.kind.is_actionable}
    return tuple(
        replace(d, kind=due[day])
        if d.kind is DeadlineKind.EVENT
        and (day := d.ends_at[:10]) in due
        and day not in still
        and _BY_THEN.search(f"{d.label} {d.evidence_quote}")
        else d
        for d in new
    )


_BY_THEN = re.compile(r"까지|마감|기한|제출|신청|접수|~|～")


def names_only_month(deadline: DeadlineSpec) -> bool:
    """원문이 `8. ~ 12.`처럼 달만 적었는가. 그 달의 마지막 날은 우리가 지어낸 날이다."""
    try:
        year, month, day = (int(part) for part in deadline.ends_at[:10].split("-"))
    except ValueError:
        return False
    quote = deadline.evidence_quote
    if date_appears_in_text(deadline.day_in_text, quote):
        return False
    if re.search(rf"(?<!\d)0?{int(deadline.day_in_text[8:10])}\s*일(?!간)", quote):
        return False  # `1월 신청기간: 4일 ~ 31일`
    if day != calendar.monthrange(year, month)[1] or _MONTH_END.search(quote):
        return False
    return bool(re.search(rf"(?<![\d.])0?{month}\s*(?:월|\.)(?!\s*\d)", quote))


def month_note(deadline: DeadlineSpec) -> str:
    return f"{int(deadline.ends_at[5:7])}월 중 {deadline.label} 마감"
