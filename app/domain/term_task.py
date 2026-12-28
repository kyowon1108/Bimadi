"""이번 학기 할 일 하나. 단계를 어디까지 했고, 지금 할 것이 무엇인지 정한다."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from app.domain.periods import Period, When
from app.domain.student import end_key

ASK_DAYS = 14  # 신청 마감이 지난 뒤 신청했는지 묻는 동안
TUITION_KEY = "tuition/pay"


@dataclass(frozen=True, slots=True)
class TuitionPaymentNotice:
    """재학생의 등록금 납부 공지를 가린다.

    재무팀은 학기마다 `2026-1학기 재학생 등록금 납부 안내`와 `… 등록금 2차 납부 안내`로 올린다.
    빼는 말을 늘리면 합격자, 대학원, 지자체 지원 공지가 끝없이 새므로, 이 제목만 받는다.
    """

    when: When = When(notice=r"재학생\s*등록금\s*(?:\d차\s*)?납부")

    def matches(self, title: str) -> bool:
        return self.when.cites(title)

    def cites(self, title: str) -> bool:
        return self.matches(title)


TUITION_PAYMENT_NOTICE = TuitionPaymentNotice()


def can_follow_journey(key: str, applies_with: str) -> bool:
    """공지가 올라오면 알림을 기다릴 수 있는 학기 일인가."""
    return key == TUITION_KEY or bool(applies_with)


class Standing(StrEnum):
    NOW = "now"  # 기한이 열린 단계가 있다
    WAITING = "waiting"  # 다음 단계나 공지가 아직 없다
    FINISHED = "finished"
    GONE = "gone"  # 하나도 하지 않은 채 모두 지났다


@dataclass(frozen=True, slots=True)
class Posting:
    """단계를 알린 공지 하나. 올해 것이거나 지난 해의 것이다."""

    id: str
    title: str
    posted_at: str
    source_url: str
    term: str  # `2026년 1학기`

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class TaskStep:
    title: str
    period: Period | None = None
    when_text: str = ""
    klas: str = ""
    url: str = ""
    done_at: str = ""
    is_over: bool = False  # 날이 지났다
    ended_at: str = ""  # 일정에 등록했는데 끝냈다고 적지 않은 채 지난 마감
    is_told: bool = False  # 따로 올라오는 공지로 알려진다
    news: Posting | None = None  # 이번 학기에 올라온 그 공지
    past: tuple[Posting, ...] = ()  # 지난 해에 올라온 것. 가까운 해가 앞이다

    def is_open(self, now: str) -> bool:
        if self.done_at or self.is_over:
            return False
        if self.period is None:
            return self.is_told and self.news is not None  # 결과가 나왔으면 볼 것이 있다
        return self.period.starts_at <= now

    @property
    def waits_for_notice(self) -> bool:
        """공지가 아직 올라오지 않아 할 수 있는 것이 없다."""
        settled = self.period or self.news or self.done_at or self.is_over
        return self.is_told and not settled

    @property
    def waits_for_day(self) -> bool:
        return self.period is not None and not self.done_at and not self.is_over

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "when": self.period.to_dict() if self.period else None,
            "when_text": self.when_text,
            "klas": self.klas,
            "url": self.url,
            "done_at": self.done_at,
            "ended_at": "" if self.done_at else self.ended_at,
            "is_edited": False,  # 등록한 마감이 원문에서 바뀌었다. TermService가 채운다
            "waits": self.waits_for_notice,
            "news": self.news.to_dict() if self.news else None,
            "past": [p.to_dict() for p in self.past] if self.waits_for_notice else [],
        }


@dataclass(frozen=True, slots=True)
class TaskSteps:
    """단계의 차례. 지금 단계는 기한이 열린 것이 먼저고, 없으면 남은 것 가운데 앞의 것이다."""

    steps: tuple[TaskStep, ...]
    now: str  # `2026-12-28T15:00`

    def current(self) -> int:
        """지금 단계의 자리. 더 할 것이 없으면 -1."""
        for i, step in enumerate(self.steps):
            if step.is_open(self.now):
                return i
        if (asked := self._asked()) >= 0:
            return asked
        for i, step in enumerate(self.steps):
            # 휴학을 신청했어도 도서를 반납하지 않았으면 남은 일이다. 앞 단계라도 건너뛰지 않는다
            if step.waits_for_day or (not step.done_at and not self._has_passed(i)):
                return i
        return -1

    @property
    def needs_answer(self) -> bool:
        """등록한 마감이 지났는데 했는지 모른다. 다른 단계가 열렸으면 그 단계로 간다."""
        return self._asked() >= 0

    def _asked(self) -> int:
        """신청했는지 물어볼 단계의 자리. 물을 것이 없으면 -1."""
        if any(
            s.is_open(self.now) or s.news and not s.done_at and not s.is_over for s in self.steps
        ):
            return -1  # 다음 공지가 올라왔으면 그 단계로 간다. 접수가 아직 열리지 않았어도 그렇다
        oldest = (datetime.fromisoformat(self.now) - timedelta(days=ASK_DAYS)).isoformat()[:10]
        return next(
            (
                i
                for i, s in enumerate(self.steps)
                if s.ended_at and not s.done_at and s.ended_at >= oldest
            ),
            -1,
        )

    def _has_passed(self, at: int) -> bool:
        """날이 없는 준비 단계는 뒤 단계의 날이 지나면 함께 지난 것이다."""
        return any(s.is_over for s in self.steps[at:])

    def next_day(self) -> TaskStep | None:
        """날짜를 아는 다음 단계. 아직 아무것도 하지 않은 일은 이날을 보인다."""
        at = self.current()
        return next((s for s in self.steps[at:] if s.waits_for_day), None) if at >= 0 else None

    def _has_acted(self) -> bool:
        """날이 있는 단계를 하나라도 했는가. 준비만 하고 신청을 놓쳤으면 끝낸 것이 아니다."""
        dated = [s for s in self.steps if s.period is not None or s.is_over]
        return any(s.done_at for s in dated or self.steps)

    def standing(self) -> Standing:
        at = self.current()
        if self.needs_answer or at >= 0 and self.steps[at].is_open(self.now):
            return Standing.NOW
        missed = any(s.is_over for s in self.steps) and self.next_day() is None
        if not self._has_acted() and (at < 0 or missed):
            return Standing.GONE  # 신청을 놓쳤으면 심사와 결과를 기다릴 것이 없다
        return Standing.FINISHED if at < 0 else Standing.WAITING


@dataclass(frozen=True, slots=True)
class Begun:
    """등록했거나 한 단계라도 마친 일."""

    name: str
    steps: TaskSteps
    since: str  # 찜했거나 처음 단계를 마친 때(UTC)


def pick_step_period(
    step: TaskStep,
    *,
    starts_at: str,
    ends_at: str,
    notice_id: str,
    label: str,
    is_open: bool,
    now: str,
) -> TaskStep:
    """등록한 마감을 따른다. 지났으면 다른 단과대학의 날이 남아도 지난 것이다."""
    if end_key(ends_at) < now:
        return replace(step, period=None, is_over=True, ended_at=ends_at)
    if not is_open:  # 정원이 차서 먼저 닫혔다. 언제 닫혔는지 몰라 묻지 않는다
        return replace(step, period=None, is_over=True, ended_at="")
    known = step.period
    if known is not None and known.ends_at == ends_at and not known.parts:
        return step
    return replace(step, period=Period(starts_at, ends_at, notice_id, label), is_over=False)


def shape_task(key: str, kind: str, steps: TaskSteps) -> dict[str, Any]:
    ahead, standing = steps.next_day(), steps.standing()
    if standing is Standing.FINISHED:
        order = max(s.done_at for s in steps.steps)
    else:
        order = ahead.period.starts_at if ahead and ahead.period else ""
    return {
        "key": key,
        "kind": kind,
        "standing": standing.value,
        "order": order,
        "steps": [s.to_dict() for s in steps.steps],
        "current": steps.current(),
        "needs_answer": steps.needs_answer,
        "next": ahead.period.to_dict() if ahead and ahead.period else None,
        "coming": None,
    }


def shape_coming_task(item: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "key": f"coming:{item['id']}",
        "kind": "coming",
        "standing": Standing.WAITING.value,
        "order": item["starts_on"],
        "steps": [],
        "current": -1,
        "needs_answer": False,
        "next": None,
        "title": item["name"],
        "mascot": "",
        "notice": None,
        "saved_ids": [],
        "is_mine": True,
        "is_followed": False,
        "bell": {"kind": "watch", "id": item["id"]},
        "coming": item,
    }


def group_term_view(term_dict: dict[str, str], tasks: Sequence[dict[str, Any]]) -> dict[str, Any]:
    groups = {s: [t for t in tasks if t["standing"] == s.value] for s in Standing if s != "gone"}
    groups[Standing.NOW].sort(
        key=lambda t: end_key(w["ends_at"]) if (w := t["steps"][t["current"]]["when"]) else "9"
    )
    groups[Standing.WAITING].sort(key=lambda t: t["order"] or "9")
    groups[Standing.FINISHED].sort(key=lambda t: t["order"], reverse=True)
    return {
        "term": term_dict,
        "total": sum(len(found) for found in groups.values()),
        "done": len(groups[Standing.FINISHED]),
        **{s.value: found for s, found in groups.items()},
    }
