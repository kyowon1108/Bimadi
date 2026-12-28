"""관련 공지를 찾는 말과 빼는 말의 단일 규칙 객체."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

OVER_WORDS: tuple[str, ...] = (
    "결과",
    "합격",
    "명단",
    "발표",
    "확정",
    "후기",
    "수기",
    "수상",
    "인터뷰",
    "전시회",
)
EVENT_WORDS: tuple[str, ...] = (
    "이벤트",
    "공모전",
    "후기",
    "전시회",
    "설명회",
)
DEFAULT_EXCLUDED: tuple[str, ...] = tuple(dict.fromkeys((*OVER_WORDS, *EVENT_WORDS)))

SCHOLARSHIP_EXCLUDED: tuple[str, ...] = (
    *DEFAULT_EXCLUDED,
    "대학원",
    "정부초청",
    "정부초정",
    "어학연수",
    "생활생",
    "지급(예정)",
    "지급예정",
    "지급안내",
)

EXTERNAL_SCHOLARSHIP_EXCLUDED: tuple[str, ...] = (
    *SCHOLARSHIP_EXCLUDED,
    "한국장학재단",
    "연구재단",
    "국가장학",
    "국가근로",
    "근로장학",
    "성적우수",
    "프론티어",
    "화도",
    "동해장학",
    "지역인재",
    "국가우수",
    "다자녀",
    "생활비장학",
    "교직원",
    "직계자녀",
    "봉사장학",
    "가족장학",
    "재난장학",
    "마이크로모듈",
    "체육특기",
    "교내",
    "주거안정",
    "학자금대출",
)

ENROLLMENT_EXCLUDED: tuple[str, ...] = (
    *DEFAULT_EXCLUDED,
    "계절학기",
    "계절수업",
    "동계계절",
    "하계계절",
    "여름학기",
    "겨울학기",
    "MOOC",
    "mooc",
)

CORE_SCHOLARSHIP_WORDS: tuple[str, ...] = (
    "국가장학금",
    "성적우수",
    "프론티어",
    "화도",
    "동해장학",
)

WORK_STUDY_QUESTION = re.compile(r"근로장학|국가근로")


def compact(text: str) -> str:
    return "".join(text.split())


@dataclass(frozen=True, slots=True)
class NoticeRule:
    """관련 공지를 찾는 말(`include`)과 빼는 말(`exclude`)만 담는다."""

    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()

    def queries(self) -> list[dict[str, str]]:
        return [{"q": word} for word in self.include]

    def matches(self, title: str) -> bool:
        if not self.include:
            return False
        tight = compact(title)
        if not any(compact(word) in tight for word in self.include):
            return False
        return not any(compact(word) in tight for word in self.exclude)


@dataclass(frozen=True, slots=True)
class NoticeQueryRule:
    """질문 제목이 `pattern`과 맞을 때 쓸 `NoticeRule`. `pattern`이 없으면 기본 규칙이다."""

    rule: NoticeRule
    pattern: re.Pattern[str] | None = None

    def matches_question(self, title: str) -> bool:
        return self.pattern is None or bool(self.pattern.search(title))


def named_scholar_rule(name: str) -> NoticeQueryRule:
    return NoticeQueryRule(
        rule=NoticeRule(include=(name,), exclude=SCHOLARSHIP_EXCLUDED),
        pattern=re.compile(name),
    )


def default_words_from_links(default_links: Sequence[dict[str, str]]) -> tuple[str, ...]:
    return tuple(link["q"] for link in default_links if link.get("q"))


def _pick_rule(rules: Sequence[NoticeQueryRule], q_title: str) -> NoticeRule | None:
    for entry in rules:
        if entry.matches_question(q_title):
            return entry.rule
    return None


@dataclass(frozen=True, slots=True)
class CategoryNoticeRules:
    """분류 하나에 대한 질문별 `NoticeRule` 선택기."""

    category: str
    rules: tuple[NoticeQueryRule, ...] = ()
    default_rule: NoticeRule | None = None
    apply_without_default_links: bool = False

    def resolve(
        self,
        q_title: str,
        default_links: Sequence[dict[str, str]],
        kinds: Sequence[str],
        *,
        has_links: bool,
    ) -> NoticeRule:
        if kinds:
            return NoticeRule(include=tuple(kinds), exclude=DEFAULT_EXCLUDED)
        if self.rules and (default_links or (has_links and self.apply_without_default_links)):
            picked = _pick_rule(self.rules, q_title)
            if picked is not None:
                return picked
        if self.default_rule is not None:
            return self.default_rule if default_links else NoticeRule()
        return NoticeRule(
            include=default_words_from_links(default_links),
            exclude=DEFAULT_EXCLUDED,
        )


@dataclass(frozen=True, slots=True)
class ScholarshipCategoryRules(CategoryNoticeRules):
    """장학 질문: 세부 장학 규칙이 우선이고, 없으면 핵심 장학금 규칙을 쓴다."""

    def resolve(
        self,
        q_title: str,
        default_links: Sequence[dict[str, str]],
        kinds: Sequence[str],
        *,
        has_links: bool,
    ) -> NoticeRule:
        for entry in self.rules:
            if entry.pattern is not None and entry.matches_question(q_title):
                return entry.rule
        if kinds:
            return NoticeRule(include=tuple(kinds), exclude=SCHOLARSHIP_EXCLUDED)
        if default_links:
            return NoticeRule(include=CORE_SCHOLARSHIP_WORDS, exclude=SCHOLARSHIP_EXCLUDED)
        return NoticeRule()


@dataclass(frozen=True, slots=True)
class EnrollmentCategoryRules(CategoryNoticeRules):
    """수강신청 질문: 학점교류만 따로, 나머지는 계절수업과 MOOC를 뺀 수강 규칙을 쓴다."""

    def resolve(
        self,
        q_title: str,
        default_links: Sequence[dict[str, str]],
        kinds: Sequence[str],
        *,
        has_links: bool,
    ) -> NoticeRule:
        if kinds:
            return NoticeRule(include=tuple(kinds), exclude=ENROLLMENT_EXCLUDED)
        if not default_links:
            return NoticeRule()
        if "학점교류" in q_title:
            return NoticeRule(include=("학점교류",), exclude=DEFAULT_EXCLUDED)
        return NoticeRule(
            include=("수강신청", "수강정정", "수강포기", "재수강"),
            exclude=ENROLLMENT_EXCLUDED,
        )
