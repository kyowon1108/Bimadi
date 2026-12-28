"""질문 줄 아래에 한 줄로 보일 짧은 답을 고른다.

`answer_shapes.json`의 `short`는 고치지 않고, 결론의 숫자·적용 학기·조건 표지를 빠뜨렸는지
가려서 빠뜨렸으면 결론의 첫 문장을 쓴다. 가운뎃점은 남기지 않는다.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.domain.plain_words import undot
from app.domain.questions import Question, split_answer
from app.seed.guide import shape_of

_NUM_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
_FULL_TERM_RE = re.compile(r"(\d{4})\s*(?:학년도|년|-)\s*([12])(?:\s*학기)?")
_BARE_TERM_RE = re.compile(r"(?<!\d)([12])\s*학기")
_DOT_RE = re.compile(r"\s*·\s*")


def _clean_line(raw: str) -> str:
    text = undot(raw)
    text = _DOT_RE.sub(", ", text)
    return " ".join(text.split())


def _terms_in(text: str) -> set[str]:
    found: set[str] = set()
    for m in _FULL_TERM_RE.finditer(text):
        found.add(f"{m[1]}-{m[2]}")
    stripped = _FULL_TERM_RE.sub(" ", text)
    for m in _BARE_TERM_RE.finditer(stripped):
        found.add(f"term-{m[1]}")
    return found


class MissingConditionRule(ABC):
    """짧은 답이 결론의 필수 조건을 빠뜨렸는지 살피는 규칙 하나."""

    name: str

    @abstractmethod
    def is_missing(self, short: str, conclusion: str) -> bool: ...


class MissingNumberRule(MissingConditionRule):
    """평점, 학번, 학점, 날짜, 횟수 같은 숫자가 빠졌는지 본다."""

    name = "number"

    def is_missing(self, short: str, conclusion: str) -> bool:
        short_nums = {m.replace(",", "") for m in _NUM_RE.findall(short)}
        conc_nums = {m.replace(",", "") for m in _NUM_RE.findall(conclusion)}
        return bool(conc_nums - short_nums)


class MissingTermRule(MissingConditionRule):
    """적용 학기(`2027학년도 1학기`, `1학기` 등)가 빠졌는지 본다."""

    name = "term"

    def is_missing(self, short: str, conclusion: str) -> bool:
        return bool(_terms_in(conclusion) - _terms_in(short))


@dataclass(frozen=True, slots=True)
class PatternConditionRule(MissingConditionRule):
    """`~이면`, `~만`, `~외` 같은 조건 표지가 결론에만 있는지 본다."""

    name: str
    pattern: re.Pattern[str]

    def is_missing(self, short: str, conclusion: str) -> bool:
        return bool(self.pattern.search(conclusion)) and not bool(self.pattern.search(short))


DEFAULT_RULES: tuple[MissingConditionRule, ...] = (
    MissingNumberRule(),
    MissingTermRule(),
    PatternConditionRule(
        "if",
        re.compile(
            r"(?:아니면|이면|라면|다면|(?<=[가-힣])(?:있|없|받|되|돼|않|지나|넘|같|다르)으면)"
        ),
    ),
    PatternConditionRule(
        "only",
        re.compile(
            r"다만|(?<!지)(?<=[가-힣0-9])만"
            r"(?=\s|,|\.|도|이|의|을|를|에|가능|신청|되|돼|할|인정|해당|제출|납부|포함|제외|선택|받|가|남|쓰|보|$)"
        ),
    ),
    PatternConditionRule(
        "except",
        re.compile(r"제외|이외|예외|(?<=[\s가-힣0-9])외(?:에|의|는|로|도|\s|$)"),
    ),
)


class ShortAnswerGuard:
    """짧은 답의 조건 누락을 막고 한 줄로 다듬는다."""

    def __init__(self, rules: tuple[MissingConditionRule, ...] = DEFAULT_RULES) -> None:
        self._rules = rules

    def missing(self, short: str, conclusion: str) -> tuple[str, ...]:
        """빠진 조건 규칙의 이름들을 돌려준다."""
        if not short or not conclusion:
            return ()
        return tuple(rule.name for rule in self._rules if rule.is_missing(short, conclusion))

    def choose(self, short: str, conclusion: str) -> str:
        """짧은 답이 조건을 빠뜨렸으면 결론의 첫 문장을 고르고, 가운뎃점을 없앤다."""
        first, _ = split_answer(conclusion or "")
        clean_short = _clean_line(short)
        clean_first = _clean_line(first)
        if not clean_short:
            return clean_first
        if clean_first and self.missing(clean_short, clean_first):
            return clean_first
        return clean_short

    def for_question(self, q: Question | None) -> str:
        """질문 줄 아래에 한 줄로 보일 답. 확인이 필요한 답(`not sure`)은 비운다."""
        if q is None or not q.sure:
            return ""
        shape = shape_of(q.id, q.fingerprint)
        raw_short = str(shape.get("short") or "").strip() if shape else ""
        line = self.choose(raw_short, q.answer)
        if not line or line == q.title or "확인 필요" in line or "확인이 필요" in line:
            return ""
        return line


SHORT_ANSWER_GUARD = ShortAnswerGuard()
