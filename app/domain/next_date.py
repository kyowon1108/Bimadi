"""답의 날짜 자리에 넣을 다음 학기의 날. 공고의 원문에서 그대로 확인되는 것만 고른다.

상황이 날짜를 찾는 규칙(`When`)을 그대로 쓰고 새 짝짓기를 만들지 않는다. 하나라도 분명하지 않으면
채우지 않고 까닭을 돌려준다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

from app.domain.deadline_audience import tight
from app.domain.deadline_label import TAKES_BACK
from app.domain.notice import DeadlineSpec, Notice
from app.domain.notice_audience import is_for_most_students
from app.domain.periods import When
from app.domain.series import is_call
from app.domain.term import Term
from app.domain.written_date import date_appears_in_text

HEADQUARTERS = "kw-notice"
EXPECTED_BY = {1: (1, 1), 2: (7, 1)}  # 이날까지 그 학기의 공고가 없으면 제목이 바뀐 것일 수 있다
# 보통 학생의 날이 아니다. `월반복학 신청`에는 `복학 신청`이 들어 있다
_OTHERS = re.compile(r"월반|유급|졸업불가|외국인|유학생|대학원|편입|신입|재입학|추가")
_TERM_WORDS = re.compile(r"20\d{2}학년도|20\d{2}-?[12]?|제?[12]학기|\d{4}년")
_CHANGED = re.compile(r"연장|변경|정정|수정|연기")
# 날을 확정하지 않은 말
_NOT_FIXED = re.compile(r"예정(?!학기)|변[경동]될수|바뀔수|추후|미정|잠정")
_GENERIC = frozenset({"일정", "신청", "신고", "안내", "공고", "기간"})
_YEAR = re.compile(r"(?<!\d)20\d{2}(?!\d)")
_NOT_LETTER = re.compile(r"[\W_]+")
_DAY = re.compile(r"(?<!\d)(?:20\d{2}\s*[./년-]\s*)?\d{1,2}\s*[./월-]\s*\d{1,2}(?!\d)")
_LEAVE_OR_RETURN = re.compile(r"[휴복]\s*학")


@dataclass(frozen=True, slots=True)
class NextDate:
    """공고 하나에서 확인한 기간."""

    term: Term
    starts_on: date
    ends_on: date
    notice_id: str = ""
    title: str = ""
    url: str = ""
    posted_at: str = ""

    def write(self, line: str) -> str:
        """`{term}`과 날짜 자리를 채운 글. 답마다 날짜를 적는 꼴이 달라 자리의 이름도 여럿이다."""
        a, b = self.starts_on, self.ends_on
        same_year, same_month = a.year == b.year, (a.year, a.month) == (b.year, b.month)
        until_dots = f"{b.month}.{b.day}." if same_year else f"{b.year}.{b.month}.{b.day}."
        start, end = f"{a.month}월 {a.day}일", f"{b.month}월 {b.day}일"
        full_end = end if same_year else f"{b.year}년 {end}"
        return line.format(
            term=f"{self.term.year}학년도 {self.term.half}학기",
            dots=f"{a.year}.{a.month}.{a.day}.~{until_dots}",
            days=f"{a.year}년 {start}~{f'{b.day}일' if same_month else full_end}",
            from_until=f"{start}부터 {full_end}까지",
            short=f"{start}~{full_end}",
        )


@dataclass(frozen=True, slots=True)
class Unsure:
    """채우지 않은 까닭. 공고를 아예 찾지 못했으면 `notice_id`가 비어 있다."""

    notice_id: str
    title: str
    posted_at: str
    why: str


def next_date(
    rule: When,
    after: Term,
    notices: Iterable[Notice],
    today: date,
    source: Callable[[Notice], str],
) -> NextDate | Unsure | None:
    """`after`보다 나중 학기의 공고에서 찾은 기간. 새 공고가 없거나 그 기간이 지났으면 None.

    `source`는 첨부와 그림까지 다 읽은 공지의 원문을 준다. 다 읽지 않았으면 빈 글자다.
    """
    ours = [n for n in notices if n.source_board == HEADQUARTERS and is_for_most_students(n)]
    found = [
        (term, n)
        for n in ours
        if rule.cites(n.title)
        and not _OTHERS.search(n.title)
        and (term := Term.named_in(n.title)) is not None
        and _order(term) > _order(after)
        and is_call(n.title)
    ]
    if missing := _missing(rule, max((t for t, _ in found), key=_order, default=after), today):
        return missing
    if not found:
        return None
    latest = max(_order(t) for t, _ in found)
    same = [(t, n) for t, n in found if _order(t) == latest]
    term, notice = max(same, key=lambda x: x[1].posted_at)

    def unsure(why: str) -> Unsure:
        return Unsure(notice.id, notice.title, notice.posted_at[:10], why)

    if len(same) > 1:
        return unsure("같은 학기 공고 둘 이상")
    if notice.eligibility.ended_quote:
        return unsure("조기 마감 공고")
    days = _candidates(rule, notice)
    if len(days) != 1 or not _is_plain(rule, notice, days[0].label):
        return unsure("해당 마감 둘 이상" if len(days) > 1 else "해당 마감 없음")
    [day] = days
    starts_on, ends_on = _date(day.starts_at), _date(day.ends_at)
    if ends_on is not None and notice.posted_at[:10] <= ends_on.isoformat() < today.isoformat():
        return None  # 그 기간도 지났다. 못 채웠어도 이제 손댈 것이 없다
    if _changed_later(rule, notice, term, ours):
        return unsure("이후 변경 공고 있음")
    text = source(notice)
    if not text:
        return unsure("공고 분석 미완료")
    if why := _doubt(day, notice, term, text) or _other_line(rule, notice, day):
        return unsure(why)
    assert starts_on is not None and ends_on is not None
    return NextDate(
        term, starts_on, ends_on, notice.id, notice.title, notice.source_url, notice.posted_at[:10]
    )


def _order(term: Term) -> tuple[int, int]:
    return term.year, term.half


def _words(rule: When) -> set[str]:
    """이 규칙이 말하는 절차. `휴학 일정`과 `일반휴학`에서 `휴학`, `일반휴학`."""
    said = " ".join(f"{w.notice} {w.deadline}" for w in rule.chain())
    return set(re.findall(r"[가-힣]{2,}", said)) - _GENERIC


def _missing(rule: When, known: Term, today: date) -> Unsure | None:
    """올 때가 지났는데 이번 학기의 공고를 찾지 못했다. 제목이 달라지면 조용히 빈 채로 남는다."""
    now = Term.at(today)
    due = date(now.year, *EXPECTED_BY[now.half])
    if _order(known) >= _order(now) or today < due:
        return None
    title = f"{now.year}학년도 {now.half}학기 {rule.notice}"
    return Unsure("", title, due.isoformat(), "공고 없음")


def _changed_later(rule: When, used: Notice, term: Term, notices: Iterable[Notice]) -> bool:
    """쓰려는 공고 뒤에 같은 절차의 연장이나 변경을 알린 글이 있다."""
    words = _words(rule)
    return any(
        n.id != used.id
        and n.posted_at[:10] >= used.posted_at[:10]
        and _CHANGED.search(n.title)
        and any(word in n.title for word in words)
        and Term.named_in(n.title) in (None, term)
        for n in notices
    )


def _candidates(rule: When, notice: Notice) -> list[DeadlineSpec]:
    """같은 절차의 신청 마감. 이름이 조금 달라도 모두 센다. 하나가 아니면 어느 것인지 모른다."""
    cores = {
        core
        for w in rule.chain()
        if w.in_notice(notice.title)
        for core in re.findall(r"[가-힣]{2,}", w.deadline)
        if core not in _GENERIC
    }
    return [
        d
        for d in notice.actionable_deadlines()
        if not _OTHERS.search(d.label)
        and any(re.search(f"{core}(?!생)", tight(d.label)) for core in cores)
    ]


def _is_plain(rule: When, notice: Notice, label: str) -> bool:
    """찾는 말로 시작하는 이름. 앞에 다른 말이 붙으면 다른 사람의 날일 수 있다."""
    said = _TERM_WORDS.sub("", tight(label))
    return any(
        w.in_notice(notice.title) and w.names(label) and re.match(tight(w.deadline), said)
        for w in rule.chain()
    )


def _other_line(rule: When, notice: Notice, day: DeadlineSpec) -> str:
    """표의 다른 줄에서 온 날이면 그 까닭. 첫 날짜 앞에 찾는 절차의 이름이 있어야 한다.

    군입휴학 줄의 `※`에도 `일반휴학 후 신청`이 있어 근거 어디엔가 그 말이 있는 것으로는 모자란다.
    """
    quote = day.evidence_quote
    days = list(_DAY.finditer(quote))
    period = quote[days[0].start() : days[1].end() if days[1:] else None] if days else ""
    if not days or not (
        date_appears_in_text(day.starts_at or "", days[0][0])
        and date_appears_in_text(day.ends_at, period)
    ):
        return "근거 문장의 기간 불분명"
    head = quote[: days[0].start()]
    if not (_OTHERS.search(head) or TAKES_BACK.search(head)):
        for name in (_spaced(w.deadline) for w in rule.chain() if w.in_notice(notice.title)):
            rest, count = re.subn(rf"(?<![가-힣]){name}", "", head)
            if count and not _LEAVE_OR_RETURN.search(rest):
                return ""
    return "근거 문장이 다른 절차"


def _spaced(name: str) -> str:
    """`일반휴학`으로 `일반 휴학`도 찾는 정규식."""
    return re.sub(r"(?<=[가-힣])\s*(?=[가-힣])", r"\\s*", name)


def _date(raw: str | None) -> date | None:
    try:
        return date.fromisoformat((raw or "")[:10])
    except ValueError:
        return None


def _doubt(day: DeadlineSpec, notice: Notice, term: Term, text: str) -> str:
    """이 마감을 그대로 옮기면 안 되는 까닭. 없으면 빈 글자."""
    starts_on, ends_on = _date(day.starts_at), _date(day.ends_at)
    if starts_on is None or ends_on is None:
        return "시작일 또는 종료일 없음"
    if day.from_image or not _is_in(day.evidence_quote, text):
        return "근거 문장 원문에 없음"
    ends = starts_on, ends_on
    if not all(date_appears_in_text(d.isoformat(), day.evidence_quote) for d in ends):
        return "근거 문장에 날짜 없음"
    if not _is_fixed(day.evidence_quote, text):
        return "미확정 일정"
    if not {int(y) for y in _YEAR.findall(day.evidence_quote)} <= {d.year for d in ends}:
        return "근거 문장의 연도 불일치"
    posted = _date(notice.posted_at)
    if not (posted is None or posted <= ends_on) or starts_on > ends_on:
        return "날짜 순서 오류"
    if not term.starts_on <= starts_on.isoformat() <= ends_on.isoformat() <= term.ends_on:
        return "해당 학기 밖 날짜"
    return ""


def _is_fixed(quote: str, text: str) -> bool:
    """근거 문장, 그 줄의 나머지, 바로 아래의 `※`에 날이 바뀔 수 있다는 말이 없다."""
    said = _NOT_LETTER.sub("", quote)
    letters = [(at, c) for at, c in enumerate(text) if not _NOT_LETTER.match(c)]
    start = "".join(c for _, c in letters).find(said)
    last = letters[start + len(said) - 1][0]
    rest, *below = text[last + 1 :].split("\n", 2)
    if below and below[0].lstrip().startswith("※"):
        rest += below[0]
    return _NOT_FIXED.search(said + _NOT_LETTER.sub("", rest)) is None


def _is_in(quote: str, text: str) -> bool:
    """표를 옮긴 글은 칸 사이의 표시가 달라 글자와 숫자만 견준다."""
    said = _NOT_LETTER.sub("", quote)
    return bool(said) and said in _NOT_LETTER.sub("", text)
