"""원문에는 있는데 답이 말하지 않은 줄을 찾는다. AI를 부르지 않는 순수 함수다.

두 가지로 찾는다. 이메일, 호실, 서류 이름처럼 중요한 말이 답에 없거나, 어떤 근거 문장도
가리키지 않는 줄이다. 짚은 줄의 절반쯤은 이미 담긴 뜻이라 그대로 믿지 않고 AI에게 다시 묻는다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

LIMIT = 30
LONG_LINE = 260  # 첨부는 한 줄로 이어져 나온다. 이보다 길면 글머리표와 문장 끝에서 나눈다
TEXT_LIMIT = 400

_SPACE = re.compile(r"\s+")
_JUNK = re.compile(r"[^0-9A-Za-z가-힣@.]")
_BREAK = re.compile(
    r"(?<=[.다요함음됨임])\s+(?=[가-힣0-9(※○•\-])|(?=[※○◦•▶◾■□❍◇◆])|(?<=\s)(?=[①-⑳])"
)
_SKIP = re.compile(
    r"개인정보|저작권|초상권|^\s*(?:번호|게시판|작성일|올린 곳)\s*:|문의\s*사항은|많은\s*관심"
)
_SIGNAL = re.compile(
    r"\d|제출|서류|제외|불가|필수|반드시|제한|선발|심사|추첨|취소|반환|장소|방문|접수|신청|납부"
    r"|부담|가능|한함|까지"
)
_PAPER = (
    "증명서|신청서|지원서|동의서|확인서|계획서|추천서|소견서|진단서|통지서|이력서|소개서|서약서"
    "|보고서|초본|등본|사본|포트폴리오|취소원"
)
# (이름, 무게, 찾는 말). 자리가 모자라면 무게가 큰 줄부터 묻는다
_SIGNS = (
    ("mail", 3, re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("room", 3, re.compile(r"[가-힣A-Za-z0-9]{0,8}\s?[A-Z]?-?\d{2,4}\s?호(?![점선차])")),
    ("paper", 3, re.compile(rf"[가-힣]{{0,8}}(?:{_PAPER})")),
    ("choose", 3, re.compile(r"추첨|선착순|면접|발표\s?심사|서류\s?심사|심의|인터뷰|실기")),
    (
        "lose",
        3,
        re.compile(r"취소|반환|환수|무효|탈락|제적|불합격|제한|불가|제외|불인정|결석"),
    ),
    ("must", 2, re.compile(r"필수|반드시|한하여|에\s?한함|이내|이상|미만|이하|초과")),
    ("money", 2, re.compile(r"\d[\d,.]*\s?(?:만\s?|천\s?)?원|\d+\s?%")),
    ("amount", 2, re.compile(r"\d[\d.]*\s?(?:학점|점|명|시간|개월|회|팀|세|학기|학년|년)")),
    # `2027. 1. 15.`을 `27. 1`로 끊지 않는다
    (
        "date",
        2,
        re.compile(
            r"(?:(?<![\d.])|(?<=20\d\d\.))(?:1[0-2]|0?[1-9])"
            r"\s?[./월]\s?(?:3[01]|[12]\d|0?[1-9])(?!\d)"
        ),
    ),
    ("ask", 1, re.compile(r"0\d{1,2}[-)]\s?\d{3,4}-?\d{0,4}")),
)


# 빠지면 학생이 신청하지 못하거나 손해 보는 것. 이것이 없으면 다시 묻지 않는다
_VITAL = {"mail", "room", "paper", "choose", "lose"}


@dataclass(frozen=True, slots=True)
class UnsaidLine:
    """답에 나오지 않는 줄. words는 답에 없는 중요한 말이고, 비어 있으면 줄 전체가 쓰이지 않았다."""

    line: int
    text: str
    words: tuple[str, ...]
    weight: int
    is_vital: bool = False


def unsaid_lines(
    source: str, shown: Iterable[str], quotes: Iterable[str], limit: int = LIMIT
) -> list[UnsaidLine]:
    """`shown`은 학생에게 보이는 말(text, 날짜, 금액, 방법, 요약)이고 `quotes`는 근거 문장이다.

    shown에 근거 문장을 섞으면 안 된다. 근거에만 있고 보이지 않는 호실이나 숫자를 놓친다.
    """
    answer = _Answer(shown, quotes)
    found: dict[str, UnsaidLine] = {}
    for number, line in enumerate(_split(source)):
        key = _squash(line)
        if _SKIP.search(line) or key in found:
            continue
        words, weight, is_vital = answer.missing_words(line)
        if not words and answer.never_used(line, key):
            weight = 1
        if weight:
            found[key] = UnsaidLine(number, line[:TEXT_LIMIT], words, weight, is_vital)
    heaviest = sorted(found.values(), key=lambda u: -u.weight)[:limit]
    return sorted(heaviest, key=lambda u: u.line)


class _Answer:
    def __init__(self, shown: Iterable[str], quotes: Iterable[str]) -> None:
        raw = " ".join(text for text in shown if text)
        self._said = _squash(raw)
        self._tight = re.sub(r"\s", "", raw)
        self._numbers = set(re.findall(r"\d+(?:\.\d+)?", raw.replace(",", "")))
        self._used = [_squash(q) for q in quotes if q]
        self._pool = "|".join(self._used)
        self._around = _grams("".join(self._used)) | _grams(self._said)

    def missing_words(self, line: str) -> tuple[tuple[str, ...], int, bool]:
        """(답에 없는 말, 무게, 빠지면 안 되는 말이 있는가)."""
        words: list[str] = []
        weight, is_vital = 0, False
        for name, heavy, sign in _SIGNS:
            for match in sign.finditer(line):
                word = match.group().strip()
                if not self._says(name, word):
                    words.append(word)
                    weight += heavy
                    is_vital = is_vital or name in _VITAL
        return tuple(dict.fromkeys(words)), weight, is_vital

    def never_used(self, line: str, key: str) -> bool:
        if len(key) < 8 or not _SIGNAL.search(line) or key in self._pool:
            return False
        if any(len(q) >= 0.5 * len(key) and q in key for q in self._used):
            return False
        grams = _grams(key)
        return bool(grams) and len(grams & self._around) / len(grams) < 0.5

    def _says(self, name: str, word: str) -> bool:
        key = _squash(word)
        if len(key) < 2 or key in self._said:
            return True
        if name == "date":
            month, day = (int(n) for n in re.findall(r"\d+", word)[:2])
            same = rf"(?<!\d)0?{month}(?:[./-]|월)0?{day}(?!\d)|-{month:02d}-{day:02d}"
            in_numbers = re.sub(r"\s", "", word) in self._numbers  # `평점 3.5`
            return in_numbers or re.search(same, self._tight) is not None
        if name in {"money", "amount"}:
            value = re.search(r"\d[\d,.]*", word).group().replace(",", "").rstrip(".")
            in_man = value.isdigit() and int(value) and int(value) % 10_000 == 0
            return value in self._numbers or bool(
                in_man and str(int(value) // 10_000) in self._numbers
            )
        if name == "paper":  # `재학증명서 1부`와 `재학 증명서`는 같은 말이다
            return any(key[-n:] in self._said for n in range(min(len(key), 6), 3, -1))
        if name == "room":
            return re.sub(r"\D", "", word) in self._numbers
        return False


def _split(source: str) -> Sequence[str]:
    lines: list[str] = []
    for raw in source.splitlines():
        line = _SPACE.sub(" ", raw).strip()
        if len(line) > LONG_LINE:
            lines += [part.strip() for part in _BREAK.split(line) if part and part.strip()]
        elif line:
            lines.append(line)
    return lines


def _squash(text: str) -> str:
    return _JUNK.sub("", text).rstrip(".").lower()


def _grams(text: str) -> set[str]:
    return {text[i : i + 3] for i in range(len(text) - 2)}
