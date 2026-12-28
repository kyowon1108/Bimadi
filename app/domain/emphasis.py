"""답에서 눈에 먼저 들어와야 할 값을 고른다: 기한, 금액, 횟수, 점수, 안 되는 것.

원문 글자는 바꾸지 않고 굵게 보일 곳만 나눈다. 법 조항 번호, 전화번호, 학년도는 고르지 않는다.
"""

from __future__ import annotations

import re

_NUM = r"\d+(?:,\d{3})*(?:\.\d+)?"
_LONGEST = 5000  # 이보다 긴 글은 답이 아니다. 숫자만 길게 이어지면 느려진다
_DAY = r"(?:\s*\([월화수목금토일]\))?"
_DATE = (
    rf"(?:\d{{4}}년\s*)?\d{{1,2}}월\s*\d{{1,2}}일{_DAY}|\d{{4}}\.\s*\d{{1,2}}\.\s*\d{{1,2}}\.?{_DAY}"
    rf"(?:\s*[~∼]\s*\d{{1,2}}\.\s*\d{{1,2}}(?!\d)\.?{_DAY})?"
    rf"|\d{{1,2}}(?:\s*[~∼-]\s*\d{{1,2}})?월(?:\s*(?:초|중순|말))?"
)
_TIME = r"\d{1,2}:\d{2}|(?:오전|오후)?\s*\d{1,2}시(?:\s*\d{1,2}분)?(?!간)"
_UNIT = (
    r"(?:여)?(?:만\s*)?원|학점|개\s*학기|학기|회|번|과목|개월|년(?!도|제)|주(?!년|전공|관|간\s*학습)|일|시간|분(?!의)"
    r"|점|명|통|%|퍼센트|배|구간|분위|개(?!년)"
)
_AMOUNT = rf"{_NUM}(?:만\s+{_NUM})?(?:\s*[~∼-]\s*{_NUM})?\s*(?:{_UNIT})|{_NUM}/{_NUM}"
_LIMIT = r"(?:\s*(?:이상|이하|이내|미만|초과|까지|이전|부터))?"
_GRADE = r"(?:[A-D](?:\+|0)?|\d\.\d{1,2})\s*(?:이상|이하|미만)"
_WORD = (
    r"(?:전액|무료|면제|금지|불가능?(?![피결분사]))"
    r"(?!\s?[가-힣]{0,6}\s?(?:아니|아닙|아닌|아님|않))"
)
_CANNOT = (
    r"(?<![가-힣])(?!확인|확신|단정|보장)[가-힣]+"
    r"(?:할|받을|될|들을|쓸|낼)\s수\s없(?:습니다|음|으며|고|다)"
)
_KEY = re.compile(
    rf"(?<![\w.,/-])(?:최대\s*|최소\s*|총\s*|통산\s*|매월\s*|만\s*)?"
    rf"(?:{_DATE}|{_TIME}|{_AMOUNT}|{_GRADE}){_LIMIT}(?![\d])"
    rf"|(?<![가-힣])(?:{_WORD})(?![A-Za-z])|{_CANNOT}"
)
# 값처럼 보이지만 값이 아닌 것
_SKIP = re.compile(
    r"제\s*\d+\s*(?:조|항|호|장|절|편)(?:의\s*\d+)?|\d{4}\s*학년도(?:\s*\d\s*학기)?|\d{2,4}-\d{3,4}(?:-\d{4})?(?:~\d+)?"
    r"|https?://\S+|\d+학번|\[[^\]]*\]|「[^」]*」|\d+호|개정"
    r"|\d{4}[년.\d월일\s]*(?:개정|시행|기준|자\s|게시|확인)|\d{4}년(?!\s*\d)|\d{3,}번|\d번(?!까지)"
    r"|(?<!통산 )(?<!최대 )(?<!\d)[12]학기(?!\s*(?:이상|이하|이내|까지|연속|미만))"
)
_JOIN = re.compile(r"[\s~∼·]*")
_SENTENCE = re.compile(r"(?<=[다요오음함됨])\.\s+(?=\S)")


def mark(text: str, shown: set[str] | None = None) -> list[list[str | bool]]:
    """`[[글자, 굵게], …]`. 이어 붙이면 원문과 같다. `shown`에 이미 있는 값은 굵게 하지 않는다."""
    if len(text) > _LONGEST:
        return [[text, False]]
    skipped = [m.span() for m in _SKIP.finditer(text)]
    spans: list[list[int]] = []
    for m in _KEY.finditer(text):
        start, end = m.span()
        if any(a < end and start < b for a, b in skipped):
            continue
        if spans and _JOIN.fullmatch(text, spans[-1][1], start):
            spans[-1][1] = end
        else:
            spans.append([start, end])
    if shown is not None:
        # 앞 문장에서 굵었던 값만 뺀다. 금액은 같은 숫자라도 다른 것의 값일 때가 많아 늘 굵다
        values = ["".join(text[start:end].split()) for start, end in spans]
        spans = [x for x, v in zip(spans, values, strict=True) if v not in shown or "원" in v]
        shown.update(values)
    out: list[list[str | bool]] = []
    at = 0
    for start, end in spans:
        if at < start:
            out.append([text[at:start], False])
        out.append([text[start:end], True])
        at = end
    if at < len(text):
        out.append([text[at:], False])
    return out


def sentences(text: str) -> list[str]:
    """긴 글을 문장마다 나눈다. 마침표는 앞 문장에 남긴다."""
    out, at = [], 0
    for m in _SENTENCE.finditer(text):
        out.append(text[at : m.start() + 1])
        at = m.end()
    return [x for x in (*out, text[at:].strip()) if x]
