"""한 낱말이 다른 낱말 안에 우연히 들어 있을 때 빼는 규칙."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WordExclusionRule:
    """`word`를 찾을 때 `pattern`에 맞는 꼴(`전과목`, `전과정`)은 같은 말로 세지 않는다."""

    word: str
    pattern: re.Pattern[str]

    def clean(self, text: str) -> str:
        """찾을 대상 글에서 헷갈리는 꼴을 비운다."""
        return self.pattern.sub(" ", text)

    def excludes(self, query_word: str) -> bool:
        """찾는 말 자체가 헷갈리는 꼴인지 본다."""
        return self.pattern.fullmatch(query_word) is not None


WORD_EXCLUSION_RULES: tuple[WordExclusionRule, ...] = (
    WordExclusionRule("전과", re.compile(r"전과(?:목|정)")),
)


def exclusion_for_word(word: str) -> WordExclusionRule | None:
    """찾는 말에 적용할 제외 규칙."""
    return next((rule for rule in WORD_EXCLUSION_RULES if rule.word == word), None)


def is_excluded_query_word(word: str) -> bool:
    """`전과목`처럼 짧은 낱말(`전과`)과 뜻이 달라 조각으로 맞추면 안 되는 말인지."""
    return any(rule.excludes(word) for rule in WORD_EXCLUSION_RULES)
