"""AI가 옮긴 말의 숫자가 근거로 든 줄의 숫자와 같은지 견준다.

`수강료 20만원`을 `30만원`으로 옮긴 것이 다른 줄의 `장학금 30만원` 덕에 통과하지 않게 한다.
인용에 같은 단위가 없으면 견줄 것이 없으므로 막지 않는다.
"""

from __future__ import annotations

import re

from app.domain.written_date import day_appears_in_text

_NUMBER = r"\d+(?:\.\d+)?"
_SCALES = {
    "억": 10**8,
    "천만": 10**7,
    "백만": 10**6,
    "십만": 10**5,
    "만": 10**4,
    "천": 10**3,
    "백": 100,
}
_SCALE = "|".join(_SCALES)  # `천만`을 `천`보다 먼저 찾는다
_UNIT = rf"(?:{_SCALE})?원|점|학점|%|세|회|구간|등급|명|개월|시간|과목|시"
_COUNTED = re.compile(rf"({_NUMBER})({_UNIT})")
# `50,000원`, `5만원`, `1억 5천만원`을 한 금액으로 본다
_MONEY = re.compile(rf"(?<![\d.])(?=\d)(?:{_NUMBER}(?:{_SCALE}))*(?:{_NUMBER})?원")
_MONEY_PART = re.compile(rf"({_NUMBER})({_SCALE})?")
_MONEY_GAP = re.compile(rf"(?<=\d[억만천])\s+(?=\d+(?:{_SCALE})?\s*원)")
# `2~4명`, `1, 2회`, `100만~600만원`의 앞 숫자에도 단위가 있는 것으로 본다
_SHARED = re.compile(rf"({_NUMBER})({_SCALE})?[~∼～\-·,/](?={_NUMBER}({_UNIT}))")
_CLOCK = re.compile(r"(?<!\d)(\d{1,2})(?::(\d\d)|시(?!간)(?:\s*(\d{1,2})분)?)")
_YEAR = re.compile(r"(?:20\d\d|['’‘]\d\d)\s*[.년]")
_DAY = re.compile(
    r"(?<![\d.])(?<!평점\s)(1[0-2]|0?[1-9])\s*(?:월|/|\.)\s*(3[01]|[12]\d|0?[1-9])"
    r"(?=\s*(?:일|\.|까지|부터|\([월화수목금토일]))"
)


_SPELLED = {
    word: str(n)
    for n, word in enumerate("한 두 세 네 다섯 여섯 일곱 여덟 아홉 열".split(), start=1)
}
_SPELLED_COUNT = re.compile(
    rf"(?<![가-힣])({'|'.join(_SPELLED)})\s*(과목|명|가지|차례|번|개|곳|팀|편|학기|시간)"
)
_HALF_OR_CLOCK = re.compile(
    r"(?P<half>오전|아침|새벽|오후|저녁|밤|(?<![A-Za-z])[aApP]\.?[mM](?![A-Za-z]))"
    r"|(?<!\d)(?P<hour>\d{1,2})(?::(?P<minute>\d\d)|시(?!간)(?:\s*(?P<minutes>\d{1,2})분)?)"
)
_RANGE = re.compile(r"\s*(?:-|–|~|to)\s*")
# `9시 반`. `3시 반드시`, `2시 반별 모임`의 반은 30분이 아니다
_HALF_PAST = re.compile(
    r"(?<!\d)(\d{1,2})\s*시\s*반(?=까지|부터|에|이|경|쯤|정도|으로|시작|입실|집합|출발|[^가-힣]|$)"
)
_LATE = frozenset({"오후", "저녁", "밤", "pm"})
_PHONE = re.compile(r"(?<!\d)0\d{1,2}[-)]\s*\d{3,4}-\d{4}(?:\s*[,~/]\s*\d{3,4}(?!\d))*")
_QUANTITY = re.compile(r"(?<![\d.,-])(\d[\d,]*)\s*(?:명|원|만원|점|학점|개|회|팀|시간|과목)")


def with_digits(quote: str) -> str:
    """`다섯 과목`을 `5과목`으로, `9시 반`을 `9시 30분`으로 적는다."""
    quote = _HALF_PAST.sub(r"\1시 30분", quote)
    return _SPELLED_COUNT.sub(lambda m: _SPELLED[m[1]] + m[2], quote)


def _late_clocks(quote: str) -> set[tuple[int, int]]:
    """오후라고 적힌 시각만 24시로. `오전 9:30 출석, 오후 2시 귀가`의 9:30은 넣지 않는다."""
    found: set[tuple[int, int]] = set()
    half, waiting, end = "", [], 0
    for m in _HALF_OR_CLOCK.finditer(quote):
        if said := (m["half"] or "").lower().replace(".", ""):
            if said in {"am", "pm"}:  # 영어는 시각 뒤에 적는다
                found.update(waiting if said == "pm" else ())
                half = ""
            else:
                half = said
            waiting = []
            continue
        hour, minute = int(m["hour"]), int(m["minute"] or m["minutes"] or 0)
        if hour < 12 and half in _LATE:
            found.add((hour + 12, minute))
        elif hour < 12 and not half:
            # `1:00-3:00 PM`의 앞 시각만 함께 오후다. 떨어져 있는 시각은 아니다
            if not _RANGE.fullmatch(quote[end : m.start()]):
                waiting = []
            waiting.append((hour + 12, minute))
        end = m.end()
    return found


def as_written_in(quote: str, text: str) -> str:
    """적는 법만 다른 수를 원문대로 바꾼다. 숫자를 견줄 때만 쓴다.

    원문이 `오후 1:30`이면 `13:30`을 1시로 보고, `다섯 과목`이면 `5과목`을 뺀다.
    `다섯 과목`의 5를 `5명`의 근거로 쓰지 않도록 단위까지 같은 것만 뺀다.
    `5만원`은 `50,000원`과 같은 금액이고, `9시 반`의 30분은 숫자로 적혀 있지 않다.
    """
    late = _late_clocks(with_digits(quote))
    half_past = {int(hour) % 12 for hour in _HALF_PAST.findall(quote)}
    paid = _counts(quote).get("원", set())

    def back(m: re.Match[str]) -> str:
        if m["half"]:
            return m[0]
        hour, minute = int(m["hour"]), int(m["minute"] or m["minutes"] or 0)
        if (hour, minute) in late:
            hour -= 12
        elif minute != 30:
            return m[0]
        if minute == 30 and hour % 12 in half_past:
            return f"{hour}시"
        return m[0].replace(m["hour"], str(hour), 1)

    text = _HALF_OR_CLOCK.sub(back, text)
    text = _MONEY.sub(lambda m: " " if _won(m[0]) in paid else m[0], _one_money(text))
    for word, unit in _SPELLED_COUNT.findall(quote):
        text = re.sub(rf"(?<![\d.]){_SPELLED[word]}\s*{unit}", " ", text)
    return text


def counts_come_from_a_phone(text: str, quote: str) -> bool:
    """`031-390-1427,1464`를 보고 `1464명`이라고 했는가."""
    rest = _PHONE.sub(" ", quote)
    if rest == quote:
        return False
    given = set(re.findall(r"\d+", with_digits(rest).replace(",", "")))
    return any(n.replace(",", "") not in given for n in _QUANTITY.findall(_PHONE.sub(" ", text)))


def agrees_with_quote(text: str, quote: str) -> bool:
    text, quote = _HALF_PAST.sub(r"\1시 30분", text), with_digits(quote)
    return _same_counts(text, quote) and _same_hours(text, quote) and _same_days(text, quote)


def _same_counts(text: str, quote: str) -> bool:
    given = _counts(quote)
    return all(said <= given[unit] for unit, said in _counts(text).items() if unit in given)


def _one_money(text: str) -> str:
    """`1억 5,000 만원`을 `1억5000만원`으로 붙인다."""
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = re.sub(rf"(?<=\d)\s+(?=(?:{_SCALE})?\s*원)|(?<=\d[억만천])\s+(?=원)", "", text)
    return _MONEY_GAP.sub("", text)


def _won(money: str) -> float:
    return sum(float(n) * _SCALES.get(scale, 1) for n, scale in _MONEY_PART.findall(money))


def _share(m: re.Match[str]) -> str:
    """`100만~600만원`의 100은 제 단위를, `50~60만원`의 50은 뒤의 단위를 쓴다."""
    number, own, unit = m.groups()
    if own:
        return f"{number}{own}원 " if unit.endswith("원") else m[0]
    return f"{number}{unit} "


def _counts(text: str) -> dict[str, set[float]]:
    # 숫자 앞의 빈칸은 남긴다. `2. 26 240명`이 `26240명`이 된다
    flat = re.sub(r"\s+(?!\d)|,(?=\d{3})", "", _one_money(text))
    flat = re.sub(r"(?<=[~∼～·,])\s+(?=\d)", "", flat)
    while (spread := _SHARED.sub(_share, flat)) != flat:
        flat = spread
    found: dict[str, set[float]] = {}
    if paid := {_won(money) for money in _MONEY.findall(flat)}:
        found["원"] = paid
    for number, unit in _COUNTED.findall(flat):
        if unit != "시" and not unit.endswith("원"):  # 시각은 `12:00`으로도 적혀 따로 견준다
            found.setdefault(unit, set()).add(float(number))
    return found


def _same_hours(text: str, quote: str) -> bool:
    given = _hours(quote)
    return not given or _hours(text) <= given


def _hours(text: str) -> set[tuple[int, int]]:
    """`오후 2시`와 `14:00`을 같게 본다."""
    spread = re.sub(r"(?<!\d)(\d{1,2})(?=\s*[~∼～\-]\s*\d{1,2}\s*시(?!간))", r"\1시", text)
    return {(int(h) % 12, int(a or b or 0)) for h, a, b in _CLOCK.findall(spread)}


def _same_days(text: str, quote: str) -> bool:
    said, given = _YEAR.sub(" ", text), _YEAR.sub(" ", quote)
    return not _DAY.search(given) or all(
        day_appears_in_text(int(m[1]), int(m[2]), given) for m in _DAY.finditer(said)
    )
