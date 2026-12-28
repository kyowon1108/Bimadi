"""마감 이름을 화면에 맞게 줄인다."""

from __future__ import annotations

import re
from dataclasses import replace

from app.domain.deadline_audience import DAILY_HOURS
from app.domain.notice import DeadlineKind, DeadlineSpec

PLAIN_LABEL = {
    DeadlineKind.APPLY: "신청",
    DeadlineKind.DOCUMENT: "서류 제출",
    DeadlineKind.RESULT: "발표",
    DeadlineKind.EVENT: "일정",
}


SHORT_NAME = 20
FULL_NAME = 48

_ASIDE = re.compile(r"^(.*?)\s*\(((?:[^()]|\([^()]*\))+)\)\s*$")
_A_DAY = (
    r"(?<![\d.])(?:20\d\d\s*[.년/]\s*)?(?:1[0-2]|0?[1-9])\s*[./월]\s*(?:3[01]|[12]\d|0?[1-9])(?!\d)"
    r"\s*+(?:일|\.)?+(?:\s*\([월화수목금토일]\))?+"
    # `2.5배수`와 `2/3 환불`은 날이 아니고, `2.23. 이후 복학생`의 날은 누구인지를 말한다
    r"(?!\s*(?:배|점|학점|%|명|만|시간|이상|이하|미만|이후|이전|환불|환급|반환|감면|경과))"
)
_HAS_A_DAY = re.compile(rf"{_A_DAY}|까지")
_DAYS = re.compile(
    rf"{_A_DAY}(?:\s*[~∼～–-]\s*(?:{_A_DAY}|\d{{1,2}}(?![\d:]|\s*(?:학년|명|시))\s*일?))?"
)
# 날에 딸린 말. 날을 떼면 함께 뗀다
_WITH_A_DAY = re.compile(
    r"(?:오전|오후)?\s*\d{1,2}\s*(?::\s*\d\d|시(?!간)(?:\s*\d+\s*분)?)(?:까지|부터)?"
    r"|[월화수목금토일]요일|양일\s*중|중\s*(?:선택|택\s*\d|하루|하나)|택\s*\d|(?<![가-힣])(?:선택|까지|부터|예정|개최|진행|마감)(?![가-힣])"
)
_VAGUE = frozenset({"", "신청", "접수", "모집", "지원", "참가자", "참가", "우편", "온라인"})


def _without_the_day(text: str) -> str:
    """괄호에 적힌 날은 옆 칸에 있으니 뺀다. `수강신청(1학년 2.10)`의 1학년은 남긴다."""
    found = _ASIDE.match(text)
    if found is None or not _DAYS.search(found[2]):
        return text
    what = found[1].strip()
    left = _WITH_A_DAY.sub(" ", _DAYS.sub(" ", found[2]))
    who = " ".join(left.split()).strip(" ,~∼～–-·/.:;")
    if not who:
        return what
    return f"{who} {what}" if what in _VAGUE else f"{what}({who})"


def short_deadline_label(text: str, kind: DeadlineKind) -> str:
    """마감 이름을 줄인다. 날짜가 섞였거나 뜻이 없으면 기본 이름을 쓴다."""
    text = _without_the_day(text)
    short = re.sub(r"\s*(?:접수|신청)?\s*(?:기간)?\s*(?:마감|종료|기한|기간)$", "", text).strip(
        " :·"
    )
    if kind.is_actionable and re.search(r"(?:신청|접수)\s*마감$", text) and short.endswith("차"):
        short = f"{short} 신청"
    if len(short) > SHORT_NAME:
        short = re.sub(r"\s*\([^)]*\)$", "", short)
    if short in _VAGUE or len(short) > SHORT_NAME or _HAS_A_DAY.search(short):
        return PLAIN_LABEL[kind]
    return short


_DETAIL = re.compile(r"^(.*?)\s*\(([^()]+)\)\s*$")


def _full_name(text: str) -> str:
    """줄이지 않은 이름. 날짜가 섞였으면 비운다."""
    if len(text) <= SHORT_NAME or _HAS_A_DAY.search(text):
        return ""
    return text if len(text) <= FULL_NAME else text[: FULL_NAME + 1].rsplit(" ", 1)[0]


def distinct_labels(said: list[str], kinds: list[DeadlineKind]) -> list[str]:
    """줄인 이름이 겹치면 괄호에 적힌 대상을 앞에 붙인다. `1차 발표` 셋은 누구 것인지 모른다.

    지킬 날이 여럿이면 길다고 `신청`으로 줄이지 않는다. 어느 단과대학의 날인지가 사라진다.
    날마다 여는 시각은 이름을 줄인 뒤에 다시 붙인다.
    """
    hours = [found[1].strip() if (found := DAILY_HOURS.search(text)) else "" for text in said]
    said = [_without_the_day(DAILY_HOURS.sub("", text)) for text in said]
    has_many = sum(kind.is_actionable for kind in kinds) > 1
    short = [short_deadline_label(text, kind) for text, kind in zip(said, kinds, strict=True)]

    def told_apart(place: int) -> str:
        label = short[place]
        same = {said[n] for n, other in enumerate(short) if other == label}
        found = _DETAIL.match(said[place])
        if len(same) < 2 or found is None:
            # `일정`만 남으면 무슨 날인지 알 수 없다. 하나뿐이어도 줄이지 않는다
            is_event = kinds[place] is DeadlineKind.EVENT
            is_flat = label == PLAIN_LABEL[kinds[place]] and (has_many or is_event or len(same) > 1)
            return (_full_name(said[place].strip()) if is_flat else "") or label
        what, detail = found.group(1).strip(), found.group(2).strip()
        # `의장병 제외 1차 발표`는 무엇이 빠지는지 헷갈린다
        named = f"{what}({detail})" if "제외" in detail else f"{detail} {what or label}"
        return named[:48]

    names = [told_apart(place) for place in range(len(said))]
    return [
        f"{name}({open_at})" if open_at else name
        for name, open_at in zip(names, hours, strict=True)
    ]


_FIRST_STEP = re.compile(r"학과|학부|추천")
_ANY_SUBMIT = re.compile(r"학과|학부|추천|서류|이메일")
_SENT_BY_DEPARTMENT = re.compile(
    r"(?:학과|학부)\s*(?:사무실|이메일|로|에)(?![^.\n]{0,12}(?:관계|상관|무관|문의))[^.\n]{0,24}제출"
    r"|교학팀[^.\n]{0,12}제출"
)
_OBJECTION = re.compile(r"이의\s*(?:신청|제기)")
_NEXT_STEP = re.compile(r"우편|재단")
_NATIONAL = "국가장학금"
_ORDERED = re.compile(r"→[^→]*(?:우편|재단)")


def _as_deadline(label: str) -> str:
    return f"{label} 마감" if re.search(r"(?:신청|제출|접수)$", label) else f"{label} 신청 마감"


def own_deadlines(title: str, deadlines: tuple[DeadlineSpec, ...]) -> tuple[DeadlineSpec, ...]:
    """교내장학금 공지가 참고로 적은 국가장학금 날짜는 그 공지의 신청 마감이 아니다.

    그대로 두면 끝난 교내장학금이 국가장학금 마감까지 열린 것으로 보인다.
    """

    def cited(d: DeadlineSpec) -> bool:
        return d.kind.is_actionable and _NATIONAL in d.label

    about_it = _NATIONAL in title.replace(" ", "") or "한국장학재단" in title
    if about_it or not any(cited(d) for d in deadlines):
        return deadlines
    has_own = any(d.kind is DeadlineKind.APPLY and not cited(d) for d in deadlines)
    if not has_own and "지급" not in title:
        return deadlines  # 그 날짜뿐이면 알려야 할 마감일 수 있다
    return tuple(
        # 이름만 두면 지급일이나 발표일로 읽힌다
        replace(d, kind=DeadlineKind.EVENT, label=_as_deadline(d.label)) if cited(d) else d
        for d in deadlines
    )


TAKES_BACK = re.compile(r"취소|철회|환불")
# 그 자체가 따로 있는 학사 절차. 장학금 공지가 `복학 신청 ~2.1`이라고 함께 적는다
_PROCEDURE = re.compile(r"(복학|휴학)\s*신청")
_APPLYING = re.compile(
    r"신청|접수|제출|지원|등록|납부|참여|참가|이수|응모|모집|추천|예약|응시|신고|정정|포기|마감|투표|설문"
)
_FOR_SOME = re.compile(r"학년|대학|학과|학부|학생|전공")
# 표의 한 칸이 `2/3 환불`뿐인 줄. `참가비 30만원(불참 시 환불 불가)`는 신청하는 날의 조건이다
_REFUND_ROW = re.compile(r"(?:^|[|\n])\s*(\d\s*/\s*\d)\s*환불\s*(?=$|[|\n])")
_OPENS = re.compile(r"신청|접수|모집|지원|제출|응모|등록|납부")


def _refund_named_apply(d: DeadlineSpec) -> str:
    """이름은 `신청`뿐인데 근거가 환불 표의 한 줄이면 그 몫. 아니면 비운다."""
    found = _REFUND_ROW.search(d.evidence_quote)
    if found is None or d.label not in PLAIN_LABEL.values() or _OPENS.search(d.evidence_quote):
        return ""
    return f"{found[1]} 환불"


def without_other_days(title: str, deadlines: tuple[DeadlineSpec, ...]) -> tuple[DeadlineSpec, ...]:
    """제 신청 마감이 따로 있으면 취소·환불하는 날, 다른 절차의 날, 신청이라는 말이 없는 날은 일정.

    그대로 두면 신청이 끝난 공지가 그날까지 열린 것으로 보인다. 그것뿐인 공지는 건드리지 않는다.
    """

    def is_aside(d: DeadlineSpec) -> bool:
        if TAKES_BACK.search(d.label):
            return not TAKES_BACK.search(title)
        other = _PROCEDURE.search(d.label)
        return other is not None and other[1] not in title

    if not TAKES_BACK.search(title):
        deadlines = tuple(
            replace(d, label=name) if (name := _refund_named_apply(d)) else d for d in deadlines
        )
    days = [d for d in deadlines if d.kind.is_actionable]
    own = [d for d in days if not is_aside(d) and _APPLYING.search(d.label)]
    if not own:
        return deadlines
    last = max(d.ends_at[:10] for d in own)

    def is_other(d: DeadlineSpec) -> bool:
        if not d.kind.is_actionable:
            return False
        unnamed = not _APPLYING.search(d.label) and not _FOR_SOME.search(d.label)
        is_late = d.kind is DeadlineKind.APPLY and d.ends_at[:10] > last
        return is_aside(d) or (unnamed and is_late)

    return tuple(replace(d, kind=DeadlineKind.EVENT) if is_other(d) else d for d in deadlines)


def settle_steps(
    deadlines: tuple[DeadlineSpec, ...], apply_method: str = ""
) -> tuple[DeadlineSpec, ...]:
    """학과에 먼저 내고 재단에 보내는 공지는 학과 마감이 끝나면 더 신청할 수 없다.

    이메일이나 우편 가운데 하나를 고르는 공지는 건드리지 않는다. 순서가 분명할 때만 바꾼다.
    뽑힌 뒤의 이의신청도 신청 마감이 아니다. 이의신청만 알리는 공지에서는 그것이 마감이다.
    """
    if any(d.kind.is_actionable and not _OBJECTION.search(d.label) for d in deadlines):
        deadlines = tuple(
            replace(d, kind=DeadlineKind.EVENT)
            if d.kind.is_actionable and _OBJECTION.search(d.label)
            else d
            for d in deadlines
        )
    if not any(d.kind.is_actionable and _NEXT_STEP.search(d.label) for d in deadlines):
        return deadlines
    in_order = _ORDERED.search(apply_method)
    if not in_order and re.search(r"또는|혹은|중\s*(?:하나|택)|택\s*1|선택", apply_method):
        return deadlines
    ordered = in_order or re.search(r"학과\s*사무실|학과\s*제출", apply_method)
    first_step = _ANY_SUBMIT if ordered else _FIRST_STEP
    next_step = _NEXT_STEP if ordered else re.compile("재단")
    first = [
        d.ends_at[:10]
        for d in deadlines
        if d.kind.is_actionable
        and (first_step.search(d.label) or _SENT_BY_DEPARTMENT.search(d.evidence_quote))
        and not next_step.search(d.label)
    ]
    if not first:
        return deadlines
    return tuple(
        replace(d, kind=DeadlineKind.EVENT)
        if d.kind.is_actionable and next_step.search(d.label) and d.ends_at[:10] > min(first)
        else d
        for d in deadlines
    )
