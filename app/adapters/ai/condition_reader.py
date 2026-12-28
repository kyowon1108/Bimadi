"""AI가 뽑은 자격 조건 가운데 원문에 있는 것만 남긴다. 인용이 원문에 없으면 버린다.

AI가 조금 다르게 답해도 될 학생에게 안 된다고 하지 않는 것이 먼저다. 학년, 재학 상태, 학과는
인용에 적힌 것 전부와 값이 같을 때만 내 정보와 견주고, 조금이라도 어긋나면 글만 보인다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

from app.adapters.ai.grounding import (
    benefit_appears_in_text,
    numbers_come_from,
    quote_appears_in_text,
)
from app.adapters.ai.plain_statement import PlainStatement
from app.adapters.ai.quote_numbers import (
    agrees_with_quote,
    as_written_in,
    counts_come_from_a_phone,
)
from app.domain.departments import COLLEGES_AND_DEPARTMENTS, departments_named
from app.domain.eligibility import (
    EDITION_WITHOUT_DETAILS,
    ENROLLED,
    GRADUATE,
    ON_LEAVE,
    READING_EDITION,
    About,
    Condition,
    Detail,
    Duty,
    EligibilityCriteria,
    Glance,
    GlanceValue,
    Program,
    Role,
    Slot,
    known_majors,
    talks_about_later,
)
from app.domain.written_date import date_appears_in_text, day_appears_in_text

MAX_CONDITIONS = 22
MAX_DUTIES = 16
MAX_DETAILS_EACH = 24  # 서류, 접수처, 선발, 활동마다. 전형마다 서류가 다르면 스무 줄이 넘는다
TEXT_LIMIT = 120  # 여러 학과나 어학 점수를 한 줄로 묶으면 길어진다
TAG_LIMIT = 60  # 카드의 알약 하나에 드는 길이
NAME_LIMIT = 32  # `Introduction to Cybersecurity`가 잘리지 않는 길이
GLANCE_LIMIT = 18  # 폰에서 반 칸에 한 줄로 드는 길이
AMOUNT_LIMIT = 56  # `월 140,000~180,000 HUF + 기숙사 또는 월 40,000 HUF`
_QUOTE_LIMIT = 500  # 표의 여러 줄을 근거로 들면 길어진다
# 가린 메일 주소가 빠진 자리. `문의: 02-940-5000, [이메일]`에 빈 자리를 남기지 않는다
_MASKED_SENT = re.compile(r"(?:이메일|전자우편|메일)?\s*\(?\[이메일\]\)?\s*로(?=\s)")
_MASKED = re.compile(r"\s*\(\s*\[이메일\]\s*\)|\s*[,/·]?\s*\[이메일\]")
_ONLY_A_LABEL = re.compile(r"^(?:문의(?:처)?|전자우편|이메일|메일|연락처)\s*:?$")

# `설문이 종료되었습니다`처럼 공지 전체를 가리키는 말만 받는다.
# `1학년 모집은`, `온라인 접수는`은 일부다
_ENDED = re.compile(
    r"(?:^|[.!?\n※▶*\]])[\s\"'“‘-]*"
    r"(?:(?:본|이번|해당|위|현재|이미|모든|전체|참가자|참여자|지원자|학생|선착순|안내)\s*)*"
    r"(?:신청|접수|모집|설문|조사|지원|공모|행사|프로그램|이벤트|투표|공고|사업)"
    r"(?:\s*(?:조사|접수|공고|기간|모집))?\s*(?:이|가|은|는)?\s*(?:이미|모두)?\s*"
    r"(?:종료|마감|(?<=모집)\s*완료|(?<=모집[이은])\s*완료)\s*(?:되었|됐|하였|했)"
)
# 일부만 끝났거나, 아직 안 끝났거나, 끝난 뒤 다시 받거나, 지난번 이야기다
_NOT_THIS_ONE = re.compile(
    r"않|아니|\d\s*차|지난|작년|전년|학기|사전|일부|조기|오전|오후|추가|연장|다시|대기|단[,\s]|문구|경우"
    r"|(?:되었|됐|하였|했)(?:을|다면|으나|지만|더라도|는데)"
)

_STATUS_WORDS = {
    ENROLLED: re.compile(r"재학|등록생"),
    ON_LEAVE: re.compile(r"휴학"),
    GRADUATE: re.compile(r"대학원|석사|박사|석[·・/]?박"),
}
_SHUT_OUT = r"[^.\n]{0,20}(?:제외|불가|없|안\s*됨|못)"
# 다른 길이 열려 있다는 말. 이런 말이 있으면 적힌 것만으로 안 된다고 할 수 없다
_OTHER_WAYS = re.compile(
    r"또는|혹은|이거나|(?<![가-힣])등(?![가-힣])|우대|우선|이하|미만|무관|관련|유사|이공계|계열|타\s*(?:학|전)"
    r"|(?:도|까지)\s*(?:지원|신청|참여|응모)?\s*(?:이|가)?\s*가능"
)
# 휴학생이나 대학원생만 적힌 듯해도 다른 사람까지 받는다는 말
_EVERYONE = re.compile(
    r"대학생|학부|일반(?!\s*대학원)|누구나|졸업|시민|국민|청년|전\s*학년|(?<!불)가능|환영"
    r"|(?:휴학생?|대학원생?|석사|박사)\)?\s*(?:도|까지|등)?\s*포함"
)
# 학년이 자격 자체가 아니라 마친 학년, 가산점, 고등학교 이야기다
_NOT_JUST_GRADE = re.compile(
    r"수료|마친|마치|이수|부터|가산|가점|(?:전|모든)\s*학년|포함|제외|불가|초과|고등|중학|졸업"
)
_ONLY_THEM = re.compile(r"만\s*(?:지원|신청|참가|참여|응모)?\s*(?:이|가)?\s*가능")
_NOT_EVERY_LEAVE = re.compile(
    r"가능|포함|예정|다만|(?<![가-힣])단(?![가-힣])|(?:창업|군|병역|질병|육아|출산|일반)\s*휴학"
)
_NOT_YET_GRADUATE = re.compile(
    r"진학|연계|지원자|희망|입학|예정|학부|관심|설명회|과목|멘토|팀|가점|소지|대학원생과"
)
# `휴학 신청 대상자`는 지금 휴학 중이라는 말이 아니다
_ON_LEAVE_NOW = re.compile(r"휴학생|휴학\s*(?:중|상태)")
_GRADES = re.compile(
    r"(?<!\d)([1-6])(?:\s*학년)?\s*(?:[~∼～–-]\s*([1-6]))?(?=[\d\s,·・/및와과~]*학년(?!도))"
)
_AND_UP = re.compile(r"([1-6])\s*학년(?!도)[^,.\n]{0,8}이상")
_MAJOR_LIKE = re.compile(r"[가-힣A-Za-z·]*(?:학과|학부|전공|대학)(?![가-힣]*(?:원|교))")
# 긴 이름부터 찾는다. `전자정보공과대학`에서 `공과대학`을 또 세지 않는다
_COLLEGES = re.compile("|".join(sorted(COLLEGES_AND_DEPARTMENTS, key=len, reverse=True)))
_ONE_OF = (About.MAJOR, About.GRADE)  # 한 사람이 둘을 함께 가질 수 없는 것
_MEASURE = re.compile(r"\d[\d.,]*(?:점|학점|%|세|회|학년|학기|구간|등급|명|만원|원|일|개월|년)")
_DOTTED_DAY = re.compile(
    r"(?<![\d.])(?<!평점\s)(?<!평균\s)(?<!성적\s)(?<!학점\s)(?<!점수\s)"
    r"(1[0-2]|[1-9])\.(?:(3[01]|[12]\d)(?![\d.]?\d)|(0?[1-9])"
    r"(?=\.(?!\d)|\s*(?:은|는|부터|까지|이후|이전|불가|[(~·,]|\d{1,2}\s*(?:시|:\d\d))))"
)
# `~12.25`처럼 기간의 끝에 적은 날
_LAST_DAY = re.compile(r"(?<=[~∼～])\s*(1[0-2]|[1-9])\.(3[01]|[12]\d|0?[1-9])(?![\d.])")
_SCHOOL_YEAR = re.compile(r"(?<!\d)20[0-4]\d\s*(?:학년도|학번|년(?!생))")
_ASIDE = re.compile(r"\s*\([^()]*\)$")
_RELAXING = re.compile(r"가능|면제|예외|제외|다만|(?<![가-힣])단(?![가-힣])")
# `3월 2학년`이나 `3월 2-1 진학`의 2는 날이 아니다
_NOT_A_DAY = r"(?!\d|\s*(?:학|차|명|회|개|년|주|시간)|-[12](?!\d))"
_DATE = re.compile(
    r"(?:20\d\d\s*[.년/-]\s*)?(?<![\d./])(1[0-2]|0?[1-9])\s*(?:/|월)\s*(3[01]|[12]\d|0?[1-9])"
    rf"{_NOT_A_DAY}일?"
    r"|20\d\d\s*[.년-]\s*(1[0-2]|0?[1-9])\s*[.월-]\s*(3[01]|[12]\d|0?[1-9])"
    rf"{_NOT_A_DAY}[.일]?"
)


@dataclass(frozen=True, slots=True)
class ConditionReader:
    """공지 한 건의 원문을 쥐고 AI의 답을 하나씩 대조한다."""

    source_text: str
    saw_images: bool

    def read(self, payload: dict) -> EligibilityCriteria:
        named = self._programs(payload.get("programs"))
        programs = named if len(named) > 1 else ()  # 하나뿐이면 나눌 것이 없다
        found: list[Condition] = []
        lost_exception = False
        dropped: list[str] = []
        copied = "\n".join(
            str(item.get("quote") or item.get("evidence_quote") or "")
            for part in ("conditions", "details", "duties", "deadlines")
            for item in _dicts(payload.get(part))
        )
        emptied: set[str | None] = set()

        def is_proved(raw: dict) -> bool:
            condition = self._condition(raw, named)
            return condition is not None and bool(condition.values)

        for raw in _join_alternatives(_dicts(payload.get("conditions")), is_proved):
            condition = self._condition(raw, named, copied)
            if condition is not None:
                found.append(condition)
                continue
            said = " ".join(str(raw.get("text") or "").split())
            dropped.append(said[:60])
            # `HSK 4급(영어 강의는 3급)`의 괄호만 원문과 다르면 앞의 조건까지 버리지 않는다
            aside = _ASIDE.search(said)
            relaxes = aside is not None and _RELAXING.search(aside.group()) is not None
            if raw.get("role") == Role.EXCEPTION.value or relaxes:
                lost_exception = True
            short = {**raw, "text": _ASIDE.sub("", said)}
            saved = self._condition(short, named) if aside and not relaxes else None
            if saved is not None:  # 덜 말한 조건이라 내 정보와 견주지는 않는다
                found.append(replace(saved, about=About.OTHER, values=(), is_sure=False))
            else:
                emptied.add(_program_named(str(raw.get("program") or ""), named))
        details, lost_details = self._details(payload.get("details"), named, copied)
        duties, lost_duties = self._duties(payload.get("duties"), copied)
        dropped += [*lost_duties, *lost_details]
        found = _soften_split_lists(found)
        must = [c for c in found if c.role is not Role.EXCEPTION][:MAX_CONDITIONS]
        # 예외는 개수로 자르지 않는다. 잘리면 앞의 조건만 남아 될 사람이 안 된다고 보인다
        kept = tuple(c for c in found if c in must or c.role is Role.EXCEPTION)
        return EligibilityCriteria(
            grades=_grades_for_all(must),
            grad_only=any(_only_graduates(c) for c in must),
            summary_text=str(payload.get("eligibility_summary") or "")[:120],
            tags=tuple(dict.fromkeys(c.text for c in must if len(c.text) <= TAG_LIMIT))[:5],
            conditions=kept,
            # 조건을 버린 갈래에 `관심있는 학생`을 적으면 누구나 되는 것으로 읽힌다
            programs=tuple(replace(p, open_to="") if p.name in emptied else p for p in programs),
            duties=duties,
            details=details,
            glance=self._glance(payload.get("glance"), copied),
            ended_quote=self._ended(str(payload.get("ended_quote") or "")),
            quoted=True,
            edition=READING_EDITION if "details" in payload else EDITION_WITHOUT_DETAILS,
            lost_exception=lost_exception,
            dropped=tuple(text for text in dropped if text)[:8],
        )

    def _programs(self, raw: object) -> tuple[Program, ...]:
        found: dict[str, Program] = {}
        for item in _dicts(raw):
            name = str(item.get("name") or "").strip()[:NAME_LIMIT]
            amount = str(item.get("benefit_text") or "").strip()[:AMOUNT_LIMIT]
            if not self.saw_images and not benefit_appears_in_text(amount, self.source_text):
                amount = ""
            open_to = str(item.get("open_to") or "").strip()[:24]
            if not self.saw_images and not quote_appears_in_text(open_to, self.source_text):
                open_to = ""
            if name:
                found.setdefault(name, Program(name, amount, open_to))
        return tuple(found.values())

    def _where(self, item: dict) -> tuple[str, bool] | None:
        """(인용, 그림에서 읽었는가). 글에도 없고 그림도 안 보았으면 None."""
        quote = str(item.get("quote") or "").strip()[:_QUOTE_LIMIT]
        if quote_appears_in_text(quote, self.source_text):
            return quote, False
        if self.saw_images and item.get("source") == "image" and quote:
            return quote, True
        return None

    def _measured(self, text: str, copied: str) -> bool:
        """`80점`, `2회`처럼 단위까지 붙은 말이 모두 원문에 있는가.

        예외와 주의는 버리면 학생이 더 크게 잃는다. 숫자를 원문의 다른 줄에서 가져왔어도 받는다.
        그림의 글은 우리가 볼 수 없어 AI가 옮겨 적은 다른 말(`copied`)에서 찾는다.
        """
        written = f"{self.source_text}\n{copied}"
        if not _dates_written(text, written):
            return False
        text = _without_days(text, written)
        source = re.sub(r"\s", "", written)
        flat = re.sub(r"\s", "", text)
        words = _MEASURE.findall(flat)
        return all(re.search(rf"(?<![\d.]){re.escape(word)}", source) for word in words) and (
            numbers_come_from(_DATE.sub(" ", text), written)
        )

    def _same_numbers(self, text: str, where: tuple[str, bool]) -> bool:
        """`2/17 수여식`처럼 다른 줄의 날짜를 붙인 것은 그 날짜가 원문에 있을 때만 받는다."""
        quote, from_image = where
        if not _dates_written(text, quote if from_image else self.source_text):
            return False
        # `2.18은 공과대학`의 2.18은 소수가 아니라 원문의 `2월 18일`이다
        days = quote if from_image else self.source_text
        text = _without_days(text, days)
        if not _SCHOOL_YEAR.search(quote):
            # `2026학년도 참여자`의 연도나 `2017학번부터`는 제목이나 표의 머리에만 적혀 있곤 한다
            source = re.sub(r"\s", "", self.source_text)
            text = _SCHOOL_YEAR.sub(
                lambda m: " " if re.sub(r"\s", "", m[0]) in source else m[0], text
            )
        if counts_come_from_a_phone(text, quote):
            return False
        return numbers_come_from(as_written_in(quote, _DATE.sub(" ", text)), quote)

    def _condition(
        self, item: dict, programs: tuple[Program, ...], copied: str = ""
    ) -> Condition | None:
        text = _short(item.get("text"))
        where = self._where(item)
        if not text or where is None:
            return None
        quote, from_image = where
        relaxes = item.get("role") == Role.EXCEPTION.value
        if not self._same_numbers(text, where) and not (relaxes and self._measured(text, copied)):
            return None
        try:
            role, about = Role(str(item.get("role"))), About(str(item.get("about")))
        except ValueError:
            return None
        program = _program_named(str(item.get("program") or ""), programs)
        values = _checked_values(about, role, item.get("values"), quote)
        if program is None:  # 어느 프로그램의 조건인지 모르니 모두에게 걸지 않는다
            program, values = "", ()
        is_sure = self._is_sure(about, role, program, where, values)
        if len(programs) < 2:
            program = ""
        return Condition(
            text=text,
            role=role,
            program=program,
            about=about if values else About.OTHER,
            values=values,
            is_now=_is_about_now(item.get("when"), f"{text} {quote}"),
            quote=quote,
            from_image=from_image,
            is_sure=is_sure,
        )

    def _is_sure(
        self,
        about: About,
        role: Role,
        program: str,
        found: tuple[str, bool],
        values: tuple[str, ...],
    ) -> bool:
        """그 마디 전체가 이 조건만 말하는가. 앞뒤에 같은 종류의 다른 값이 없는가."""
        quote, from_image = found
        reads = _WRITTEN.get(about)
        if not values or reads is None or from_image:  # 그림의 앞뒤 글은 볼 수 없다
            return False
        extra = _EXTRA[about] + (f"|{re.escape(program)}" if program else "")
        if role is Role.EXCLUDE:
            extra = _SHUT_OUT_WORDS

            def reads(text: str) -> set[str] | None:
                opened = _NOT_EVERY_LEAVE.search(re.sub(r"불\s*가능", "", text))
                return None if opened or _EVERYONE.search(text) else set(values)

        elif set(values) == {GRADUATE}:
            extra = _GRADUATE_WORDS
        said = PlainStatement(self.source_text)
        return said.is_sure(quote, extra=extra, values=values, written=reads)

    def _proved(self, item: dict, copied: str) -> tuple[str, str, bool] | None:
        """(말, 인용, 그림에서 읽었는가). 인용이 원문에 없거나 숫자가 다르면 None."""
        text, where = _short(item.get("text")), self._where(item)
        if not text or where is None:
            return None
        if _TWO_SAY_DIFFERENT.search(text):
            # `본문은 18:30, 포스터는 18:00이라 확인 필요`의 두 숫자는 한 줄에 있지 않다
            return (text, *where) if self._measured(text, copied) else None
        if not agrees_with_quote(text, where[0]):
            return None
        if not (self._same_numbers(text, where) or self._measured(text, copied)):
            return None
        return text, *where

    def _duties(self, raw: object, copied: str) -> tuple[tuple[Duty, ...], list[str]]:
        """(할 일, 원문과 맞지 않아 버린 말)."""
        found: dict[str, Duty] = {}
        lost: list[str] = []
        for item in _dicts(raw):
            if proved := self._proved(item, copied):
                found.setdefault(proved[0], Duty(*proved))
            else:
                lost.append(_said(item))
        duties = tuple(found.values())
        return duties[:MAX_DUTIES], [*lost, *(d.text for d in duties[MAX_DUTIES:])]

    def _glance(self, raw: object, copied: str) -> tuple[GlanceValue, ...]:
        """갈래마다 값 하나. 길거나 원문과 다르면 칸을 비운다. 비어도 아래 줄에 적혀 있다."""
        found: dict[Glance, GlanceValue] = {}
        for item in _dicts(raw):
            proved = self._proved(item, copied)
            if proved is None or not self._measured(proved[0], f"{copied}\n{proved[1]}"):
                continue  # `면접 30%`를 보고 `30명`이라고 할 수 있다. 단위까지 같아야 한다
            if item.get("kind") in set(Glance) and len(proved[0]) <= GLANCE_LIMIT:
                kind = Glance(item["kind"])
                text = _plain_days(proved[0]) if kind is Glance.PERIOD else proved[0]
                found.setdefault(kind, GlanceValue(kind, text, *proved[1:]))
        return tuple(found.values())

    def _details(
        self, raw: object, programs: tuple[Program, ...], copied: str
    ) -> tuple[tuple[Detail, ...], list[str]]:
        """(서류, 접수처, 선발, 활동, 원문과 맞지 않아 버린 말)."""
        found: dict[tuple[str, str, str], Detail] = {}
        lost: list[str] = []
        for item in _dicts(raw):
            proved = self._proved(item, copied)
            if proved is None or item.get("slot") not in set(Slot):
                lost.append(_said(item))
                continue
            text, quote, from_image = proved
            whose = str(item.get("program") or "") if len(programs) > 1 else ""
            program = _program_named(whose, programs)
            if program is None:  # 누구의 것인지 모르는데 모두의 것으로 보이면 안 된다
                lost.append(_said(item))
                continue
            detail = Detail(text, Slot(item["slot"]), program, quote, from_image)
            found.setdefault((detail.slot, program, text), detail)
        kept: list[Detail] = []
        for detail in found.values():
            same = sum(d.slot is detail.slot for d in kept)
            if same < MAX_DETAILS_EACH:
                kept.append(detail)
            else:
                lost.append(detail.text)
        return tuple(kept), lost

    def _ended(self, quote: str) -> str:
        """본문에 `종료되었습니다`라고 지난 일로 적힌 말만 받는다. 그림이나 짐작으로 닫지 않는다."""
        quote = quote.strip()[:_QUOTE_LIMIT]
        says_so = _ENDED.search(quote) and not _NOT_THIS_ONE.search(quote)
        return quote if says_so and quote_appears_in_text(quote, self.source_text) else ""


def still_quoted(
    who: EligibilityCriteria, source_text: str, *, before: str = "", saw_everything: bool = True
) -> EligibilityCriteria:
    """고친 원문에도 적힌 조건과 할 일만 남긴다. 가린 연락처가 든 인용은 견줄 수 없어 둔다.

    이번에 못 읽은 첨부가 있으면, 예전 본문(`before`)에 있다가 빠진 것만 학교가 지운 것으로 본다.
    끝났다는 말은 본문에서만 받으므로 새 원문에 없으면 늘 지운다.
    """
    if not who.quoted:
        return who

    def stays(item: Condition | Duty | Detail) -> bool:
        if item.from_image or "[" in item.quote or quote_appears_in_text(item.quote, source_text):
            return True
        return not saw_everything and not quote_appears_in_text(item.quote, before)

    conditions = tuple(c for c in who.conditions if stays(c))
    lost = any(c.role is Role.EXCEPTION for c in who.conditions if c not in conditions)
    return replace(
        who,
        conditions=conditions,
        duties=tuple(d for d in who.duties if stays(d)),
        details=tuple(d for d in who.details if stays(d)),
        ended_quote=who.ended_quote if quote_appears_in_text(who.ended_quote, source_text) else "",
        lost_exception=who.lost_exception or lost,
    )


_TWO_MAJORS = re.compile(r"주전공|복수|부전공|다전공|연계|이수|과목|학점")


def _join_alternatives(items: list[dict], is_proved: Callable[[dict], bool]) -> list[dict]:
    """`공과대학`과 `인공지능융합대학`을 따로 답하면 둘 다여야 하는 것으로 읽힌다.

    한 사람이 함께 가질 수 없는 단과대학, 학과, 학년만 `중 하나`로 보고 한 답으로 묶는다.
    따로일 때 원문으로 확인되던 값을 묶어서 잃으면 묶지 않는다.
    """
    groups: dict[tuple[str, str], list[dict]] = {}
    for item in items:
        about, role = str(item.get("about")), str(item.get("role"))
        if role == Role.MUST.value and about in {kind.value for kind in _ONE_OF}:
            groups.setdefault((str(item.get("program") or ""), about), []).append(item)
    joined: dict[int, dict | None] = {}
    for (program, _), same in groups.items():
        if all(len(groups.get((program, kind.value), ())) > 1 for kind in _ONE_OF):
            continue  # `전자공학과 3학년, 경영학부 4학년`은 짝이 있어 따로 묶으면 엇갈린다
        text = " · ".join(dict.fromkeys(str(item.get("text")) for item in same))
        lists = [item.get("values") for item in same]
        values = [str(v) for listed in lists if isinstance(listed, list) for v in listed]
        if len(same) < 2 or len(text) > TAG_LIMIT or not _cannot_be_both(lists, values):
            continue
        quotes = dict.fromkeys(str(item.get("quote") or "") for item in same)
        if _TWO_MAJORS.search(f"{text} {' '.join(quotes)}"):
            continue
        whole = {
            **same[0],
            "text": text,
            "values": values,
            "quote": " … ".join(quotes),
            "when": "now" if all(item.get("when") == "now" for item in same) else "unsure",
        }
        if is_proved(whole) or not any(is_proved(item) for item in same):
            joined |= {id(item): None for item in same}
            joined[id(same[0])] = whole
    kept = [joined.get(id(item), item) for item in items]
    return [item for item in kept if item is not None]


def _cannot_be_both(lists: list[object], values: list[str]) -> bool:
    if not all(lists) or len(set(values)) != len(values):
        return False
    inside = {d for v in values for d in COLLEGES_AND_DEPARTMENTS.get(v, ())}
    return not inside & set(values)  # 단과대학과 그 안의 학과는 함께 맞아야 할 수 있다


def _dates_written(text: str, source: str) -> bool:
    for found in _DATE.finditer(text):
        month, day = (int(part) for part in found.groups() if part)
        if told := re.match(r"20\d\d", found.group()):
            if not date_appears_in_text(f"{told[0]}-{month:02}-{day:02}", source):
                return False
        elif not day_appears_in_text(month, day, source):
            return False
    return True


def _day_written(month: str, day: str, source: str) -> bool:
    """`2월 18일`, `2/18`, `2. 18.`처럼 날짜로 적혀 있는가. `평점 3.5`의 `3.5`는 날짜가 아니다."""
    m, d = int(month), int(day)
    apart = rf"0?{m}\s*월\s*0?{d}|0?{m}/0?{d}|0?{m}\.\s+0?{d}|0?{m}\.0?{d}\."
    starts = r"(?:(?<![\d./])|(?<=20\d\d\.)|(?<=20\d\d\.\s))"  # `2027.1.13.`의 1월 13일
    return re.search(rf"{starts}(?:{apart})(?!\d)", source) is not None


_TWO_SAY_DIFFERENT = re.compile(r"(?:다르|달라|상이|다름)[^.]{0,8}확인\s*필요")
_SCORE_BEFORE = re.compile(r"(?:평점|평균|평량|성적|학점|점수|GPA)[^\d\n]{0,8}$", re.I)


def _without_days(text: str, source: str) -> str:
    """원문에 적힌 날짜를 뺀다. 남은 `3.5`만 소수로 본다."""

    def drop(found: re.Match[str]) -> str:
        if _SCORE_BEFORE.search(found.string[: found.start()]):  # `최저 평점은 3.5. 이수자는`
            return found[0]
        month, day = (part for part in found.groups() if part)
        return " " if _day_written(month, day, source) else found[0]

    return _DOTTED_DAY.sub(drop, _LAST_DAY.sub(drop, text))


def _soften_split_lists(found: list[Condition]) -> list[Condition]:
    """`2, 3학년`을 조건 둘로 나눠 답하면 둘 다 맞아야 하게 된다. 그때는 안 된다고 하지 않는다."""
    must = [c for c in found if c.role is Role.MUST and c.values]
    said = {(c.program, c.about, frozenset(c.values)) for c in must}
    kinds = [(program, about) for program, about, _ in said]
    split = {kind for kind in kinds if kinds.count(kind) > 1}
    return [
        replace(c, is_sure=False) if c in must and (c.program, c.about) in split else c
        for c in found
    ]


def _dicts(raw: object) -> list[dict]:
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _said(item: dict) -> str:
    """버린 말을 관리자에게 보일 만큼만 남긴다."""
    return " ".join(str(item.get("text") or "").split())[:60]


def _plain_days(text: str) -> str:
    """`2027.01.04~01.08`을 `27.1.4~1.8`로. 글마다 다르게 적힌 날을 같은 모양으로 맞춘다."""
    short = re.sub(r"(?<!\d)20(\d\d)(?=\.\d)", r"\1", text)
    return re.sub(r"(?<=[.~])0(?=\d)", "", short).rstrip("~ ")


def _short(raw: object, limit: int = TEXT_LIMIT) -> str:
    """칸에 들어갈 길이만 받는다. 긴 것은 자르면 뜻이 바뀌어 버린다."""
    given = " ".join(str(raw or "").split())
    text = _MASKED.sub("", _MASKED_SENT.sub("이메일로", given)).strip()
    if len(text) > limit or (text != given and _ONLY_A_LABEL.match(text)):
        return ""
    return text


def _is_about_now(when: object, written: str) -> bool:
    """AI가 지금이라고 해도 다음 학기 이야기가 섞여 있으면 믿지 않는다."""
    return when == "now" and ("현재" in written or not talks_about_later(written))


def _program_named(name: str, programs: tuple[Program, ...]) -> str | None:
    """`생활비 장학`을 `생활비`로 알아본다. 하나로 정해지지 않으면 None."""
    name = name.strip()
    if not name:
        return ""
    names = [p.name for p in programs]
    if name[:NAME_LIMIT] in names:
        return name[:NAME_LIMIT]
    near = [n for n in names if n in name or name in n]
    return near[0] if len(near) == 1 else None


def _checked_values(about: About, role: Role, raw: object, quote: str) -> tuple[str, ...]:
    """견줄 값은 인용에 적힌 것 전부와 같아야 한다. 아니면 비워서 견주지 않는다."""
    values = tuple(dict.fromkeys(str(v).strip() for v in raw)) if isinstance(raw, list) else ()
    if not values or role is Role.EXCEPTION:
        return ()
    if role is Role.EXCLUDE:
        return values if about is About.STATUS and _shut_out(values, quote) else ()
    if _OTHER_WAYS.search(quote):
        return ()
    if about is About.GRADE:
        plain = set(values) == _grades_written(quote) and not _NOT_JUST_GRADE.search(quote)
        return values if plain else ()
    if about is About.STATUS:
        named = {name for name, word in _STATUS_WORDS.items() if word.search(quote)}
        quote = _ONLY_THEM.sub("", quote)
        too_early = GRADUATE in named and _NOT_YET_GRADUATE.search(quote)
        wider = ENROLLED not in named and _EVERYONE.search(quote)
        planning = named == {ON_LEAVE} and not _ON_LEAVE_NOW.search(quote)
        plain = set(values) == named and not (too_early or wider or planning)
        return values if plain else ()
    if about is About.MAJOR:
        meant = _narrowest(known_majors(values), quote)
        majors = tuple(n for n in known_majors(values) if n in meant)
        return majors if majors and set(majors) == _majors_written(quote) else ()
    return ()


def _status_written(text: str) -> set[str] | None:
    """글에 적힌 재학 상태. 다른 사람까지 받는다는 말이 있으면 견줄 수 없어 None."""
    if _EVERYONE.search(_ONLY_THEM.sub("", text)):
        return None
    return {name for name, word in _STATUS_WORDS.items() if word.search(text)}


def _shut_out(values: tuple[str, ...], quote: str) -> bool:
    """`휴학생 제외`처럼 그 말 바로 뒤에서 막는가. 재학생을 막는다는 답은 믿지 않는다."""
    return all(
        v in (ON_LEAVE, GRADUATE) and re.search(_STATUS_WORDS[v].pattern + _SHUT_OUT, quote)
        for v in values
    ) and not _NOT_EVERY_LEAVE.search(re.sub(r"불\s*가능", "", quote))


def _majors_written(quote: str) -> set[str] | None:
    """인용에 적힌 학과와 단과대학. 우리 학교 것이 아닌 이름이 섞였으면 견줄 수 없어 None."""
    found = {*departments_named(quote), *_COLLEGES.findall(quote)}
    # `전공 교육과정`의 전공은 어느 학과를 가리키지 않는다
    named = set(_MAJOR_LIKE.findall(quote)) - {"전공", "학과", "학부", "대학"}
    others = [word for word in named if not any(f in word for f in found)]
    return None if others else _narrowest(found, quote)


def _narrowest(names: Iterable[str], quote: str) -> set[str]:
    """`인공지능융합대학 소프트웨어학부`처럼 바로 이어 적은 단과대학은 학과의 소속이라 뺀다.

    `공과대학 재학생(건축학과는 5학년까지)`의 공과대학은 그대로 대상이다.
    """
    found = set(names)

    def only_tells_where(college: str) -> bool:
        inside = [re.escape(d) for d in COLLEGES_AND_DEPARTMENTS.get(college, ()) if d in found]
        alone = rf"{re.escape(college)}(?!\s*(?:{'|'.join(inside)}))"
        return bool(inside) and re.search(alone, quote) is None

    return {n for n in found if not only_tells_where(n)}


def _grades_written(text: str) -> set[str]:
    """글에 적힌 학년. `2~4학년`, `1, 2학년`, `3학년 이상`을 모두 편다."""
    found: set[str] = set()
    for low, high in _GRADES.findall(text):
        found |= {str(g) for g in range(int(low), int(high or low) + 1)}
    for low in _AND_UP.findall(text):
        found |= {str(g) for g in range(int(low), 5)}
    return found


# 조건의 종류마다: 글에서 같은 종류의 값을 읽는 법과, 그 조건에서 뜻을 바꾸지 않는 말
_WRITTEN: dict[About, Callable[[str], set[str] | None]] = {
    About.GRADE: _grades_written,
    About.STATUS: _status_written,
    About.MAJOR: _majors_written,
}
_OUR_MAJORS = "|".join(
    sorted(
        {*COLLEGES_AND_DEPARTMENTS, *(d for ds in COLLEGES_AND_DEPARTMENTS.values() for d in ds)},
        key=len,
        reverse=True,
    )
)
_EXTRA = {
    About.GRADE: rf"{_OUR_MAJORS}|학부생?|[1-6](?:\s*[~∼～–-]\s*[1-6])?\s*(?:학년)?|학년|[~∼～–-]",
    About.STATUS: r"휴학\s*중|휴학생|휴학|학부생?|등록생",
    About.MAJOR: rf"{_OUR_MAJORS}|전체|[1-6](?:\s*[~∼～–-]\s*[1-6])?\s*학년|학부생",
}
_GRADUATE_WORDS = r"일반\s*대학원|대학원생?|석[·・/]?박사?|석사|박사|과정생?|수료생"
_SHUT_OUT_WORDS = (
    r"휴학\s*중|휴학생|휴학|대학원생?|수료생|졸업생|제적생|자퇴생|제외"
    r"|불\s*가능?|할\s*수\s*없(?:음|습니다)|안\s*됨"
)


def _grades_for_all(must: list[Condition]) -> tuple[int, ...]:
    """프로그램을 가리지 않고 모두에게 거는 학년 조건."""
    for c in must:
        if c.about is About.GRADE and c.role is Role.MUST and not c.program:
            return tuple(sorted(int(v) for v in c.values if int(v) <= 4))
    return ()


def _only_graduates(condition: Condition) -> bool:
    return (
        condition.is_sure
        and condition.about is About.STATUS
        and condition.role is Role.MUST
        and condition.is_now
        and not condition.program
        and set(condition.values) == {GRADUATE}
    )
