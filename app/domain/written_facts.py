"""사람에게 보일 짧은 글에 든 날짜와 전화번호가 원문에도 적혀 있는가."""

from __future__ import annotations

import re

from app.domain.written_date import day_appears_in_text

_KOREAN = re.compile(r"(?<!\d)(\d{1,2})월\s*(\d{1,2})일?(?:\s*[~∼～–-]\s*(\d{1,2})일)?(?!\d)")
_SHORT = re.compile(
    r"(?<![\d.])(?:(?:20)?\d{2}\s*[./]\s*)?(\d{1,2})\s*[./]\s*(\d{1,2})"
    r"(?!\d|\s*(?:%|일|점|배|학점|시간|개월|만|억))"  # `휴가 8.5일`은 8월 5일이 아니다
)
_PHONE = re.compile(r"(?<!\d)(?:0\d{1,2}[)\s.-]*)?\d{3,4}[\s.-]\d{4}(?!\d)")
_DIGITS = re.compile(r"\D")


def unwritten_facts(text: str, source: str) -> list[str]:
    """`text`에는 있고 `source`에는 없는 날짜와 전화번호. 적힌 글자 그대로 준다."""
    missing = []
    for found in _KOREAN.finditer(text):
        month, *days = (int(n) for n in found.groups() if n)
        if not all(day_appears_in_text(month, day, source) for day in days):
            missing.append(found.group())
    for found in _SHORT.finditer(text):
        month, day = int(found[1]), int(found[2])
        # `평점 4.5`나 `1/2`처럼 날짜가 아닌 수도 원문에 그대로 있으면 된다
        if 1 <= month <= 12 and 1 <= day <= 31 and found.group() not in source:
            if not day_appears_in_text(month, day, source):
                missing.append(found.group())
    known = [_DIGITS.sub("", found.group()) for found in _PHONE.finditer(source)]
    for found in _PHONE.finditer(text):
        number = _DIGITS.sub("", found.group())
        # 지역 번호는 한쪽에만 적혀 있기도 하다
        if not any(k.endswith(number) or number.endswith(k) for k in known):
            missing.append(found.group())
    return missing
