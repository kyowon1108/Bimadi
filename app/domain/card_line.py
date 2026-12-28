"""카드 제목 아래 한 줄. 제목과 마감에 없는 말을 새로 알려 주는 문장을 고르고, 없으면 비운다."""

from __future__ import annotations

import re

_NOT_TEXT = re.compile(r"[^0-9a-z가-힣]")
_SENTENCE = re.compile(r"(?<=[다요함음임됨])[.!]\s+|[\n\r]+|(?<=[가-힣)][.!?])\s+")
_GREETING = re.compile(
    r"^(?:안녕하|.{0,20}(?:팀|센터|처|원|부|과|단)입니다[.!]?$|학생\s*여러분|수신|붙임|첨부|※|http)"
)
_BULLET = re.compile(
    r"^\s*(?:[-–·•*○●□■◆▶▷★☆.]+\s*|[ㅇo]\s+|(?:\d{1,2}|[가나다라마바사아자차카타파하])[.)](?!\d)\s*)"
)
_WORD = re.compile(r"[0-9a-z]+|[가-힣]{2,}")
_DEADLINE = re.compile(r"마감|까지|기한|기간은")
_ENDED = re.compile(r"(?:[다요함음임됨중]|모집|안내|신청)[.!)\]]*$")
_REPEATED = re.compile(r"^문의|^(?:[\d,]+\s*만\s*원 · )?신청(?:기간|마감) [\d-]+ 마감")
_CUT_AT = 98  # 예전 요약은 100자에서 문장과 상관없이 잘렸다
_SHORTEST = 12
_LONGEST = 90
_MOSTLY = 0.5  # 낱말이 이만큼 제목에 있으면 제목을 풀어 쓴 문장으로 본다


def _tight(text: str) -> str:
    return _NOT_TEXT.sub("", text.lower())


def _repeats(text: str, title: str) -> bool:
    """제목을 되풀이할 뿐인가. 덧붙인 말이 조금이라도 있으면 되풀이가 아니다."""
    line, name = _tight(text), _tight(title)
    return not line or line in name or (name in line and len(line) - len(name) < 6)


def _known(sentence: str, title: str) -> float:
    """문장의 낱말 가운데 제목에 이미 있는 몫. 조사는 앞 두 글자만 보고 넘긴다."""
    words = _WORD.findall(sentence.lower())
    name = _tight(title)
    return sum(word[:2] in name for word in words) / len(words) if words else 1.0


def _newest(sentences: list[str], title: str) -> str:
    """제목을 풀어 쓴 문장, 마감만 적은 문장, 잘린 문장은 뒤로 미룬다. 같으면 앞에 나온 문장."""
    return min(
        sentences,
        key=lambda line: (
            (_known(line, title) >= _MOSTLY)
            + bool(_DEADLINE.search(line))
            + 0.5 * line.endswith("…")
        ),
    )


def _told(summary: str) -> list[str]:
    """요약의 문장들. 저장할 때 중간에서 잘린 끝 문장에는 …를 붙인다."""
    if summary.rstrip().endswith(("...", "…")):  # 규칙 분석이 본문 앞을 그대로 떼어 온 것
        return []
    told = [s.strip() for s in _SENTENCE.split(summary) if len(s.strip()) >= _SHORTEST]
    if told and len(summary) >= _CUT_AT and not _ENDED.search(told[-1]):
        told[-1] = told[-1].rstrip(" .,") + "…"
    return told


def _worth(line: str, title: str) -> bool:
    return not (_REPEATED.search(line) or _GREETING.search(line) or _repeats(line, title))


def card_line(title: str, summary: str, body: str) -> str:
    told = [line for line in _told(summary) if _worth(line, title)]
    if told:
        return _newest(told, title).rstrip(".")
    for raw in _SENTENCE.split(body):
        line = " ".join(_BULLET.sub("", raw).split())
        if len(line) >= _SHORTEST and _worth(line, title):
            return line if len(line) <= _LONGEST else line[:_LONGEST].rstrip() + "…"
    return ""


def cut_at_sentence(text: str, limit: int) -> str:
    """길면 한도 안에서 끝난 마지막 문장까지만 남긴다. 끝난 문장이 없으면 …로 자른다."""
    text = text.strip()
    if len(text) <= limit:
        return text
    ends = [found.start() for found in _SENTENCE.finditer(text) if found.start() <= limit]
    return text[: ends[-1]].strip().rstrip(".") + "." if ends else text[: limit - 1].rstrip() + "…"
