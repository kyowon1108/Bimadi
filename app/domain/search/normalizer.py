"""검색어와 공지 글을 견줄 수 있는 꼴로 다듬는다."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable

# `c#`의 `#`은 이름이다. `#공모전`과 `it#취업`의 `#`은 지운다
_KEEP = re.compile(r"[^0-9a-z가-힣ㄱ-ㅎㅏ-ㅣ/·+&#]+|(?<![a-z])#|(?<=[0-9a-z][a-z])#")
_EDGE = "/·+&"


class _Folded(dict[int, str]):
    """글자 하나를 다듬은 꼴. 처음 본 글자만 계산한다. 초성은 그대로 둔다."""

    def __missing__(self, code: int) -> str:
        c = chr(code)
        self[code] = folded = c if "ㄱ" <= c <= "ㅣ" else unicodedata.normalize("NFKC", c)
        return folded


_FOLDED = _Folded()
# `2026-2`, `26-1학기`. 학기를 줄여 적은 것이다. `2026-1-3`, `2023-1차`, `12.28 - 1.8`은 아니다
_TERM = re.compile(
    r"(?<![\d/.-])(?:20)?(2\d)(?: ?- ?([12])학기"
    r"|-([12])(?![\d/-]|\. ?\d| ?(?:[차월일호층번기회주반조시]|분기|강의실|학년(?!도))))"
)
_SENTENCE = re.compile(r"(?<=[가-힣)])[.!?]\s")
# `28년 역사`와 `20년 기념`은 햇수다
_SHORT_YEAR = re.compile(
    r"(?<!\d)(2\d)(?=학년도|년도|년(?![가-힣]| ?(?:연속|역사|전통|이상|기념|동안|만에)))"
)
# 찾는 말에 적은 연도. `26년`도 `26학년도`도 제목의 `2026학년도`를 부르는 말이다
_YEAR = re.compile(r"(20(2\d)(?:년도?|학년도)?)(?:에|에는|의|부터|까지)?")
_FULL_YEAR = re.compile(r"20(2\d)")
# 무엇을 찾는지가 아니라 어떻게 묻는지를 나타내는 말
_ASKING = re.compile(
    r"(?:언제|어디|어떻게|어케|어떡|얼마|무엇|뭐|몇|누가|누구|왜|가능|되나|돼|됨|되는|되|있음|있나|있어"
    r"|하는|해야|하면|하려면|알려|싶|주는|주나)[가-힣]*|(?:해|함|할)(?:요|도|야|서|지|까)?|좀|관련|대해|공지"
    r"|(?:거|것)[은는이가을를도에]?"
)
# 긴 것부터 떼어 본다
_PARTICLES = tuple(
    sorted(
        "은 는 이 가 을 를 에 의 도 만 로 와 과 랑 에서 까지 부터 으로 이랑 에는 하고 하는 하려면 "
        "할 한 해 해요 해서 해도 함 이나 이란 인가 인데 입니다 이야 이요 요 야".split(),
        key=len,
        reverse=True,
    )
)
MAX_WORDS = 6


def _trimmed(word: str) -> str:
    """앞뒤의 부호를 뗀다. `c++`과 `a+`의 끝은 이름이다."""
    if word[0] not in _EDGE and word[-1] not in _EDGE:
        return word
    bare = word.strip(_EDGE)
    named = word.lstrip(_EDGE).rstrip("/·&")
    return named if bare.isalpha() and bare.isascii() else bare


def _term_in_full(found: re.Match[str]) -> str:
    return f" 20{found[1]} {found[2] or found[3]}학기 "


def year_in(word: str) -> tuple[str, str] | None:
    """`2026학년도에` → `(2026, 2026학년도)`. 연도가 아니면 없다."""
    year = _YEAR.fullmatch(word)
    return (f"20{year[2]}", year[1]) if year else None


def raw_spellings(word: str, words: Iterable[str]) -> tuple[str, ...]:
    """다듬지 않은 제목에서 `2026`과 `1학기`를 줄여 적은 꼴. `26년`, `26-1`, `2026-1`."""
    if year := _FULL_YEAR.fullmatch(word):
        return tuple(f"{year[1]}{tail}" for tail in ("년", "학년도", "-1", "-2"))
    if word in {"1학기", "2학기"}:
        years = [y[1] for w in words if (y := _FULL_YEAR.fullmatch(w))]
        return tuple(f"{head}{y}-{word[0]}" for y in years for head in ("20", ""))
    return ()


class Normalizer:
    def text(self, raw: str) -> str:
        """전각, 한자 괄호, 문장 부호를 없애고 낱말 사이를 한 칸으로 맞춘다."""
        plain = unicodedata.normalize("NFC", raw or "").translate(_FOLDED).lower()
        if "2" in plain:  # 줄여 적은 연도와 학기는 2로 시작한다
            plain = _SHORT_YEAR.sub(r"20\1", _TERM.sub(_term_in_full, plain))
        words = (_trimmed(w) for w in _KEEP.sub(" ", plain).split())
        return " ".join(w for w in words if w)

    def passage(self, raw: str) -> str:
        """긴 글. 문장 사이에 금을 두어 `지원한다. 전공은`이 `다전공`으로 이어지지 않게 한다."""
        return " | ".join(filter(None, map(self.text, _SENTENCE.split(raw or ""))))

    def words(self, query: str) -> list[str]:
        """묻는 말을 뺀 낱말. 묻는 말뿐이면 그대로 둔다."""
        found = self.text(query).split()
        about = [w for w in found if not _ASKING.fullmatch(w)]
        return list(dict.fromkeys(about or found))[:MAX_WORDS]

    def stem(self, word: str, known: Callable[[str], bool]) -> str:
        """조사를 뗀다. 떼고 남은 말이 아는 말일 때만 뗀다. `제주도`는 그대로다."""
        for tail in _PARTICLES:
            rest = word[: -len(tail)]
            if word.endswith(tail) and len(rest) >= 2 and known(rest):
                return rest
        return word
