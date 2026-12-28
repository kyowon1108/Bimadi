"""상황마다 할 일의 순서. `복학`을 고르면 신청, 등록금, 수강신청, 예비군이 차례로 나온다.

글에는 날짜를 적지 않는다. 언제인지는 `When`으로 적어 두고 지금 공지와 학사일정에서 찾는다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.periods import Period, When
from app.domain.plain_words import undot

BY_STEPS = "steps"
IRREVERSIBLE_SIGNALS: tuple[str, ...] = (
    "취소할 수 없",
    "철회",
    "수정할 수 없",
    "못 돌려받",
    "사라져요",
    "상실할 수 있",
    "선발이 취소",
    "제적",
    "성적은 인정되지 않",
    "최근 성적만 인정",
    "마음대로 못 고쳐",
    "등록금을 납부할 수 없",
    "일반휴학할 수 없",
)


def is_irreversible_warn(text: str) -> bool:
    """신청하거나 처리된 뒤 돌이킬 수 없거나 제적·취소로 이어지는 주의."""
    return any(signal in text for signal in IRREVERSIBLE_SIGNALS)


def undot_period(period: Period | None) -> dict[str, Any] | None:
    if period is None:
        return None
    out = period.to_dict()
    parts = [{**p, "name": undot(str(p["name"]))} for p in out["parts"]]
    return {**out, "note": undot(str(out["note"])), "parts": parts}


def undot_figure(figure: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if figure is None:
        return None
    rows = [
        [undot(str(c)) for c in r]
        if isinstance(r, list)
        else {k: (undot(v) if isinstance(v, str) else v) for k, v in r.items()}
        for r in figure.get("rows", ())
    ]
    return {**figure, "title": undot(str(figure.get("title", ""))), "rows": rows}


@dataclass(frozen=True, slots=True)
class Step:
    title: str
    text: str
    when: When | None
    when_text: str
    klas: str
    url: str
    question: str
    guide: str  # 이어지는 다른 상황. `enroll/apply`
    todo: bool = False  # 꼭 해야 하는 것. 확인만 하거나 원하는 사람만 하는 단계는 할 일이 아니다
    told_by: When | None = None  # 앞 단계를 마친 뒤 따로 올라오는 공지. 올라오면 알린다
    told_name: str = ""  # 그 공지를 부르는 이름. `합격자 발표`

    @classmethod
    def of(cls, raw: Mapping[str, Any]) -> Step:
        whens = {name: When.of(raw.get(name)) for name in ("when", "told_by")}
        return cls(**{**raw, **whens})


@dataclass(frozen=True, slots=True)
class Case:
    says: str
    then: str
    question: str


@dataclass(frozen=True, slots=True)
class Journey:
    theme: str
    id: str
    tab: str
    mascot: str
    label: str
    when: When | None
    by_steps: bool  # 단계가 서로 다른 신청이다. 대표 날짜는 그 가운데 먼저 오는 것이다
    big: str  # 날짜가 없을 때 크게 보이는 말
    small: str
    action: Mapping[str, str] | None
    figure: Mapping[str, Any] | None
    steps: tuple[Step, ...]
    warn: tuple[str, ...]
    cases: tuple[Case, ...]
    questions: tuple[str, ...]
    office: str
    notices: str  # 이 상황에 보일 공지의 제목. 정규식이고, 비어 있으면 없다
    lead: str  # 가이드 첫 화면에 세울 수 있는가. any, enrolled, leave, 빈 글자면 세우지 않는다
    rest: bool  # 같은 주제에서 아무 상황도 맡지 않은 공지를 맡는다
    task: str  # `내 일정`에서 부르는 이름. 비어 있으면 탭의 이름이다

    @classmethod
    def of(cls, raw: Mapping[str, Any]) -> Journey:
        hero = raw["hero"]
        return cls(
            raw["theme"],
            raw["id"],
            raw["tab"],
            raw["mascot"],
            hero["label"],
            None if hero["when"] == BY_STEPS else When.of(hero["when"]),
            hero["when"] == BY_STEPS,
            hero["text"],
            hero["sub"],
            raw["action"],
            raw["figure"],
            tuple(Step.of(s) for s in raw["steps"]),
            tuple(raw["warn"]),
            tuple(Case(c["if"], c["then"], c["question"]) for c in raw["cases"]),
            tuple(raw["questions"]),
            raw["office"],
            raw["notices"],
            raw["lead"],
            raw["rest"],
            raw.get("task", ""),
        )

    @property
    def key(self) -> str:
        return f"{self.theme}/{self.id}"

    @property
    def name(self) -> str:
        """`내 일정`에서 부르는 이름."""
        return self.task or self.tab

    def whens(self) -> list[When]:
        """대표 날짜가 먼저다."""
        return [w for w in (self.when, *(s.when for s in self.steps)) if w is not None]

    def todos(self) -> list[str]:
        return [s.title for s in self.steps if s.todo]

    def split_warnings(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """돌이킬 수 없는 주의와 나머지 주의."""
        first = tuple(w for w in self.warn if is_irreversible_warn(w))
        rest = tuple(w for w in self.warn if not is_irreversible_warn(w))
        return first, rest

    def applies_with(self) -> str:
        """신청을 마쳤다고 적을 단계. 뒤에 따로 올라오는 공지가 있을 때만 적을 까닭이 있다."""
        return self.todos()[0] if any(s.told_by for s in self.steps) else ""

    def leads(self) -> list[When]:
        """대표 날짜가 될 수 있는 것."""
        if self.by_steps:
            return [s.when for s in self.steps if s.when is not None]
        return [self.when] if self.when is not None else []

    def can_lead(self, enrollment: str) -> bool:
        """재학 상태를 모르면 모두 세운다."""
        return bool(self.lead) and (self.lead == "any" or enrollment in ("", self.lead))

    def takes(self, title: str) -> bool:
        return bool(self.notices) and re.search(self.notices, title) is not None

    def asked(self) -> set[str]:
        return {*(s.question for s in self.steps), *(c.question for c in self.cases)} | {
            *self.questions
        }

    def step_of(self, question_id: str) -> int:
        """이 질문이 몇 번째 단계인가. 단계가 아니면 -1."""
        return next((i for i, s in enumerate(self.steps) if s.question == question_id), -1)

    def step_named_by(self, title: str, label: str) -> str:
        """이 공지의 이 마감이 어느 단계인가. 창업휴학처럼 여기 없는 마감이면 빈 글자다."""
        named = (
            step.title
            for step in self.steps
            if step.todo and step.when is not None
            for rule in step.when.chain()
            if rule.in_notice(title) and label and rule.names(label)
        )
        return next(named, "")

    def near(self, question_id: str) -> list[str]:
        """같은 상황의 다른 질문을 가까운 차례로. 단계가 아니면 같은 종류가 먼저다."""
        steps = [s.question for s in self.steps]
        cases = [c.question for c in self.cases]
        questions = list(self.questions)
        at = self.step_of(question_id)
        if at >= 0:
            found = [*steps[at + 1 :], *reversed(steps[:at]), *cases, *questions]
        elif question_id in cases:
            found = [*cases, *steps, *questions]
        else:
            found = [*questions, *steps, *cases]
        return [q for q in dict.fromkeys(found) if q and q != question_id]


class JourneyBook:
    def __init__(self, journeys: Iterable[Journey]) -> None:
        self._all = tuple(journeys)
        self._by_key = {j.key: j for j in self._all}

    def rules(self) -> Iterator[tuple[str, When]]:
        """날짜를 찾는 말 모두와 그것이 놓인 자리. `국가장학금 1차 신청`처럼 부른다."""
        for j in self._all:
            for place, when in ((j.label, j.when), *((s.title, s.when) for s in j.steps)):
                for rule in when.chain() if when else ():
                    if rule.notice:
                        yield f"{j.tab} {place}", rule

    def places(self) -> Iterator[tuple[Journey, str, When]]:
        """날짜를 붙이는 자리. 대표 날짜와 단계마다 하나다."""
        for j in self._all:
            for place, when in ((j.label, j.when), *((s.title, s.when) for s in j.steps)):
                if when is not None:
                    yield j, place, when

    def dated(self) -> list[Journey]:
        """대표 날짜가 있는 상황."""
        return [j for j in self._all if j.leads()]

    def others(self, when: When) -> list[When]:
        """이 날짜 말고 다른 자리가 맡은 날."""
        mine = set(when.chain())
        return [rule for _, rule in self.rules() if rule not in mine]

    def misses(self, title: str, labels: Sequence[str]) -> list[str]:
        """이 공지에서 날짜를 찾기로 했는데 맞는 마감 이름이 하나도 없는 자리."""
        return [
            place
            for place, rule in self.rules()
            if rule.in_notice(title) and labels and not any(rule.names(label) for label in labels)
        ]

    def of_theme(self, theme: str) -> list[Journey]:
        return [j for j in self._all if j.theme == theme]

    def get(self, key: str) -> Journey | None:
        return self._by_key.get(key)

    def for_deadline(self, title: str, label: str) -> Journey | None:
        """이 마감을 단계로 가진 상황. 한 공지에 휴학과 군휴학이 함께 있어 제목만으로는 모른다."""
        first = self.for_notice(title)
        if first is not None and first.step_named_by(title, label):
            return first
        # 다른 상황은 이 마감을 첫째로 찾을 때만. 재수강은 추가 신청을 차선으로 받을 뿐이다
        return next(
            (
                j
                for j in self._all
                for s in j.steps
                if s.todo and s.when and label
                if s.when.in_notice(title) and s.when.names(label)
            ),
            None,
        )

    def share(self, theme: str, titles: Mapping[str, str]) -> dict[str, list[str]]:
        """주제의 공지를 상황마다 나눈다. 여러 상황에 맞으면 모두에 두고, 빠지는 공지는 없다."""
        found = self.of_theme(theme)
        shared = {j.id: [i for i, t in titles.items() if j.takes(t)] for j in found}
        taken = {i for ids in shared.values() for i in ids}
        for j in found:
            if j.rest:
                shared[j.id] = [i for i in titles if i in shared[j.id] or i not in taken]
        return shared

    def for_notice(self, title: str) -> Journey | None:
        """대표 날짜, 단계의 날짜, 신청한 뒤에 기다리는 공지의 차례로 맞는 상황을 고른다."""
        return self._first(lambda w: w.cites(title))

    def for_event(self, title: str) -> Journey | None:
        return self._first(lambda w: w.in_event(title))

    def _first(self, matches: Any) -> Journey | None:
        lead = (j for j in self._all if any(matches(w) for w in j.leads()))
        some = (j for j in self._all if any(matches(w) for w in j.whens()))
        told = (j for j in self._all if any(s.told_by and matches(s.told_by) for s in j.steps))
        return next(lead, None) or next(some, None) or next(told, None)

    def for_question(self, question_id: str) -> Journey | None:
        """단계로 나오는 상황이 먼저다."""
        step = (j for j in self._all if j.step_of(question_id) >= 0)
        some = (j for j in self._all if question_id in j.asked())
        return next(step, None) or next(some, None)
