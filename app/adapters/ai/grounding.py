"""추출된 다중 마감일의 환각 방지 검증기 (GroundingValidator)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from itertools import zip_longest
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.domain.deadline_steps import names_only_month
from app.domain.mail_address import drop_mail
from app.domain.notice import DeadlineKind, DeadlineSpec
from app.domain.written_date import date_appears_in_text

_MOMENT = re.compile(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2})(?::\d{2})?)?")
_APPLY_KEYWORDS = ("신청", "접수", "지원", "제출", "등록", "모집", "응모", "추천", "납부")


def normalize_moment(raw: str | None) -> str | None:
    """`YYYY-MM-DD`나 `YYYY-MM-DDTHH:MM`만 받는다. 24:00은 그날 23:59로 바꾸고 나머지는 버린다."""
    matched = _MOMENT.fullmatch((raw or "").strip())
    if matched is None:
        return None
    day, clock = matched.group(1), matched.group(2)
    if clock == "24:00":
        clock = "23:59"
    value = f"{day}T{clock}" if clock else day
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return None
    return value


KST = ZoneInfo("Asia/Seoul")


_KOREAN = re.compile(r"kst|asia/seoul|(?:gmt|utc)\s*\+\s*0?9(?!:?[1-9])|한국|대한민국|korea", re.I)


def to_korean_time(moment: str | None, zone: str) -> str | None:
    """다른 나라 시각으로 적힌 때를 한국 시각으로 바꾼다. 모르는 시간대면 날만 남긴다."""
    if not moment or not zone or len(moment) <= 10 or _KOREAN.search(zone):
        return moment
    try:
        there = datetime.fromisoformat(moment).replace(tzinfo=ZoneInfo(zone.strip()))
    except (ZoneInfoNotFoundError, ValueError):
        return moment[:10]
    return there.astimezone(KST).strftime("%Y-%m-%dT%H:%M")


def _night_before(midnight: str) -> str:
    return (datetime.fromisoformat(midnight) - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M")


_ZERO = (
    r"(?:(?<!\d)(?:자정\s*\(?\s*)?0{1,2}\s*(?::\s*00|시(?!간))"
    r"|오전\s*12\s*(?:시(?!\s*\d)|:\s*00)|(?<!\d)12\s*:\s*00\s*[aA]\.?[mM])"
)
_TWENTY_FOUR = r"(?<!\d)(?:24\s*(?::\s*00|시(?!간))|자정(?!\s*\(?\s*0)|밤\s*12\s*(?:시|:\s*00))"
# 시각이 다른 날짜 바로 뒤에 붙어 있다. `12.20 00:00`의 0시는 12월 20일의 것이다
_AFTER_A_DAY = re.compile(r"\d\s*(?:일|\.)?\s*(?:\([^)\n]{1,4}\))?[^\d\n~∼～–-]{0,6}\Z")


def _day_then(day: str, clock: str) -> re.Pattern[str]:
    """`12.18.(금) 24:00`처럼 그날 바로 뒤에 적힌 시각. 달이 적혀 있으면 달도 맞아야 한다."""
    month, number = int(day[5:7]), int(day[8:10])
    return re.compile(
        rf"(?<![\d:])(?:0?{month}\s*[./월-]\s*|(?<![./월-])(?<![./월-]\s))0?{number}(?!\d)"
        rf"\s*(?:일|\.)?\s*(?:\([^)\n]{{1,4}}\))?[^\d\n~∼～–-]{{0,8}}{clock}"
    )


def _settle_midnight(ends_at: str, text: str, *, closes: bool) -> tuple[str, str]:
    """(끝나는 때, 원문에 적힌 날). 0시까지면 앞날 밤, 24시와 자정까지면 그날 밤이다.

    AI는 `18일 24시`를 19일 0시로 옮기기도 한다. 어느 쪽인지 모르면 늦게 보이지 않게 앞날로 본다.
    """
    day = ends_at[:10]
    if not ends_at.endswith("T00:00"):
        return ends_at, day
    before = _night_before(ends_at)
    if _day_then(before, _TWENTY_FOUR).search(text):
        return before, before[:10]
    if _day_then(day, _ZERO).search(text):
        return (before if closes else ends_at), day
    if closes and _day_then(before, _ZERO).search(text):  # `18일 0시까지`를 19일로 옮겼다
        return _night_before(f"{before[:10]}T00:00"), before[:10]
    if _day_then(day, _TWENTY_FOUR).search(text):
        return f"{day}T23:59", day
    if date_appears_in_text(before[:10], text) and (
        not date_appears_in_text(day, text) or re.search(_TWENTY_FOUR, text)
    ):
        return before, before[:10]
    loose = any(
        not _AFTER_A_DAY.search(text[max(0, found.start() - 14) : found.start()])
        for found in re.finditer(_ZERO, text)
    )
    if loose:
        return (before if closes else ends_at), day
    return day, day


_JOINTS = re.compile(r"\||\n|/|…|\.{3}")


def quote_appears_in_text(quote: str, text: str) -> bool:
    """인용한 말이 원문에 그대로 있는가. 띄어쓰기와 문장 부호는 보지 않는다.

    표의 칸이나 떨어진 줄을 이어 옮긴 것은 조각이 모두 있으면 받는다. 메일을 가린 글에서 옮긴
    말은 가리지 않은 원문에서도 찾는다.
    """
    if len(_letters(plain := drop_mail(quote))) >= 2:
        quote, text = plain, drop_mail(text)
    source = _letters(text)
    whole = _letters(quote)
    if len(whole) < 2:
        return False
    if _stands_in(whole, source):
        return True
    pieces = [_letters(piece) for piece in _JOINTS.split(" ".join(quote.split(" ")))]
    pieces = [piece for piece in pieces if piece]
    return len(pieces) > 1 and all(len(p) >= 2 and _stands_in(p, source) for p in pieces)


def _stands_in(piece: str, source: str) -> bool:
    """`180점 이상`에서 `80점 이상`을 찾지 않도록 숫자 가운데서 시작하거나 끝나는 것은 뺀다."""
    before = r"(?<![\d.])" if piece[0].isdigit() else ""
    after = r"(?![\d.])" if piece[-1].isdigit() else ""
    # `12.24`와 `12. 24`는 같은 말이다
    written = f"[.{_GAP}]".join(re.escape(part) for part in re.split(rf"[.{_GAP}]", piece))
    return re.search(before + written + after, source) is not None


_YEAR_MONTH = re.compile(r"(?<![\d.])((?:19|20)\d\d)\.(\d{1,2})(?:\.(\d{1,2}))?(?!\d)")
# `’26.2학기`와 `26-2학기`는 2026년의 2학기다
_TERM = re.compile(r"(?<![\d.])['’‘]?(2\d|3\d)\s*[.-]\s*([12])(?=\s*학기)")
_YEAR = re.compile(r"(?<!\d)['’‘](\d\d)(?!\d)")
# `27년 3월`, `26-2학기`처럼 부호 없이 줄인 연도. 양쪽에 똑같이 적용해 `’27년`과 견준다
_SHORT_YEAR = re.compile(
    r"(?<![\d.,])(2[4-9]|3\d)"
    r"(?=\s*년(?!\s*(?:제|이상|이하|미만|초과|간|동안|차|경력|근속|근무))|\s*-\s*[12](?![\d.])"
    r"|\.\s?(?:1[0-2]|0?[1-9])\.\s?(?:3[01]|[12]\d|0?[1-9])(?!\d))"  # `27.2.28. 기준`
)
# `031-390-1427,1464`의 쉼표는 천의 자리가 아니다
_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?")


def numbers_come_from(text: str, quote: str) -> bool:
    """짧게 옮긴 말의 숫자가 모두 인용에 있는가. `80점`을 `70점`으로 옮기는 것을 막는다."""
    missing = _numbers(text) - _numbers(quote)
    if not missing:
        return True
    # `150만원`과 `1,500,000원`처럼 단위만 다르게 적은 금액
    return bool(re.search(r"\d\s*(?:만|억|천)\s*원", text)) and amount_appears_in_text(text, quote)


def _numbers(text: str) -> set[float]:
    text = _TERM.sub(r"20\1 \2", text)
    # `2027.02`는 소수가 아니라 연과 월이다
    text = _SHORT_YEAR.sub(r"20\1", _YEAR.sub(r"20\1", text))
    text = _YEAR_MONTH.sub(lambda m: " ".join(part for part in m.groups() if part), text)
    return {float(n.replace(",", "")) for n in _NUMBER.findall(text)}


_GAP = "_"  # `2. 4학년`이 `24학년`이 되지 않게 숫자와 숫자 사이에 남기는 표시


def _letters(text: str) -> str:
    """띄어쓰기와 부호를 지운다. 숫자끼리는 붙지 않게 하고 소수점은 그대로 둔다."""
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text.lower())
    text = re.sub(r"(?<=\d)(?!\.\d)[^0-9a-z가-힣]+(?=\d)", _GAP, text)
    return re.sub(rf"[^0-9a-z가-힣.{_GAP}]|(?<!\d)\.|\.(?!\d)|(?<!\d){_GAP}|{_GAP}(?!\d)", "", text)


class GroundingValidator:
    """원문에 근거 없는 날짜를 제거하고, 신청 키워드 없는 APPLY를 EVENT로 강등한다."""

    def validate(
        self,
        deadlines: tuple[DeadlineSpec, ...],
        source_text: str,
        *,
        demote_unlabelled: bool = True,
        zones: Sequence[str] = (),
    ) -> tuple[DeadlineSpec, ...]:
        """`zones`는 마감마다 원문이 밝힌 시간대다. 날짜를 원문과 견준 뒤에 한국 시각으로 바꾼다."""
        haystack = source_text or ""
        valid: list[DeadlineSpec] = []
        seen: set[tuple[str, str, str]] = set()

        for d, zone in zip_longest(deadlines, zones[: len(deadlines)], fillvalue=""):
            assert isinstance(d, DeadlineSpec)
            ends_at = normalize_moment(d.ends_at)
            if ends_at is None:
                continue
            # 0시 마감은 앞날로 옮겨 적으므로 원문에 적힌 날을 함께 받는다
            ends_at, written_on = _settle_midnight(
                ends_at,
                f"{d.label} {d.evidence_quote}" if d.from_image else haystack,
                closes=bool(d.starts_at) or d.kind.is_actionable,
            )
            # `8. ~ 12.`처럼 달만 적힌 모집은 날이 원문에 없어도 남겨, 그 달까지 열어 둔다.
            # 발표와 행사는 남기면 지어낸 날이 그대로 보인다
            recruits_in_months = (
                d.kind.is_actionable
                and names_only_month(d)
                and quote_appears_in_text(d.evidence_quote, haystack)
            )
            if not (
                d.from_image or date_appears_in_text(written_on, haystack) or recruits_in_months
            ):
                continue
            if not d.kind.is_actionable and not _says_the_day(d.evidence_quote, written_on):
                # `2월 ~ 11월 활동`, `1월 둘째 주 발표`의 날은 AI가 헤아린 날이다
                begins = normalize_moment(d.starts_at)
                if begins is None or not _says_the_day(d.evidence_quote, begins):
                    continue
                ends_at = begins  # `1/18부터 매주`처럼 시작만 적혀 있다
            starts_at = normalize_moment(d.starts_at)
            if starts_at is not None and starts_at[:10] > ends_at[:10]:
                starts_at = None
            if starts_at is not None and not d.from_image:
                starts_at = _start_in_text(starts_at, haystack)
            if starts_at == ends_at and len(ends_at) > 10:
                starts_at = None  # `11시 OT`처럼 때가 하나뿐이다

            there = str(zone or "")
            starts_at = to_korean_time(starts_at, there)
            ends_at = to_korean_time(ends_at, there) or ends_at

            kind = d.kind
            context = f"{d.label} {d.evidence_quote}"
            # 규칙 분석은 낱말로만 신청을 알아본다. 문맥을 읽는 AI의 판단은 낮추지 않는다
            if (
                demote_unlabelled
                and kind == DeadlineKind.APPLY
                and not any(kw in context for kw in _APPLY_KEYWORDS)
            ):
                kind = DeadlineKind.EVENT

            key = (d.label.strip(), kind.value, ends_at)
            if key in seen:
                continue
            seen.add(key)
            valid.append(
                DeadlineSpec(
                    label=d.label.strip()[:48],
                    kind=kind,
                    ends_at=ends_at,
                    starts_at=starts_at,
                    is_dept_priority=d.is_dept_priority,
                    evidence_quote=d.evidence_quote.strip()[:180],
                    from_image=d.from_image,
                    written_on=written_on if written_on != ends_at[:10] else "",
                )
            )
        valid.sort(key=lambda x: (0 if x.is_dept_priority else 1, x.ends_at))
        return tuple(valid)


def _start_in_text(starts_at: str, text: str) -> str | None:
    """시작하는 때도 원문에 있어야 한다. 날이 없으면 버리고, 시각만 없으면 날만 남긴다."""
    if not date_appears_in_text(starts_at[:10], text):
        return None
    clock = starts_at[11:16]
    return starts_at if not clock or clock_appears_in_text(clock, text) else starts_at[:10]


def clock_appears_in_text(clock: str, text: str) -> bool:
    """`13:30`이 `13시 30분`, `오후 1:30`, `1시 반`으로 적혀 있어도 된다."""
    hour, minute = (int(part) for part in clock.split(":"))
    text = text.replace("：", ":")
    if (hour, minute) == (0, 0):
        return bool(re.search(_ZERO, text))
    if (hour, minute) == (12, 0) and "정오" in text:
        return True
    hours = {hour, hour - 12 if hour > 12 else hour}
    tail = rf"\s*:\s*{minute:02}|\s*시\s*{minute}\s*분" + (r"|\s*시\s*반" if minute == 30 else "")
    if minute == 0:
        tail += r"|\s*시(?!\s*\d+\s*분|\s*반|간)|\s*[ap]\.?m"
        tail += r"|(?=\s*[~∼～–-]\s*(?:오전|오후)?\s*\d{1,2}\s*시)"
    if any(re.search(rf"(?<!\d)0?{h}(?:{tail})", text, re.I) for h in hours):
        return True
    packed = f"{hour:02}{minute:02}"  # `1000~1500`
    return bool(re.search(rf"(?<!\d){packed}\s*[~∼～–-]\s*\d{{4}}(?!\d)", text))


def amount_appears_in_text(benefit_text: str, text: str) -> bool:
    """금액의 숫자가 원문에 있는가. 350만원은 3,500천원이나 3,500,000원으로 적혀 있어도 된다."""
    plain = re.sub(r"(?<=\d),(?=\d)", "", text)
    for raw, unit in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(만|천|억)?", benefit_text):
        value = float(raw.replace(",", ""))
        won = value * {"만": 10**4, "천": 10**3, "억": 10**8}.get(unit, 1)
        written = [(won, ""), (won / 10**4, r"\s*만"), (won / 10**6, r"\s*백만")]
        written += [(won / 10**7, r"\s*천만"), (won / 10**8, r"\s*억")]
        if won / 10**3 >= 100:  # 표 머리에 `단위: 천원`만 적고 숫자를 늘어놓기도 한다
            written.append((won / 10**3, ""))
        if not any(
            number >= 1
            and re.search(rf"(?<![\d.]){re.escape(_plain_number(number))}(?!\d){after}", plain)
            for number, after in written
        ):
            return False
    return True


def _says_the_day(quote: str, day: str) -> bool:
    """근거로 옮긴 말에 그 날의 숫자가 있는가. 옮긴 말이 없으면 따질 수 없어 받는다."""
    if not quote.strip() or date_appears_in_text(day[:10], quote):
        return True
    return re.search(rf"(?<!\d)0?{int(day[8:10])}\s*일(?!간)", quote) is not None


_FREE = re.compile(r"전액|면제|무료|무상|제공|기숙사|숙식|항공")


def benefit_appears_in_text(benefit: str, text: str) -> bool:
    """`등록금 전액 + 학기별 250만원`의 금액이 원문에 있고, `전액`이나 `면제`도 원문의 말인가."""
    words = {word for word in _FREE.findall(benefit)}
    return amount_appears_in_text(benefit, text) and all(word in text for word in words)


def _plain_number(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:g}"
