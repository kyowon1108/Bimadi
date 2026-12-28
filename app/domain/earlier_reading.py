"""같은 공지를 다시 읽을 때, 전에 읽은 사실을 잃지 않게 한다."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum

from app.domain.eligibility import Condition, Detail, Duty, EligibilityCriteria, Role, Slot
from app.domain.notice import Notice

_SLOT_NAMES = {
    Slot.PAPER: "서류",
    Slot.WHERE: "접수처",
    Slot.SELECT: "선발",
    Slot.ACTIVITY: "활동",
}
_KEPT = 0.5  # 두 글자씩 끊어 견줘 이만큼 겹치면 같은 말이다


class LeftOut(StrEnum):
    """전에 읽은 말을 새 답에서 뺀 까닭. `덜 중요함`은 까닭이 되지 않아 여기에 없다."""

    MERGED = "다른 줄에 담음"
    ELSEWHERE = "다른 칸에 담음"  # 날짜, 금액, 방법에 있다
    ABSENT = "원문에 없음"
    WRONG = "원문과 다름"
    NOT_A_RULE = "대상도 주의도 아님"


_SAID_ELSEWHERE = {LeftOut.MERGED, LeftOut.ELSEWHERE}


@dataclass(frozen=True, slots=True)
class EarlierFact:
    """전에 읽은 말 하나. `item`은 그때 저장한 조건, 할 일, 사실이다."""

    kind: str
    text: str
    quote: str = ""
    program: str = ""
    item: Condition | Duty | Detail | None = None

    def line(self) -> str:
        where = f"[{self.program}] " if self.program else ""
        quote = " ".join(self.quote.split())[:140]
        return f"{self.kind} {where}{self.text}" + (f" (원문: {quote})" if quote else "")


@dataclass(frozen=True, slots=True)
class EarlierReading:
    """전에 읽은 조건, 할 일, 사실. 번호를 붙여 AI에게 확인 목록으로 준다."""

    facts: tuple[EarlierFact, ...] = ()

    @classmethod
    def of(cls, notice: Notice) -> EarlierReading:
        who = notice.eligibility
        rules = [
            EarlierFact(
                "예외" if c.role is Role.EXCEPTION else "조건", c.text, c.quote, c.program, c
            )
            for c in who.conditions
        ]
        details = [
            EarlierFact(_SLOT_NAMES[d.slot], d.text, d.quote, d.program, d) for d in who.details
        ]
        duties = [EarlierFact("주의", d.text, d.quote, "", d) for d in who.duties]
        return cls((*rules, *details, *duties))

    def numbered(self) -> str:
        return "\n".join(f"{n}. {fact.line()}" for n, fact in enumerate(self.facts, start=1))

    def kept_in(
        self,
        who: EligibilityCriteria,
        left_out: Mapping[int, str],
        is_written: Callable[[str], bool],
    ) -> EligibilityCriteria:
        """새 답에서 빠진 말 가운데 원문에 아직 적힌 것은 되살리고, 알 수 없는 것은 적어 둔다.

        뺐다는 말만 믿지 않는다. 전에 옮긴 원문이 지금도 있으면 빠뜨린 것이다.
        """
        told = (*who.conditions, *who.details, *who.duties)
        now = [i.text for i in told]
        everything = " ".join(now)
        quotes = [_flat(i.quote) for i in told]
        names = {"", *(p.name for p in who.programs)}
        rescued: list[Condition | Duty | Detail] = []
        unsure: list[str] = []
        for number, fact in enumerate(self.facts, start=1):
            why = left_out.get(number, "")
            if _still_said(fact.text, now, everything) or why in _SAID_ELSEWHERE:
                continue
            written = bool(fact.quote) and is_written(fact.quote)
            if why == LeftOut.ABSENT and fact.quote and not written and not _from_image(fact.item):
                continue  # 원문에서 정말 지워졌다
            careless = why in ("", LeftOut.ABSENT)
            # 같은 줄을 다른 말로 옮긴 것이면 두 번 나오지 않게 사람에게만 알린다
            old = _flat(fact.quote)
            retold = bool(old) and any(q and (old in q or q in old) for q in quotes)
            if (
                written
                and careless
                and not retold
                and fact.item is not None
                and fact.program in names
            ):
                rescued.append(fact.item)
            else:
                unsure.append(fact.text)
        return replace(
            who,
            conditions=(*who.conditions, *(i for i in rescued if isinstance(i, Condition))),
            details=(*who.details, *(i for i in rescued if isinstance(i, Detail))),
            duties=(*who.duties, *(i for i in rescued if isinstance(i, Duty))),
            forgotten=tuple(dict.fromkeys(unsure))[:8],
        )


def _flat(quote: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", quote.lower())


def _from_image(item: Condition | Duty | Detail | None) -> bool:
    return item is not None and item.from_image


def _pairs(text: str) -> set[str]:
    letters = re.sub(r"[^0-9a-z가-힣]", "", text.lower())
    return {letters[i : i + 2] for i in range(len(letters) - 1)}


def _still_said(fact: str, now: list[str], everything: str) -> bool:
    wanted = _pairs(fact)
    if not wanted:
        return True
    best = max((len(wanted & _pairs(text)) / len(wanted) for text in now), default=0.0)
    numbers = set(re.findall(r"\d+(?:\.\d+)?", fact))
    said = set(re.findall(r"\d+(?:\.\d+)?", everything))
    return best >= _KEPT and numbers <= said
