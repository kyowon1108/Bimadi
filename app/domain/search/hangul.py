"""한글 낱자 다루기. 자모로 풀기, 초성, 영문 자판으로 잘못 친 말."""

from __future__ import annotations

_LEADS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_VOWELS = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_TAILS = ("", *"ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ")
# 두 번 눌러 만드는 낱자
_PAIRS = dict(
    zip(
        "ㅘㅙㅚㅝㅞㅟㅢㄳㄵㄶㄺㄻㄼㄽㄾㄿㅀㅄ",
        "ㅗㅏ ㅗㅐ ㅗㅣ ㅜㅓ ㅜㅔ ㅜㅣ ㅡㅣ ㄱㅅ ㄴㅈ "
        "ㄴㅎ ㄹㄱ ㄹㅁ ㄹㅂ ㄹㅅ ㄹㅌ ㄹㅍ ㄹㅎ ㅂㅅ".split(),
        strict=True,
    )
)
_JOIN = {pair: whole for whole, pair in _PAIRS.items()}
_KEYS = dict(
    zip(
        "qwertyuiopasdfghjklzxcvbnm" + "QWERTOP",
        "ㅂㅈㄷㄱㅅㅛㅕㅑㅐㅔㅁㄴㅇㄹㅎㅗㅓㅏㅣㅋㅌㅊㅍㅠㅜㅡ" + "ㅃㅉㄸㄲㅆㅒㅖ",
        strict=True,
    )
)


def is_syllable(ch: str) -> bool:
    return "가" <= ch <= "힣"


class _Jamo(dict[int, str]):
    """글자 하나를 푼 것. 처음 본 글자만 계산한다."""

    def __missing__(self, code: int) -> str:
        parts = chr(code)
        if is_syllable(parts):
            at = code - 0xAC00
            parts = _LEADS[at // 588] + _VOWELS[at % 588 // 28] + _TAILS[at % 28]
        self[code] = keys = "".join(_PAIRS.get(p, p) for p in parts)
        return keys


_JAMO = _Jamo()


def jamo(text: str) -> str:
    """`장학` → `ㅈㅏㅇㅎㅏㄱ`. 겹낱자도 누른 순서대로 푼다. 한글이 아니면 그대로 둔다."""
    return text.translate(_JAMO)


def initials(text: str) -> str:
    """`장학금` → `ㅈㅎㄱ`."""
    return "".join(_LEADS[(ord(ch) - 0xAC00) // 588] if is_syllable(ch) else ch for ch in text)


def is_initials(text: str) -> bool:
    return len(text) >= 2 and all(ch in _LEADS for ch in text)


def compose(keys: str) -> str:
    """누른 순서의 낱자를 글자로 잇는다. `ㅈㅏㅇㅎㅏㄱ` → `장학`."""
    out: list[str] = []
    lead = vowel = tail = ""

    def flush() -> None:
        nonlocal lead, vowel, tail
        if lead and vowel:
            code = _LEADS.index(lead) * 588 + _VOWELS.index(vowel) * 28 + _TAILS.index(tail)
            out.append(chr(0xAC00 + code))
        else:
            out.append(lead + vowel + tail)
        lead = vowel = tail = ""

    for ch in keys:
        if ch in _VOWELS:
            if tail:  # 받침으로 붙였던 것이 다음 글자의 첫소리다
                split = _PAIRS.get(tail, tail)
                tail, moved = split[:-1], split[-1]
                flush()
                lead, vowel = moved, ch
            elif vowel and vowel + ch in _JOIN:
                vowel = _JOIN[vowel + ch]
            else:
                if vowel:
                    flush()
                vowel = ch
        elif ch in _LEADS:
            if lead and vowel and not tail and ch in _TAILS:
                tail = ch
            elif tail and tail + ch in _JOIN:
                tail = _JOIN[tail + ch]
            else:
                if lead or vowel:
                    flush()
                lead = ch
        else:
            flush()
            out.append(ch)
    flush()
    return "".join(out)


def from_keyboard(text: str) -> str:
    """한영 전환을 잊고 친 말. `wkdgkrrma` → `장학금`. 온전한 글자가 안 되면 빈 글자."""
    if not text.isascii() or not text.isalpha():
        return ""
    keys = "".join(_KEYS.get(ch) or _KEYS.get(ch.lower(), "") for ch in text)
    word = compose(keys)
    return word if len(word) >= 2 and all(is_syllable(ch) for ch in word) else ""


def distance(a: str, b: str, limit: int) -> int:
    """두 낱자열의 거리. 이웃한 두 낱자가 뒤바뀐 것도 한 번이다. 넘으면 `limit + 1`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    before: list[int] = []
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        now = [i] + [0] * len(b)
        for j, y in enumerate(b, 1):
            now[j] = min(row[j] + 1, now[j - 1] + 1, row[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                now[j] = min(now[j], before[j - 2] + 1)
        if min(now) > limit:
            return limit + 1
        before, row = row, now
    return min(row[-1], limit + 1)
