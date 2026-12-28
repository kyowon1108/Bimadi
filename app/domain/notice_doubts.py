"""읽은 값만 보고도 이상한 공지를 가린다. 맞는지는 사람이 원문으로 본다."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime

from app.domain.eligibility import Condition, Role
from app.domain.notice import Notice

_LUMPED = re.compile(r"(?:과정|분야|전형|유형|직무|트랙)별")
_STILL_REQUIRED = re.compile(r"(?:이상|이하|이내|필수|제외|불가|불인정|에\s*한함|만)$")
_RELAXES = re.compile(r"가능|면제|미적용|예외|인정|없어도|관계\s*없이|무관")
_BIG_BENEFIT = re.compile(r"(?:등록금|수업료|학비)\s*(?:전액|면제|지원)")
_FEE = re.compile(r"(?:수강료|참가비|교육비|보증금)\s*[:：]?\s*(?:총\s*)?\d[\d,]*\s*(?:만\s*)?원")


class NoticeDoubts:
    """공지 하나에서 다시 볼 까닭을 모은다."""

    def __init__(self, notice: Notice, now: datetime) -> None:
        self._notice = notice
        self._now = now
        self._who = notice.eligibility

    def found(self) -> list[str]:
        if self._notice.is_ad:
            return []
        if self._notice.is_closed(self._now):
            left = self._notice.closed_with_a_day_left(self._now)
            return [f"닫았는데 남은 날: {d.label} {d.ends_at[5:10]}" for d in left[:1]]
        checks: tuple[Callable[[], str], ...] = (
            self._dropped_conditions,
            self._forgotten_facts,
            self._unanswered_lines,
            self._empty_programs,
            self._required_exceptions,
            self._lumped_conditions,
            self._dates_without_a_day,
            self._missing_benefit,
            self._missing_fee,
        )
        return [reason for check in checks if (reason := check())]

    def _dropped_conditions(self) -> str:
        """읽기는 했으나 옮긴 말이나 숫자가 원문과 달라 화면에 내지 않은 조건."""
        return f"버린 조건: {' / '.join(self._who.dropped)}" if self._who.dropped else ""

    def _forgotten_facts(self) -> str:
        lost = self._who.forgotten
        return f"다시 읽으며 사라진 말: {' / '.join(lost)}" if lost else ""

    def _unanswered_lines(self) -> str:
        left = self._who.unanswered
        return f"답하지 못한 줄: {' / '.join(left)}" if left else ""

    def _empty_programs(self) -> str:
        filled = {c.program for c in self._who.conditions}
        empty = [p.name for p in self._who.programs if p.name not in filled and not p.open_to]
        return f"조건이 빈 갈래: {', '.join(empty)}" if empty else ""

    def _required_exceptions(self) -> str:
        def is_required(c: Condition) -> bool:
            return bool(_STILL_REQUIRED.search(c.text)) and not _RELAXES.search(c.text)

        wrong = [
            c.text for c in self._who.conditions if c.role is Role.EXCEPTION and is_required(c)
        ]
        return f"예외에 든 필수 조건: {wrong[0]}" if wrong else ""

    def _lumped_conditions(self) -> str:
        lumped = [c.text for c in self._who.conditions if _LUMPED.search(c.text)]
        return f"뭉친 조건: {lumped[0]}" if lumped and self._who.programs else ""

    def _dates_without_a_day(self) -> str:
        """근거로 옮긴 말에 날짜 숫자가 없으면 계산하거나 짐작한 날이다."""
        for d in self._notice.actionable_deadlines():
            day = str(int(d.day_in_text[8:10])) if len(d.day_in_text) >= 10 else ""
            if (
                day
                and d.evidence_quote
                and not re.search(rf"(?<!\d)0?{day}(?!\d)", d.evidence_quote)
            ):
                return f"근거에 없는 날: {d.label} {d.ends_at[5:10]}"
        return ""

    def _missing_benefit(self) -> str:
        said = _BIG_BENEFIT.search(self._notice.body_text)
        shown = (
            f"{self._notice.benefit_text} {' '.join(p.benefit_text for p in self._who.programs)}"
        )
        if not said or not self._notice.benefit_text or re.search(r"등록금|수업료|학비", shown):
            return ""
        return f"빠진 혜택: {said.group()}"

    def _missing_fee(self) -> str:
        said = _FEE.search(self._notice.body_text)
        told = " ".join(d.text for d in (*self._who.duties, *self._who.details))
        if not said or re.search(r"료|비|보증금", told):
            return ""
        return f"빠진 비용: {said.group()}"
