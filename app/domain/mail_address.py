"""공지에 적힌 메일 주소를 화면에 내보내지 않는다.

학교 홈페이지는 메일 주소를 자동으로 모으는 것을 거부한다. 저장한 원문과 읽은 답은 그대로 두고,
학생에게 보낼 때만 가린다. 메일로 내야 하는 공지는 주소가 원문에 있다고 알린다.
"""

from __future__ import annotations

import re
from typing import Any

_MAIL = r"[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}"
_ANY = re.compile(_MAIL)
_TO_SEND = re.compile(r"제출|서류|접수|발송|신청\s*방법|보내|송부|지원\s*방법")
_PHONE = re.compile(r"\d{2,4}\s*[-)]\s*\d{3,4}")
_IN_CONTACT = re.compile(rf"\s*\(\s*{_MAIL}\s*\)|\s*[,/·|]?\s*{_MAIL}")
_ONLY_A_LABEL = re.compile(r"^(?:문의(?:처)?|연락처)?\s*:?$")
_TWICE = (
    (re.compile(r"이메일\s*\(\s*이메일\s*\)"), "이메일"),
    (re.compile(r"이메일로\s+이메일\s+"), "이메일로 "),
    (re.compile(r"이메일(\s*제출)?\s*:?\s*이메일"), r"이메일\1"),
)
MASK = "[이메일]"
_LOOK = " (주소는 원문에서 확인)"
_ASK = "메일 주소는 원문에서 확인"


def hide_in_fact(text: str) -> str:
    """요약 한 줄. 전화가 있는 문의처에서는 메일만 빼고, 메일로 내는 줄에는 어디서 볼지 적는다."""
    if not _ANY.search(text):
        return text
    if _TO_SEND.search(text) or not (_PHONE.search(text) or "문의" in text):
        out = _ANY.sub("이메일", text)
        for twice, once in _TWICE:
            out = twice.sub(once, out)
        return out.rstrip() + _LOOK
    left = _IN_CONTACT.sub("", text).strip()
    if _ONLY_A_LABEL.match(left):
        return f"문의 {_ASK}"
    return left if _PHONE.search(left) else f"{left} ({_ASK})"


def hide_in_body(text: str) -> str:
    return _ANY.sub(MASK, text)


def drop_mail(text: str) -> str:
    """주소도 가린 자리도 지운다. 가린 글과 원문을 같은 글로 견줄 때 쓴다."""
    return _ANY.sub(" ", text.replace(MASK, " "))


_BODY_KEYS = frozenset({"body", "body_text", "extracted_preview"})


def without_mail(value: Any, *, body: bool = False) -> Any:
    """응답에 든 글을 모두 본다. 링크 주소는 고치면 열리지 않으니 둔다."""
    if isinstance(value, dict):
        return {k: without_mail(v, body=body or k in _BODY_KEYS) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [without_mail(v, body=body) for v in value]
    if isinstance(value, str) and "@" in value and not value.startswith(("http://", "https://")):
        return hide_in_body(value) if body else hide_in_fact(value)
    return value
