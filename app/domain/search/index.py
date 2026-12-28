"""칸마다 무게를 달리한 BM25. 글자가 그대로 들어 있는지를 보고, 낱말 첫머리에 있으면 더 친다."""

from __future__ import annotations

import math
import re
from bisect import bisect_right
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum
from itertools import accumulate

from app.domain.search.exclusions import exclusion_for_word

# 칸의 무게. 본문은 스쳐 지나가는 말이 많아 가장 가볍다
FIELD_WEIGHTS: dict[str, float] = {
    "title": 5.0,
    "source": 3.0,
    "topics": 3.0,
    "conditions": 2.0,
    "summary": 1.5,
    "facts": 1.5,
    "body": 1.0,
}
_FRONT_FIELDS = frozenset({"title", "source", "topics"})
_TITLE_FIELDS = frozenset({"title", "source"})
_CONDITION_FIELDS = frozenset({"conditions"})
_K = 1.6
_B = 0.5
_INSIDE = 0.5  # `장학`이 `국가장학금` 안에 있는 것은 첫머리에 있는 것의 절반만 친다


@dataclass(frozen=True, slots=True)
class Term:
    """찾을 말 하나와 그 무게. 같은 말은 친 말보다 가볍다."""

    text: str
    weight: float = 1.0
    as_typed: bool = False  # 친 글자 그대로. 제목에 이 말이 든 글이 맨 앞이다


@dataclass(frozen=True, slots=True)
class _Field:
    spaced: str  # 앞뒤에 빈칸을 둔 글
    tight: str  # 띄어쓰기를 지운 글


class Place(IntEnum):
    """어디에 나왔나. 친 말 그대로 제목에 > 제목/주제 > 조건 > 본문(반복·요약) > 스침 차례다."""

    MENTIONED = 0
    IN_BODY = 1
    IN_CONDITIONS = 2
    UP_FRONT = 3
    AS_TYPED = 4


@dataclass(frozen=True, slots=True)
class Match:
    score: float
    place: Place
    in_title: bool = False


class _Corpus:
    """모든 글을 이어 붙인 것. 글자가 든 글만 먼저 골라, 나머지는 칸마다 세지 않는다."""

    def __init__(self, docs: Sequence[Mapping[str, _Field]], names: Collection[str]) -> None:
        texts = ["\n".join(f.tight for n, f in d.items() if n in names) + "\n" for d in docs]
        self._text = "".join(texts)
        self._ends = list(accumulate(len(t) for t in texts))

    def holding(self, word: str) -> Iterator[int]:
        """`word`가 들었을 수 있는 글. 빈칸은 따지지 않으니 정말 들었는지는 부르는 쪽이 센다."""
        tight = word.replace(" ", "")
        at = self._text.find(tight)
        while at >= 0:
            i = bisect_right(self._ends, at)
            if i == len(self._ends):
                return
            yield i
            at = self._text.find(tight, self._ends[i])


class FieldIndex:
    def __init__(self, documents: Mapping[str, Mapping[str, str]]) -> None:
        """`documents`는 `{번호: {칸 이름: 다듬은 글}}`."""
        self.ids: tuple[str, ...] = tuple(documents)
        self._docs: list[dict[str, _Field]] = [
            {name: _Field(f" {text} ", text.replace(" ", "")) for name, text in d.items() if text}
            for d in documents.values()
        ]
        self._average = {
            name: (sum(len(d[name].tight) for d in self._docs if name in d) or 1)
            / (sum(name in d for d in self._docs) or 1)
            for name in FIELD_WEIGHTS
        }
        self._all = _Corpus(self._docs, FIELD_WEIGHTS)
        self._front = _Corpus(self._docs, _FRONT_FIELDS)

    def matches(self, same: Sequence[Term]) -> dict[int, Match]:
        """같은 말 가운데 하나라도 든 글. 가장 잘 맞는 말의 점수를 쓴다."""
        best: dict[int, Match] = {}
        for term in same:
            found = self._frequencies(term.text)
            if not found:
                continue
            idf = math.log(1 + (len(self._docs) - len(found) + 0.5) / (len(found) + 0.5))
            for i, (frequency, where, in_title) in found.items():
                place = Place.AS_TYPED if term.as_typed and in_title else where
                score = term.weight * idf * frequency / (_K + frequency)
                before = best.get(i)
                if before is None:
                    best[i] = Match(score, place, in_title)
                else:
                    best[i] = Match(
                        max(score, before.score),
                        max(place, before.place),
                        in_title or before.in_title,
                    )
        return best

    def holders(self, same: Sequence[Term]) -> set[int]:
        """`matches`가 찾는 글의 번호만. 점수를 매기지 않아 빠르다."""
        return {
            i
            for term in same
            for count in [_counter(term.text)]
            for i in self._all.holding(term.text)
            if any(count(f, _is_passing(name)) for name, f in self._docs[i].items())
        }

    def title(self, i: int) -> str:
        field = self._docs[i].get("title")
        return field.spaced if field else ""

    def has(self, text: str, in_title: bool = False) -> bool:
        """`in_title`이면 제목과 올린 곳, 주제어에서만 본다."""
        if in_title:
            count = _counter(text)
            return any(
                count(field, False)
                for i in self._front.holding(text)
                for name, field in self._docs[i].items()
                if name in _FRONT_FIELDS
            )
        return bool(self._frequencies(text, first_only=True))

    def _frequencies(
        self, text: str, first_only: bool = False
    ) -> dict[int, tuple[float, Place, bool]]:
        count = _counter(text)
        tight = text.replace(" ", "")
        found: dict[int, tuple[float, Place, bool]] = {}
        for i in self._all.holding(text):
            doc = self._docs[i]
            total, place, in_title = 0.0, Place.MENTIONED, False
            for name, field in doc.items():
                if tight not in field.tight:
                    continue
                times = count(field, _is_passing(name))
                if times:
                    longer = len(field.tight) / self._average[name]
                    total += FIELD_WEIGHTS[name] * times / (1 - _B + _B * longer)
                    if name in _FRONT_FIELDS:
                        place = Place.UP_FRONT
                        if name in _TITLE_FIELDS:
                            in_title = True
                    elif name in _CONDITION_FIELDS:
                        place = max(place, Place.IN_CONDITIONS)
                    elif times >= 2:
                        place = max(place, Place.IN_BODY)
            if total:
                found[i] = (total, place, in_title)
                if first_only:
                    break
        return found


def _is_passing(name: str) -> bool:
    """스쳐 지나가는 말이 많은 칸."""
    return name not in _FRONT_FIELDS and name not in _CONDITION_FIELDS


def whole_word(word: str) -> re.Pattern[str]:
    """영문은 온전한 낱말로만 찾는다. `kmooc`은 `K-MOOC`과도 맞는다."""
    letters = word if word.isalpha() and len(word) >= 4 else ""
    spelled = "[ -]?".join(letters) if letters else re.escape(word)
    return re.compile(rf"(?<![0-9a-z]){spelled}(?![0-9a-z])")


def _starts(field: _Field, word: str) -> int:
    """낱말 첫머리에 있는 수. `학적/등록/상담`과 `학습·과제`의 가운데 말도 첫머리다."""
    text = field.spaced
    return text.count(f" {word}") + text.count(f"/{word}") + text.count(f"·{word}")


def _counter(text: str):
    """찾는 말의 꼴에 맞춰 세는 법을 고른다."""
    word = text.strip()
    tight = word.replace(" ", "")
    if word.isascii():  # `ai`가 `email` 안에서 나오지 않게 한다
        whole = whole_word(word)
        return lambda field, _body: float(len(whole.findall(field.spaced)))
    if len(tight) >= 3:

        def long(field: _Field, _body: bool) -> float:
            total = field.tight.count(tight)
            if not total:
                return 0.0
            first = min(_starts(field, word), total)
            return first + _INSIDE * (total - first)

        return long

    rule = exclusion_for_word(word)
    if rule is not None:

        def excluded(field: _Field, body: bool) -> float:
            cleaned = rule.clean(field.spaced)
            first = cleaned.count(f" {word}")
            if body:
                return float(first)
            return first + _INSIDE * (cleaned.count(word) - first)

        return excluded

    def short(field: _Field, body: bool) -> float:
        first = _starts(field, word)
        if body:  # 두 글자는 긴 글 속에서 우연히 이어진다(`안전과`의 `전과`)
            return float(first)
        return first + _INSIDE * (field.spaced.count(word) - first)

    return short


def vocabulary(texts: Iterable[str]) -> dict[str, int]:
    """다듬은 글들에 나온 낱말과 그 말이 나온 글의 수."""
    counts: dict[str, int] = {}
    for text in texts:
        for word in set(text.split()):
            if len(word) >= 2 and not word[0].isdigit():
                counts[word] = counts.get(word, 0) + 1
    return counts
