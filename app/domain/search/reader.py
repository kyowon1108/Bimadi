"""검색어 읽기. 줄임말을 풀고, 조사를 떼고, 붙여 쓴 말을 나누고, 잘못 친 말을 고친다."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from app.domain.school_rules import read_question
from app.domain.search.index import Term
from app.domain.search.lexicon import Lexicon
from app.domain.search.normalizer import Normalizer, year_in
from app.domain.search.speller import Speller

_SAME_WEIGHT = 0.7
# 낱말의 끝소리일 수 있는 `가`, `로`, `도`는 뺀다. `창업가`는 `창업`이 아니다
_SURE_PARTICLES = frozenset("은 는 이 을 를 에서 으로".split())
_FAR_MORE = 10


@dataclass(frozen=True, slots=True)
class Reading:
    """읽은 검색어. `groups`의 묶음은 모두, 묶음 안의 말은 하나만 맞으면 된다."""

    words: tuple[str, ...]
    groups: tuple[tuple[Term, ...], ...]
    corrected: str = ""


def _year_terms(written: str) -> tuple[Term, ...]:
    """`2027학년도`라고 쳐도 `2027년` 공지를 찾되, 친 그대로 적힌 제목이 앞이다."""
    typed = Term(written, as_typed=True)
    return (typed,) if written == written[:4] else (Term(written[:4]), typed)


class QueryReader:
    def __init__(
        self,
        normalizer: Normalizer,
        lexicon: Lexicon,
        speller: Speller,
        counts: Mapping[str, int],
        is_titled: Callable[[str], bool],
        is_used: Callable[[str], bool],
    ) -> None:
        """`counts`는 제목이나 이름에 온전히 나온 낱말과 그 수다.

        `is_titled`는 찾을 글의 제목이나 이름에, `is_used`는 어느 글에든 든 글자인지다.
        """
        self._normalizer = normalizer
        self._lexicon = lexicon
        self._speller = speller
        self._counts = counts
        self._is_titled = is_titled
        self._is_used = is_used

    def read(self, query: str, exact: bool = False) -> Reading:
        if read_question(query):  # `B0 재수강`은 규정이 답한다. 공지는 재수강이 든 것을 찾는다
            return Reading(("재수강",), (self._same("재수강"),))
        words: list[str] = []
        whole: dict[str, str] = {}
        fixed: dict[str, str] = {}
        written: dict[str, str] = {}
        for raw in self._joined(self._normalizer.words(query)):
            if year := year_in(raw):
                words.append(year[0])
                written[year[0]] = year[1]
                continue
            pieces, changed = self._understand(raw, exact)
            words += pieces
            if len(pieces) > 1:
                whole |= dict.fromkeys(pieces, raw)
            if changed:
                fixed[raw] = " ".join(pieces)
        words = list(dict.fromkeys(words))
        # 묻는 말은 그대로 두고 잘못 친 낱말만 바꿔 보인다
        spelled = (fixed.get(w, w) for w in self._normalizer.text(query).split())
        return Reading(
            tuple(words),
            # 나눈 말은 붙여 쓴 글과도 맞는다. 본문에 `취업지원`이라고만 적힌 글이 빠지지 않는다
            tuple(
                (
                    *(_year_terms(written[w]) if w in written else self._same(w, exact)),
                    *([Term(whole[w])] if w in whole else []),
                )
                for w in words
            ),
            " ".join(spelled) if fixed else "",
        )

    def _joined(self, words: list[str]) -> list[str]:
        """띄어 쓴 `국가 장학금`을 `국가장학금`으로, `과 바꾸기`를 `과바꾸기`로 붙인다."""
        out: list[str] = []
        for word in words:
            if out and (
                out[-1] + word in self._lexicon.words or self._lexicon.knows(out[-1] + word)
            ):
                out[-1] += word
            elif out and out[-1] in {"과", "전공"} and word.startswith(("바꾸", "옮기")):
                out[-1] = "과바꾸기" if out[-1] == "과" else "전공바꾸기"
            else:
                out.append(word)
        return out

    def _understand(self, word: str, exact: bool) -> tuple[list[str], bool]:
        """`(낱말들, 고쳤는지)`."""
        if self._lexicon.knows(word):
            return [word], False
        stem = self._normalizer.stem(word, self._knows)
        if stem != word and (word not in self._counts or self._is_inflected(word, stem)):
            return [stem], False
        if word in self._counts:
            return [word], False
        if self._is_titled(word):
            return [word], False
        pieces = self._split(word)
        if pieces:
            return pieces, False
        if exact or self._is_used(word):
            return [word], False
        better = self._speller.correct(word)
        return ([better], True) if better else ([word], False)

    def _is_inflected(self, word: str, stem: str) -> bool:
        """제목에 `특강이`라고 적힌 글이 있어도 `특강`을 찾는 말이다. `전문가`는 그대로다."""
        often = self._counts.get(stem, 0) >= _FAR_MORE * self._counts[word]
        return often and word[len(stem) :] in _SURE_PARTICLES

    def _split(self, word: str) -> list[str]:
        """`휴학신청기간` → `휴학신청`, `기간`. 앞쪽이 긴 것을 먼저 본다.

        둘 다 같은 말 표에 있으면 그것이 먼저다. `겨울계절학기`는 `겨울`과 `계절학기`다.
        """
        if word.isascii():
            return []
        cuts = [(word[:at], word[at:]) for at in range(len(word) - 2, 1, -1)]
        named = (c for c in cuts if all(self._lexicon.knows(part) for part in c))
        known = (c for c in cuts if all(self._knows(part) for part in c))
        return list(next(named, None) or next(known, ()))

    def _knows(self, word: str) -> bool:
        return self._lexicon.knows(word) or word in self._counts

    def _same(self, word: str, exact: bool = False) -> tuple[Term, ...]:
        """`exact`이면 줄임말도 친 글자 그대로 함께 찾는다."""
        same = self._lexicon.same_as(word)
        first, *others = dict.fromkeys((word, *same)) if exact else same
        return (Term(first, as_typed=True), *(Term(w, _SAME_WEIGHT) for w in others))
