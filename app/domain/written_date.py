"""글에 적힌 날짜를 찾는다."""

from __future__ import annotations

import re

# `12/1~15`의 15처럼 달이 없는 뒤 숫자를 날짜로 볼 수 있는 자리. `~ 3주간`, `~ 10명`은 날짜가 아니다
BARE_DAY_ENDS = (
    r"(?=[ \t]*(?:일(?!간|[ \t]*(?:이내|동안))|\.(?!\d)|[(),|\]]|까지|\n|\Z"
    r"|\d{1,2}(?::\d|[ \t]*시(?!간))))"
)


_DAY_IN_LIST = r"\d{1,2}\s*[일.]?\s*(?:\([^)\n]{1,4}\))?"
_AND = r"\s*(?:,|·|/|및|또는|혹은|와|과|&)\s*"
_MONTHS = (
    "january february march april may june july august september october november december"
).split()


def _listed_after_another(month: int, day: int, text: str) -> bool:
    """`12월 22일(화), 23일(수) 중 택 1`의 23일. 날이라는 표시가 있을 때만 앞의 달을 잇는다."""
    return bool(
        re.search(
            rf"(?<![\d.])0?{month}\s*[./월]\s*{_DAY_IN_LIST}(?:{_AND}{_DAY_IN_LIST})*?"
            rf"{_AND}0?{day}\s*(?:일(?!간|\s*(?:이내|동안|후|뒤|전|째|차))|\([월화수목금토일]\))",
            text,
        )
    )


def _month_names(month: int) -> str:
    long = _MONTHS[month - 1].capitalize()  # 조동사 `may`를 5월로 읽지 않는다
    return "|".join(form for n in (long, long[:4], long[:3]) for form in (n, n.upper()))


_ANY_MONTH = "|".join(_month_names(month) for month in range(1, 13))
_WEEKDAY = r"\s*(?:\([A-Za-z]{3,9}\))?"
_NTH = r"\d{1,2}(?:st|nd|rd|th)?"
_JOIN = r"\s*(?:-|–|~|,|&|and|to)\s*"


def in_english(month: int, day: int, text: str, year: int = 0) -> bool:
    """`Dec 4`, `December 8-11, 2026`, `February 23rd (Mon) and 24th`, `4 December`.

    `year`를 주면 원문에 적힌 해도 견준다. 새해 공지가 지난해로 잘못 적는 일은 받는다.
    기간의 끝에만 적은 해는 앞의 날에도 걸린다. `December 28 - January 5, 2027`의 앞은 2026년이다.
    """
    name = rf"(?<![A-Za-z])(?:{_month_names(month)})(?![A-Za-z])\.?"
    this = rf"0?{day}(?:st|nd|rd|th)?(?![\d:]|\s*[aApP]\.?[mM](?![A-Za-z]))"
    last = rf"(?P<last>{_ANY_MONTH})(?![A-Za-z])\.?"
    told = rf"(?:{_WEEKDAY}\s*,?\s*(?P<year>20\d\d)(?!\d))?"
    until = rf"(?:\s*(?:-|–|~|to)\s*{_NTH})?"  # `8-11 December`의 8일
    more = rf"(?:{_WEEKDAY}{_JOIN}(?:{last}\s*)?{_NTH}(?![\d:]))*"
    more_after = rf"(?:{_WEEKDAY}{_JOIN}{_NTH}\s*(?:of\s+)?{last})*"
    found = (
        *re.finditer(rf"{name}\s*(?:{_NTH}{_WEEKDAY}{_JOIN})*{this}{more}{told}", text),
        *re.finditer(rf"(?<!\d){this}{until}\s*(?:of\s+)?{name}{more_after}{told}", text),
    )

    def fits(m: re.Match[str]) -> bool:
        if not year or m["year"] is None:
            return True
        crosses = m["last"] and _month_of(m["last"]) < month
        return year - (int(m["year"]) - bool(crosses)) in (0, 1)

    return any(fits(m) for m in found)


def _month_of(name: str) -> int:
    return next(n for n, long in enumerate(_MONTHS, start=1) if long.startswith(name.lower()))


def date_appears_in_text(iso_date: str, text: str) -> bool:
    """그 날짜가 원문에 적혀 있는가."""
    try:
        year, m, d = (int(part) for part in iso_date[:10].split("-"))
    except ValueError:
        return False
    return _is_written(year, m, d, text)


def day_appears_in_text(month: int, day: int, text: str) -> bool:
    """해를 적지 않은 `12/31`이 원문에 적혀 있는가. 원문에는 어느 해로 적혀 있어도 된다."""
    return _is_written(0, month, day, text)


def _is_written(year: int, m: int, d: int, text: str) -> bool:
    if not 1 <= m <= 12:
        return False
    for found in re.finditer(
        rf"(?:(20\d{{2}})\s*[./년-]\s*)?(?<!\d)0?{m}\s*[./월-]\s*0?{d}(?!\d)", text
    ):
        # 새해 공지에 지난해를 잘못 적는 일이 흔해 한 해 뒤로 고친 것은 받는다
        if not year or found.group(1) is None or year - int(found.group(1)) in (0, 1):
            return True
    if re.search(rf"(?<!\d){year or '20[0-9][0-9]'}{m:02}{d:02}(?!\d)", text):
        return True
    if _listed_after_another(m, d, text) or in_english(m, d, text, year):
        return True
    # `3.2. ~ 15.`, `24일(목)부터 31일`처럼 뒤 날짜에 달이 없으면 앞 날짜의 달이다
    return bool(
        re.search(
            rf"(?<!\d)0?{m}\s*[./월-]\s*\d{{1,2}}(?!\d)"
            # 하이픈은 날짜 바로 뒤에서만 기간이다. `14:00-15 (강의실)`은 아니다
            rf"(?:[^~∼～\n]{{0,15}}(?:[~∼～–]|부터)|[^\d~∼～\n]{{0,8}}-)"
            rf"\s*0?{d}(?!\d|\s*(?::\d|시|[/월])){BARE_DAY_ENDS}",
            text,
        )
    )
