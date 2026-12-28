"""읽은 답의 가운뎃점을 화면에 내보내지 않는다.

사용자가 가운뎃점은 기계가 쓴 글처럼 보인다고 했다. 저장한 답은 그대로 두고 보낼 때만 바꾼다.
제목과 본문, 근거 문장, 마감 이름처럼 학교가 쓴 글은 고치지 않는다.
"""

from __future__ import annotations

import re
from typing import Any

# 이름에 든 것은 그대로 둔다
_NAMES = re.compile(
    r"화도·동해|경찰학·범죄학|에너지·환경지속가능성|AI·데이터기반|정보제어·지능시스템|인권·성평등상담실"
)
_SOLID = (  # 한 낱말로 쓰는 것
    (re.compile(r"신·편·재입학"), "신입, 편입, 재입학"),
    (re.compile(r"신·편입"), "신입, 편입"),
    (re.compile(r"(교내|국내)·외"), r"\1외"),
)
# `학·석사`, `상·벌점`처럼 붙여 쓰는 것
_PAIR = re.compile(r"(?<![가-힣])(학|석|상|예|주|선|개|입)·(석|박|벌|결|야|후|보|퇴|하)(?=[가-힣])")
_DOT = re.compile(r"\s*·\s*")
_READ = frozenset(
    {
        "summary",
        "summary_text",
        "eligibility_text",
        "benefit_text",
        "last_benefit_text",
        "apply_method",
        "exceptions",
        "duties",
        "text",
        "value",
    }
)
_SCHOOL = frozenset({"body", "body_text", "attachments"})


def undot(text: str) -> str:
    if "·" not in text:
        return text
    names: list[str] = []

    def keep(found: re.Match[str]) -> str:
        names.append(found[0])
        return "\0"

    out = _NAMES.sub(keep, text)
    for solid, once in _SOLID:
        out = solid.sub(once, out)
    out = _DOT.sub(", ", _PAIR.sub(r"\1\2", out))
    return re.sub("\0", lambda _: names.pop(0), out)


def without_dots(value: Any, *, read: bool = False) -> Any:
    """응답에서 AI가 적은 칸만 바꾼다."""
    if isinstance(value, dict):
        return {
            k: v if k in _SCHOOL else without_dots(v, read=k in _READ) for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [without_dots(v, read=read) for v in value]
    return undot(value) if read and isinstance(value, str) else value
