"""잘못 친 말 고치기. 아는 말 가운데 낱자가 가장 가까운 것을 고른다."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping

from app.domain.search.hangul import distance, from_keyboard, initials, is_initials, jamo


def _allowed(word: str) -> int:
    """몇 낱자까지 달라도 잘못 친 말로 볼까. 0이면 고치지 않는다."""
    if len(word) < 3 or any(c.isdigit() for c in word):  # `22학번`, `제40회`는 다른 값이다
        return 0
    if word.isascii():  # 영문은 한 글자가 낱자 하나라 두 글자만 달라도 다른 말이다
        return 1 if len(word) >= 5 else 0
    return 1 if len(word) == 3 else 2


class Speller:
    def __init__(self, vocabulary: Mapping[str, int]) -> None:
        """`vocabulary`는 낱말과 그 말이 나온 공지 수. 많이 나온 말을 먼저 고른다."""
        self._count = dict(vocabulary)
        self._by_length: dict[int, list[tuple[str, str]]] = defaultdict(list)
        self._by_initials: dict[str, list[str]] = defaultdict(list)
        for word in self._count:
            if len(word) >= 2:
                spelled = jamo(word)
                self._by_length[len(spelled)].append((spelled, word))
                self._by_initials[initials(word)].append(word)

    def correct(self, word: str) -> str:
        """고친 말. 고칠 것이 없거나 가까운 말이 없으면 빈 글자."""
        if is_initials(word):
            return self._most_common(self._by_initials.get(word, []))
        typed = from_keyboard(word)
        if typed in self._count:
            return typed
        return (self._nearest(typed) if typed else "") or self._nearest(word)

    def _most_common(self, words: list[str]) -> str:
        return max(words, key=lambda w: (self._count[w], w), default="")

    def _nearest(self, word: str) -> str:
        limit = _allowed(word)
        if not limit:
            return ""
        spelled = jamo(word)
        best: tuple[int, int, str] | None = None
        for length in range(len(spelled) - limit, len(spelled) + limit + 1):
            for other, candidate in self._by_length.get(length, ()):
                if candidate[0] != word[0] and candidate[-1] != word[-1]:
                    continue  # 첫 글자와 끝 글자가 모두 다르면 다른 말이다
                gap = distance(spelled, other, limit)
                if gap <= limit:
                    found = (gap, -self._count[candidate], candidate)
                    best = found if best is None else min(best, found)
        return best[2] if best else ""
