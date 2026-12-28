"""한 공지에서 갈래마다 다른 금액을 한 줄로 줄인다."""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.domain.eligibility import Program

_AMOUNT = re.compile(r"([^\d]*)(\d[\d,.]*)(.*)")
_SCHOOL_CHILDREN = re.compile(r"(?:초등|중|고등?|중고등)학?생|고교생")


def amount_for_all(headline: str, programs: Iterable[Program]) -> str:
    """갈래마다 금액이 다르면 `350만~500만원`처럼 범위로 쓴다. 앞말이나 단위가 다르면 그대로 둔다.

    고등학생이 받는 금액은 대학생이 볼 범위에 넣지 않는다.
    """
    if not headline or headline.startswith("최대"):
        return headline
    amounts = [
        p.benefit_text for p in programs if p.benefit_text and not _SCHOOL_CHILDREN.search(p.name)
    ]
    parts = [_AMOUNT.fullmatch(text) for text in amounts]
    if "(" in headline or headline not in amounts or len(set(amounts)) < 2 or not all(parts):
        return headline
    found = [m.groups() for m in parts if m]
    before = {re.sub(r"\s*최대\s*", " ", b).strip() for b, _, _ in found}
    units = {unit for _, _, unit in found}
    if len(before) > 1 or len(units) > 1:
        return headline
    numbers = sorted((number for _, number, _ in found), key=lambda n: float(n.replace(",", "")))
    unit = units.pop()
    scale = unit[0] if unit[:1] in ("만", "천", "억") else ""
    return f"{before.pop()} {numbers[0]}{scale}~{numbers[-1]}{unit}".strip()


def amounts_that_differ(programs: Iterable[Program]) -> dict[str, str]:
    """갈래 이름 옆에 적을 금액. 모두 같은 부분은 맨 위에 이미 있어 뺀다."""
    split = {p.name: [part.strip() for part in p.benefit_text.split(" + ")] for p in programs}
    paid = [parts for parts in split.values() if parts != [""]]
    shared = set.intersection(*(set(parts) for parts in paid)) if len(paid) > 1 else set()
    return {
        name: " + ".join(part for part in parts if part not in shared and part != name)
        for name, parts in split.items()
    }
