"""공지 검색. 모든 낱말이 맞는 글을 찾고, 없으면 대부분이 맞는 글을 찾는다."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from app.domain.search.index import FieldIndex, Match, Place
from app.domain.search.lexicon import ASPECTS
from app.domain.search.policy import MatchPolicy
from app.domain.search.reader import QueryReader

_MOST = 0.6  # 일부만 맞을 때 넘어야 하는, 맞은 낱말의 무게
# 무엇을 하는지만 말하는 낱말. `휴학 연장`에서 `연장`만 맞은 글은 찾는 것이 아니다
_LIGHT = (ASPECTS | {"신청", "접수", "제출", "서류", "모집", "연장", "변경"}) - {"발표", "결과"}
_MUST = {"취소", "발표", "결과"}  # 모집하는 글과 다른 글을 찾는 말. 이 말이 없으면 찾는 글이 아니다
_WHEN = re.compile(r"\d+|\d*(?:학년도|학기|학년|차|년|월|일)")  # 어느 때인지만 말하는 낱말
# 연도, 학기, 차수. `1·2학기`와 `1~3차`는 그 사이를 모두 부른다. `2022학번`, `90년 전통`,
# `2차 전지`는 때가 아니다
_TIMES = (
    re.compile(r"(?<!\d)20(\d\d)(?!\d|학번|명|원|년생)|(?<!\d)(\d\d(?=학?년도)|2\d(?=년(?!생)))"),
    re.compile(r"(?<!\d)(?:([12])[ ·/&])?([12]) ?학기"),
    re.compile(
        r"(?<!\d)(?:(\d{1,2})[ ·/&])?(\d{1,2}) ?차(?! ?(?:전지|산업))"
        r"(?=추가|모집|신청|접수|선발|합격|발표|[^가-힣]|$)"
    ),
)


@dataclass(frozen=True, slots=True)
class SearchResult:
    scores: Mapping[str, float] = field(default_factory=dict)
    corrected: str = ""
    in_conditions_only: bool = False
    places: Mapping[str, Place] = field(default_factory=dict)
    title_ids: frozenset[str] = frozenset()


class SearchEngine:
    def __init__(
        self,
        index: FieldIndex,
        reader: QueryReader,
        policy: MatchPolicy | None = None,
    ) -> None:
        self._index = index
        self._reader = reader
        self._policy = policy or MatchPolicy()

    def search(
        self,
        query: str,
        exact: bool = False,
        *,
        policy: MatchPolicy | None = None,
    ) -> SearchResult:
        reading = self._reader.read(query, exact)
        return self.search_reading(reading, policy=policy)

    def count(self, word: str) -> int:
        """친 글자 그대로 찾았을 때 나오는 글의 수. 자동 완성이 낱말 수천 개를 센다."""
        reading = self._reader.read(word, exact=True)
        if len(reading.groups) != 1:
            return len(self.search_reading(reading).scores)
        when = _times_in(" ".join(reading.words))
        held = self._index.holders(reading.groups[0])
        return sum(not self._is_other_time(i, when) for i in held) if any(when) else len(held)

    def search_reading(
        self,
        reading,
        *,
        policy: MatchPolicy | None = None,
    ) -> SearchResult:
        found = [self._index.matches(same) for same in reading.groups]
        if not found:
            return SearchResult()
        when = _times_in(" ".join(reading.words))
        together = self._of_that_time(
            self._all_of(found, reading.words), when
        ) or self._of_that_time(self._most_of(found, reading.words), when)
        picked = (policy or self._policy).select(self._index.ids, together)
        if reading.corrected and not picked.matches:  # 고쳐도 없으면 친 말 그대로 없다고 한다
            return SearchResult()
        return SearchResult(
            scores={nid: m.score for nid, m in picked.matches.items()},
            corrected=reading.corrected,
            in_conditions_only=picked.in_conditions_only,
            places=picked.places,
            title_ids=picked.title_ids,
        )

    def _of_that_time(self, found: dict[int, Match], when: list[set[int]]) -> dict[int, Match]:
        """제목에 다른 연도, 학기, 차수가 적힌 글은 뺀다. 적히지 않은 글은 남긴다."""
        if not any(when):
            return found

        return {i: m for i, m in found.items() if not self._is_other_time(i, when)}

    def _is_other_time(self, i: int, when: list[set[int]]) -> bool:
        pairs = zip(when, _times_in(self._index.title(i)), strict=True)
        return any(asked and named and asked.isdisjoint(named) for asked, named in pairs)

    @staticmethod
    def _all_of(found: list[dict[int, Match]], words: Sequence[str]) -> dict[int, Match]:
        topics = {n for n, w in enumerate(words) if not _is_light(w)}
        common = set.intersection(*(set(f) for f in found))
        return {i: _joined([(n, f[i]) for n, f in enumerate(found)], topics) for i in common}

    @staticmethod
    def _most_of(found: list[dict[int, Match]], words: Sequence[str]) -> dict[int, Match]:
        """드문 낱말일수록 무겁다. 자료에 아예 없는 말이 섞였으면 그 말이 가장 무겁다.

        때와 가벼운 낱말은 맞으면 보태고 없어도 깎지 않는다. 그것만 맞은 글은 넣지 않는다.
        """
        topics = {n for n, w in enumerate(words) if not _is_light(w)}
        must = {n for n, w in enumerate(words) if w in _MUST}
        rarity = [1 / (1 + len(f)) ** 0.5 for f in found]
        out = {}
        for i in {i for n in topics for i in found[n]}:
            have = {n for n, f in enumerate(found) if i in f}
            whole = sum(rarity[n] for n in topics | have)
            if must <= have and sum(rarity[n] for n in have) >= _MOST * whole:
                out[i] = _joined([(n, found[n][i]) for n in have], topics)
        return out


def _is_light(word: str) -> bool:
    return word in _LIGHT or _WHEN.fullmatch(word) is not None


def _times_in(text: str) -> list[set[int]]:
    """글이 부르는 연도들, 학기들, 차수들."""
    named: list[set[int]] = []
    for kind in _TIMES:
        spans = [[int(n) for n in m.groups() if n] for m in kind.finditer(text)]
        named.append({n for s in spans for n in (*s, *range(s[0], s[-1]))})
    return named


def _joined(matches: Sequence[tuple[int, Match]], topics: set[int]) -> Match:
    chosen = [m for n, m in matches if n in topics] or [m for _, m in matches]
    places = [m.place for m in chosen]
    in_title = any(m.in_title for m in chosen)
    # 핵심어 하나가 제목에 있고 다른 말이 본문에 있으면(`국가장학금 재수강`) 조건급으로 남긴다
    best = max(places)
    worst = min(places)
    split = best >= Place.UP_FRONT > worst
    place = Place.IN_CONDITIONS if split else worst
    return Match(sum(m.score for _, m in matches), place, in_title)
