"""순수 공지·다중 마감·첨부파일·자격 도메인 모델."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from enum import StrEnum
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from app.domain.blocking_duty import (
    blocks_applying,
    closes_the_counter,
    is_told_by,
    repeats,
    tells_closing,
)
from app.domain.card_line import card_line
from app.domain.deadline_audience import (
    is_for,
    is_for_few,
    is_others_turn,
    is_same_people,
    label_fits_grade,
    leaves_out_college,
    my_names,
    names_people,
    some_grades,
)
from app.domain.deadline_text import due_text
from app.domain.eligibility import EligibilityCriteria, EligibilityJudge, Fit, Slot
from app.domain.mail_address import hide_in_fact
from app.domain.majors import names_major, runs_major
from app.domain.plain_words import undot
from app.domain.spam import looks_like_ad

if TYPE_CHECKING:
    from app.domain.deadline_ledger import Known, Ledger
    from app.domain.student import BookmarkItem, PickedDeadline, StudentProfile


REUSED_AFTER_DAYS = 180
# `14:00부터`는 그날 시작하는 때일 뿐이다
_OPEN_ENDED = re.compile(r"(?<!:\d\d)(?<!시)(?<!분)\s?부터(?![^\n]*(?:까지|[~∼～]))")
_RUNS_UNTIL = re.compile(r"까지\s*(?:만\s*)?(?:정상\s*)?(?:운영|영업|이용)")


def posted_day(posted_at: str, updated_at: str) -> str:
    """올린 날. 몇 해 전 글을 고쳐 새 공지로 다시 쓴 것은 고친 날이다."""
    try:
        posted = datetime.fromisoformat(posted_at[:10])
        updated = datetime.fromisoformat(updated_at[:10])
    except ValueError:
        return posted_at
    return updated_at if (updated - posted).days > REUSED_AFTER_DAYS else posted_at


class NoticePurpose(StrEnum):
    """학생의 행동 목적 기준 분류."""

    MONEY = "money"
    EXPERIENCE = "experience"
    ACADEMIC = "academic"
    CAREER = "career"
    GLOBAL = "global"
    LIFE = "life"

    @property
    def label(self) -> str:
        return {
            NoticePurpose.MONEY: "장학금",
            NoticePurpose.EXPERIENCE: "공모전, 활동",
            NoticePurpose.ACADEMIC: "학사",
            NoticePurpose.CAREER: "인턴, 취업",
            NoticePurpose.GLOBAL: "해외",
            NoticePurpose.LIFE: "생활",
        }[self]


class DeadlineKind(StrEnum):
    """날짜의 성격. APPLY와 DOCUMENT만 마감으로 보고 달력에 넣는다."""

    APPLY = "apply"
    DOCUMENT = "document"
    RESULT = "result"
    EVENT = "event"

    @property
    def label(self) -> str:
        return {
            DeadlineKind.APPLY: "신청마감",
            DeadlineKind.DOCUMENT: "서류제출",
            DeadlineKind.RESULT: "결과발표",
            DeadlineKind.EVENT: "행사",
        }[self]

    @property
    def is_actionable(self) -> bool:
        return self in {DeadlineKind.APPLY, DeadlineKind.DOCUMENT}


class AttachmentDeliveryMode(StrEnum):
    """첨부파일 전달 방식."""

    DIRECT_REDIRECT = "direct_redirect"
    SOURCE_PAGE_SESSION = "source_page_session"


_EXTENDED = re.compile(
    r"\s*(?:\((?:추가\s*|기간\s*)?(?:연장|변경)(?:됨)?\)|(?:추가\s*|기간\s*)?연장)\s*$"
)
ALIKE = 0.4  # `1차 신청`과 `신청 마감`은 닮았고 `신청`과 `서류 제출`은 아니다


def days_apart(one: str, other: str) -> int:
    try:
        return abs((date.fromisoformat(one[:10]) - date.fromisoformat(other[:10])).days)
    except ValueError:  # 공지에 `2월 30일`처럼 없는 날이 적혀 있다
        return 9999


def plain_label(label: str) -> str:
    """`서류 제출(연장)`과 `서류 제출`, `전공·교양`과 `전공, 교양`은 같은 이름이다."""
    return _EXTENDED.sub("", undot(label)).strip()


def _as_saved(pick: PickedDeadline | Known, days: Sequence[DeadlineSpec]) -> DeadlineSpec:
    """등록할 때나 장부에 적어 둔 이름과 때.

    여는 때는 적어 두지 않는다. 같은 때에 끝나고 단과대학만 더 적힌 날이 있으면 거기서 안다. 어느
    단과대학이든 여는 때가 같을 때만이다.
    """
    opens = {
        d.starts_at
        for d in days
        if d.kind.is_actionable and d.ends_at == pick.ends_at and leaves_out_college(pick.label, d)
    }
    starts_at = opens.pop() if len(opens) == 1 else None
    return DeadlineSpec(pick.label, DeadlineKind.APPLY, pick.ends_at, starts_at)


def _unchanged(pick: PickedDeadline, known: Sequence[DeadlineSpec]) -> DeadlineSpec | None:
    """이름과 때가 그대로인 마감. 화면에 간 이름은 가운뎃점이 쉼표로 바뀌어 돌아온다."""
    at = undot(pick.label), pick.ends_at
    return next((d for d in reversed(known) if (undot(d.label), d.ends_at) == at), None)


def _of_same_people(pick: PickedDeadline, days: Sequence[DeadlineSpec]) -> list[DeadlineSpec]:
    """등록한 사람들의 날이라 옮겨도 되는 마감.

    같은 때에 끝나는 날이 남의 날로 읽히면 다른 때로도 옮기지 않는다. 등록한 이름에 단과대학이
    있거나 이름이 같은 날이 있을 때만 새 때를 믿는다.
    """
    ours = [d for d in days if is_same_people(pick.label, d, days)]
    same_end = [d for d in days if d.kind.is_actionable and d.ends_at == pick.ends_at]
    keeps_name = any(plain_label(d.label) == plain_label(pick.label) for d in ours)
    if names_people(pick.label) or keeps_name or all(d in ours for d in same_end):
        return ours
    return [d for d in ours if d.ends_at == pick.ends_at]


def _nearness(pick: PickedDeadline, d: DeadlineSpec) -> tuple[bool, bool, bool, int]:
    same_name = plain_label(d.label) == plain_label(pick.label)
    apart = days_apart(d.ends_at, pick.ends_at)
    return d.ends_at == pick.ends_at, apart == 0 and same_name, apart == 0, -apart


def _next_deadline(
    pick: PickedDeadline, free: Sequence[DeadlineSpec], now: datetime
) -> DeadlineSpec | None:
    """이름과 날이 모두 바뀌었으면 남은 신청 마감 가운데 가장 이른 것이다.

    이미 끝냈거나 지난 마감은 그렇게 짚지 않는다. 다른 마감을 한 것이 되거나, 고르지 않은 다음
    모집에 등록한 것이 된다.
    """
    from app.domain.student import end_key

    if pick.done_at or has_ended(pick.ends_at, now):
        return None
    ahead = (
        d
        for d in free
        if d.kind.is_actionable and (end := d.parse_end_datetime()) is not None and end >= now
    )
    return min(ahead, key=lambda d: end_key(d.ends_at), default=None)


def _same_deadline(pick: PickedDeadline, known: Sequence[DeadlineSpec]) -> DeadlineSpec | None:
    """끝나는 때, 이름, 날 가운데 하나라도 같은 마감. 끝낸 것은 이름이 닮아야 같은 마감이다."""
    from app.domain.deadline_label import PLAIN_LABEL, short_deadline_label

    def alike(d: DeadlineSpec) -> tuple[bool, bool, float]:
        """이름이 같은 것, 줄인 이름이 같은 것, 글자가 닮은 것 차례."""
        now, was = plain_label(d.label), plain_label(pick.label)
        short = short_deadline_label(now, d.kind)
        # 길어서 `신청`만 남은 이름끼리는 같다고 하지 않는다
        is_cut = short == PLAIN_LABEL[d.kind] and len(now) > len(short) + 4
        return (
            now == was,
            not is_cut and short == short_deadline_label(was, d.kind),
            SequenceMatcher(None, now, was).ratio(),
        )

    # 등록하는 것은 신청과 서류뿐이다. 같은 날의 설명회나 발표에 붙이지 않는다
    known = [d for d in known if d.kind.is_actionable or any(alike(d)[:2])]
    if pick.done_at:
        known = [d for d in known if any(alike(d)[:2]) or alike(d)[2] >= ALIKE]
    same_end = [d for d in known if d.ends_at == pick.ends_at]
    if same_end:
        return max(same_end, key=alike)  # 같은 때에 끝나는 신청과 서류가 따로 있다
    named = [d for d in known if any(alike(d)[:2])]
    if named:
        return max(named, key=lambda d: (alike(d), -days_apart(d.ends_at, pick.ends_at)))
    same_day = [d for d in known if d.ends_at[:10] == pick.ends_at[:10]]
    return max(same_day, key=alike, default=None)


def end_of(ends_at: str) -> datetime | None:
    """마감이 끝나는 때. 날만 적혔으면 그날의 마지막 초다. 없는 날(2월 30일)이면 None."""
    raw = ends_at.strip()
    try:
        end = datetime.fromisoformat(raw[:19])
    except ValueError:
        return None
    return end if len(raw) > 10 else end.replace(hour=23, minute=59, second=59)


def has_ended(ends_at: str, now: datetime) -> bool:
    """마감이 지났는가. 없는 날은 글자로 견준다."""
    end = end_of(ends_at)
    return end < now if end else ends_at[:10] < now.date().isoformat()


@dataclass(frozen=True, slots=True)
class DeadlineSpec:
    """대상별 개별 마감/일정 단위."""

    label: str
    kind: DeadlineKind
    ends_at: str  # YYYY-MM-DD or YYYY-MM-DDTHH:MM
    starts_at: str | None = None
    is_dept_priority: bool = False
    evidence_quote: str = ""
    from_image: bool = False
    written_on: str = ""  # 한국 시각으로 바꾼 마감이 원문에 적힌 날. 바꾸지 않았으면 비어 있다
    # 저장할 때 `deadline_ledger.carry_ids`가 붙인다. 이름과 때가 바뀌어도 번호는 그대로다
    id: str = field(default="", compare=False)
    who: tuple[str, ...] = field(default=(), compare=False)  # 누구의 날인가(`Who.words`)

    @property
    def day_in_text(self) -> str:
        """원문과 견줄 날짜."""
        return self.written_on or self.ends_at[:10]

    def parse_end_datetime(self) -> datetime | None:
        return end_of(self.ends_at)

    def has_started(self, now: datetime) -> bool:
        """시작 날짜를 모르면 끝나는 날에 하는 것으로 본다. 시각이 없으면 그날이 지나야 시작했다."""
        begin = (self.starts_at or self.ends_at).strip()
        try:
            start = datetime.fromisoformat(begin[:19])
        except ValueError:
            return False
        return start <= now if len(begin) > 10 else start.date() < now.date()

    def event_end(self) -> datetime | None:
        """행사가 끝나는 때. 시작을 모르면 적힌 시각이 시작일 수 있어 그날 끝까지로 본다."""
        end = self.parse_end_datetime()
        return end if end is None or self.starts_at else end.replace(hour=23, minute=59, second=59)

    def to_dict(self) -> dict[str, object]:
        return {
            "label": self.label,
            "kind": self.kind.value,
            "kind_label": self.kind.label,
            "is_actionable": self.kind.is_actionable,
            "starts_at": self.starts_at,
            "ends_at": self.ends_at,
            "is_dept_priority": self.is_dept_priority,
            "evidence_quote": self.evidence_quote,
            "from_image": self.from_image,
        }


# 우리가 다 읽지 못한 첨부. 요약에 없는 내용이 들어 있을 수 있어 학생이 직접 열어 본다
_UNSEEN = frozenset({"locked", "broken", "unsupported", "partly"})
# 글로 바꿀 수 있는 형식. 옛 워드(`doc`)나 달력 파일은 열지 못한다
READABLE_EXTS = frozenset({"pdf", "hwpx", "hwp", "docx", "xlsx", "pptx", "zip", "txt", "csv", "md"})
# 그림으로 붙인 파일. 공지의 그림과 함께 읽는다
PICTURE_FILE = re.compile(r"\.(?:jpe?g|png|gif|webp)$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class NoticeAttachment:
    """공지 첨부파일 메타데이터 및 추출 텍스트 미리보기."""

    id: str
    filename: str
    file_ext: str
    source_url: str
    page_url: str
    delivery_mode: AttachmentDeliveryMode = AttachmentDeliveryMode.DIRECT_REDIRECT
    is_roster_excluded: bool = False
    extracted_preview: str = ""
    read_state: str = ""  # `documents.ReadState`나 `skipped`. 아직 열지 않았으면 비어 있다

    @property
    def is_picture(self) -> bool:
        path = urlsplit(self.source_url).path
        return any(PICTURE_FILE.search(name) for name in (self.filename, path))

    @property
    def needs_look(self) -> bool:
        """우리가 읽을 수 없어 학생이 직접 열어 봐야 하는가.

        읽을 수 있지만 몫을 넘었거나 명단이라 열지 않은 것에는 붙이지 않는다.
        """
        is_closed_kind = self.file_ext.lower() not in READABLE_EXTS and not self.is_picture
        return self.read_state in _UNSEEN or is_closed_kind

    def to_dict(self, notice_id: str) -> dict[str, object]:
        return {
            "id": self.id,
            "filename": self.filename,
            "file_ext": self.file_ext.upper(),
            "delivery_mode": self.delivery_mode.value,
            "is_roster_excluded": self.is_roster_excluded,
            "extracted_preview": self.extracted_preview,
            "needs_look": self.needs_look,
            "open_url": f"/api/v1/notices/{notice_id}/attachments/{self.id}/open",
            "page_url": self.page_url,
        }


@dataclass(frozen=True, slots=True)
class NoticeImage:
    """공지 본문 포스터/안내 이미지 메타데이터."""

    id: str
    source_url: str
    alt: str = ""
    sort_order: int = 0
    is_poster: bool = False

    def to_dict(self, notice_id: str) -> dict[str, object]:
        return {
            "id": self.id,
            "alt": self.alt,
            "sort_order": self.sort_order,
            "is_poster": self.is_poster,
            "view_url": f"/api/v1/notices/{notice_id}/images/{self.id}/view",
        }


CARD_EDITION = 2  # 작은 그림을 만드는 방법이 바뀌면 올린다. 브라우저가 새 그림을 받는다
_HEAD_TAG = re.compile(r"\[([^\]]{2,60})\]")


def posted_for(department: str, title: str, profile: StudentProfile | None) -> bool:
    """내 학과나 다전공 학과, 그 단과대학이나 다전공을 맡은 사업단이 올린 글인가."""
    if profile is None:
        return False
    if department in profile.departments or runs_major(department, profile.second_department):
        return True
    if department not in profile.colleges:
        return False
    # 단과대학 게시판은 `[경영학부]`처럼 학과를 제목 앞에 적는다. 옆 학과 글이면 내 글이 아니다
    inside = " ".join(_HEAD_TAG.findall(title))
    named = {
        t for t in re.split(r"[\s/,·&]+", inside) if t.endswith(("학과", "학부")) and len(t) > 2
    }
    return not named or bool(named & set(profile.departments))


@dataclass(frozen=True, slots=True)
class MergedSourceRef:
    """중복 공지 병합 시 보존하는 원문 링크."""

    notice_id: str
    board_label: str
    title: str
    source_url: str
    posted_at: str

    def to_dict(self) -> dict[str, object]:
        return {
            "notice_id": self.notice_id,
            "board_label": self.board_label,
            "title": self.title,
            "source_url": self.source_url,
            "posted_at": self.posted_at,
        }


@dataclass(slots=True)
class Notice:
    """비마디 핵심 공지 엔티티."""

    id: str
    source_board: str
    board_label: str
    department: str
    college: str
    title: str
    summary: str
    body_text: str
    source_url: str
    posted_at: str
    updated_at: str
    purpose: NoticePurpose
    benefit_text: str = ""
    apply_method: str = ""
    apply_url: str = ""
    eligibility: EligibilityCriteria = field(default_factory=EligibilityCriteria)
    deadlines: tuple[DeadlineSpec, ...] = ()
    attachments: tuple[NoticeAttachment, ...] = ()
    images: tuple[NoticeImage, ...] = ()
    merged_sources: tuple[MergedSourceRef, ...] = ()
    confidence: float = 0.0
    is_pinned: bool = False
    is_sample: bool = False
    topics: tuple[str, ...] = ()
    content_hash: str = ""
    analysis_source: str = "rule"
    fetched_at: str = ""
    detail_fetched: bool = False
    # 마감 번호의 장부. 지금 없는 번호가 무엇이 되었는지 안다
    ledger: Ledger | None = field(default=None, compare=False, repr=False)
    # 등록을 번호로 찾는가. 꺼 두면 번호는 적기만 하고 이름과 때로 찾는다
    follows_ids: bool = field(default=True, compare=False, repr=False)

    @property
    def is_ad(self) -> bool:
        """동문 게시판 등에 올라오는 광고 글."""
        return self.analysis_source == "spam" or looks_like_ad(self.title)

    def settled_deadlines(self) -> tuple[DeadlineSpec, ...]:
        """이 공지에 신청하는 날만 마감으로 남긴다. 재단 접수일과 다른 장학금의 날은 일정이다."""
        from app.domain.deadline_label import own_deadlines, settle_steps, without_other_days
        from app.domain.deadline_steps import names_only_month, without_later_steps

        dated = tuple(
            d for d in self.deadlines if not (d.kind.is_actionable and names_only_month(d))
        )
        steps = without_later_steps(self.title, settle_steps(dated, self.apply_method))
        return without_other_days(self.title, own_deadlines(self.title, steps))

    def _month_only_deadlines(self) -> list[DeadlineSpec]:
        """달만 적힌 신청 마감. 날을 지어내지 않고 글로만 알린다."""
        from app.domain.deadline_steps import names_only_month

        return [d for d in self.deadlines if d.kind.is_actionable and names_only_month(d)]

    @property
    def benefit_line(self) -> str:
        from app.domain.benefit import amount_for_all

        return amount_for_all(self.benefit_text, self.eligibility.programs)

    def actionable_deadlines(self) -> list[DeadlineSpec]:
        return [d for d in self.settled_deadlines() if d.kind.is_actionable]

    def open_deadlines(self, now: datetime) -> list[DeadlineSpec]:
        """아직 신청할 수 있는 마감. 날짜가 남았어도 원문이 끝났다고 하면 없다."""
        if self.eligibility.ended_quote:
            return []
        return [
            d
            for d in self.actionable_deadlines()
            if (end := d.parse_end_datetime()) is not None and end >= now
        ]

    def primary_deadline_for(
        self, now: datetime, profile: StudentProfile | None = None
    ) -> DeadlineSpec | None:
        """아직 남은 마감 가운데 내 학년·학과에 맞고 가장 가까운 것."""
        actionable = self.actionable_deadlines()
        if not actionable:
            return None

        future: list[tuple[bool, bool, datetime, bool, DeadlineSpec]] = []
        mine = my_names(actionable, profile) if profile else ()
        grade = profile.grade if profile else 0
        others_left = False
        for item in actionable:
            end_dt = item.parse_end_datetime()
            if end_dt is None or end_dt < now:
                continue
            if is_others_turn(item, actionable, mine, now):
                others_left = True
                continue
            not_me = not label_fits_grade(item.label, grade) or is_for_few(item.label)
            other_dept = not is_for(item, mine)
            future.append((not_me, other_dept, end_dt, not item.is_dept_priority, item))

        if future:
            future.sort(key=lambda t: t[:4])
            return future[0][4]

        if others_left:
            return None  # 내 날은 지났고 다른 단과대학의 날만 남았다
        if not self.is_closed(now) and self._month_only_deadlines():
            return None  # 날이 적히지 않은 다음 모집이 남았다. 지난 1차를 마감으로 보이지 않는다
        # 모두 지난 경우 가장 최근 마감 반환(상세/마감됨 표시용)
        parsed = [(d.parse_end_datetime(), d) for d in actionable]
        valid = [(dt, d) for dt, d in parsed if dt is not None]
        if valid:
            valid.sort(key=lambda t: t[0], reverse=True)
            return valid[0][1]
        return actionable[0]

    def is_closed(self, now: datetime) -> bool:
        if self.eligibility.ended_quote:
            return True
        months = [end for d in self._month_only_deadlines() if (end := d.parse_end_datetime())]
        if months and max(months) >= now:
            return False  # `8. ~ 12.`처럼 달만 적힌 모집은 그 달이 끝날 때까지 열려 있다
        actionable = self.actionable_deadlines()
        if not actionable:
            return bool(months) or self._is_over_without_deadline(now)
        parsed = [d.parse_end_datetime() for d in actionable]
        valid = [dt for dt in parsed if dt is not None]
        if not valid:
            return False
        return max(valid) < now

    def closed_with_a_day_left(self, now: datetime) -> list[DeadlineSpec]:
        """신청 마감으로 읽은 날이 남았는데 그 공지의 마감이 아니라고 보아 닫은 날."""
        if self.eligibility.ended_quote or not self.is_closed(now):
            return []
        return [
            d
            for d in self.deadlines
            if d.kind.is_actionable and (end := d.parse_end_datetime()) is not None and end >= now
        ]

    def _is_over_without_deadline(self, now: datetime) -> bool:
        """신청 마감이 없는 글. 행사가 모두 끝났거나, 두 달이 지났고 앞둔 행사가 없으면 끝났다."""
        events = [d for d in self.settled_deadlines() if self._decides_the_end(d)]
        ends = [end for d in events if (end := d.event_end()) is not None]
        if ends and max(ends) < now:
            return True
        if ends and self.purpose is NoticePurpose.LIFE:
            return False  # 셔틀 중지나 단축 근무는 끝나는 날까지 알아야 한다
        is_old = self.posted_at[:10] < (now - timedelta(days=60)).strftime("%Y-%m-%d")
        return is_old and all(d.has_started(now) for d in events)

    def _decides_the_end(self, event: DeadlineSpec) -> bool:
        """이 날짜가 지나면 글이 쓸모없어지는가."""
        if _OPEN_ENDED.search(event.evidence_quote):
            return False  # `1/19(화)부터 매주`는 언제 끝나는지 적혀 있지 않다
        if _RUNS_UNTIL.search(event.evidence_quote):
            return False  # `14일까지 운영`하고 쉬는 식당은 그 뒤가 더 궁금하다
        # 모집 공지의 설명회가 끝나도 모집은 이어진다
        return "설명회" not in event.label or "설명회" in self.title

    def dday_value(self, deadline: DeadlineSpec | None, now: datetime) -> int | None:
        if deadline is None:
            return None
        end_dt = deadline.parse_end_datetime()
        if end_dt is None:
            return None
        return (end_dt.date() - now.date()).days

    def share_text(self, now: datetime) -> str:
        """링크 미리보기 설명. 카드와 같은 순서로 마감, 금액, 올린 곳을 쓴다."""
        parts: list[str] = []
        primary = self.primary_deadline_for(now)
        end = primary.parse_end_datetime() if primary else None
        if primary and self.is_closed(now):
            parts.append("마감")
        elif primary and end:
            others = len(self.open_deadlines(now))
            due = due_text(primary.starts_at, primary.ends_at, now)
            parts.append(f"{primary.label} {due} 외 {others - 1}개" if others > 1 else due)
        parts += [text for text in (self.benefit_line, self.department) if text]
        return ", ".join(parts)

    def registered_deadlines(
        self, saved: BookmarkItem, now: datetime
    ) -> list[tuple[DeadlineSpec, str]]:
        """일정에 등록한 마감들의 지금 날짜와 끝낸 때. 이른 차례다.

        공지에서 사라진 마감은 뺀다. 다만 이미 끝냈거나 지난 것, 남은 날이 누구의 것인지 달라
        옮기지 않은 것은 적어 둔 대로 남긴다.
        """
        from app.domain.student import end_key

        found: dict[tuple[str, str], tuple[DeadlineSpec, str]] = {}
        for pick, d in self.deadlines_of(saved.picks, now):
            if d is None and (pick.done_at or has_ended(pick.ends_at, now)):
                d = _as_saved(pick, self.settled_deadlines())
            if d is not None:
                known = found.get((d.label, d.ends_at), (d, ""))[1]
                done_at = min((at for at in (known, pick.done_at) if at), default="")
                found[d.label, d.ends_at] = d, done_at
        return sorted(found.values(), key=lambda x: end_key(x[0].ends_at))

    def saved_deadlines(self, saved: BookmarkItem, now: datetime) -> list[DeadlineSpec]:
        return [d for d, _ in self.registered_deadlines(saved, now)]

    def saved_deadline(self, saved: BookmarkItem, now: datetime) -> DeadlineSpec | None:
        """등록한 마감 가운데 아직 끝내지 않은 다음 것. 모두 지났거나 끝냈으면 마지막 것이다."""
        found = self.registered_deadlines(saved, now)
        ahead = (
            d
            for d, done_at in found
            if not done_at and (end := d.parse_end_datetime()) and end >= now
        )
        return next(ahead, found[-1][0] if found else None)

    def deadlines_of(
        self, picks: Sequence[PickedDeadline], now: datetime
    ) -> list[tuple[PickedDeadline, DeadlineSpec | None]]:
        """등록한 마감마다 지금 공지의 어느 것인가.

        번호를 든 등록은 번호를 따라간다. 이어지지 않으면 적어 둔 대로 둔다. 번호가 없거나 이
        공지가 모르는 번호면 이름과 때로 찾는다.

        이름과 끝나는 때가 그대로인 것이 먼저 제자리를 갖는다. 하나가 공지에서 사라졌을 때 남은
        것에 붙으면, 하지 않은 일이 끝난 것이 되거나 고르지 않은 날로 바뀐다. 다른 단과대학이나
        학년의 날로는 옮기지 않고, 옮길 곳이 그런 날뿐이면 등록할 때 적은 이름과 때를 그대로 둔다.
        """
        days = self.settled_deadlines()
        found = self._by_id(picks, days)
        found = [d or _unchanged(p, days) for p, d in zip(picks, found, strict=True)]
        free = [d for d in days if d not in found]
        ours = [[] if d else _of_same_people(p, days) for p, d in zip(picks, found, strict=True)]
        # 하나는 한 번만 짚는다. 가장 가까운 짝부터 맺어야 앞의 것이 뒤의 것 자리를 빼앗지 않는다
        while pairs := [
            (_nearness(p, d), -i, d)
            for i, p in enumerate(picks)
            if found[i] is None
            and (d := _same_deadline(p, [d for d in ours[i] if d in free])) is not None
        ]:
            _, at, d = max(pairs, key=lambda x: x[:2])
            found[-at] = d
            free.remove(d)
        for i, p in enumerate(picks):
            if found[i] is not None:
                continue
            left = [d for d in ours[i] if d in free]
            if (d := _next_deadline(p, left, now)) is not None:
                found[i] = d
                free.remove(d)
            elif len(left) == len(ours[i]):  # 다른 등록이 먼저 짚었으면 둘이 한 날로 합쳐진 것이다
                others = [d for d in days if d not in ours[i]]
                if _same_deadline(p, others) or _next_deadline(p, others, now):
                    found[i] = _as_saved(p, days)
        return list(zip(picks, found, strict=True))

    def same_deadline(self, pick: PickedDeadline) -> DeadlineSpec | None:
        """끝나는 때, 이름, 날 가운데 하나라도 같고 같은 사람들의 것인 마감."""
        days = self.settled_deadlines()
        [mine] = self._by_id([pick], days)
        if mine is not None:
            return mine if mine.id else None
        return _unchanged(pick, days) or _same_deadline(pick, _of_same_people(pick, days))

    def _by_id(
        self, picks: Sequence[PickedDeadline], days: Sequence[DeadlineSpec]
    ) -> list[DeadlineSpec | None]:
        """번호로 찾은 마감. 번호가 없거나 모르는 번호면 None이다."""
        if not self.follows_ids:
            return [None] * len(picks)
        # 등록할 때 신청 마감이던 날이다. 다시 읽어 행사가 되었다고 할 일과 알림에서 빼지 않는다
        events = {k.id for k in self.ledger.known if k.was_asked} if self.ledger else set()
        by_id = {
            d.id: replace(d, kind=DeadlineKind.APPLY) if d.id in events else d for d in days if d.id
        }
        is_done: dict[str, bool] = {}  # 번호마다 먼저 짚은 등록을 끝냈는가

        def find(p: PickedDeadline) -> DeadlineSpec | None:
            notice_id, _, deadline_id = p.deadline_id.rpartition(":")
            if notice_id != self.id:
                return None  # 다른 게시판의 사본에서 고른 것이다
            known = self.ledger.follow(deadline_id) if self.ledger else None
            now = known.id if known else deadline_id
            # 끝낸 것과 끝내지 않은 것이 한 날로 합쳐지면, 하지 않은 일이 끝난 것이 된다
            if now in by_id and is_done.setdefault(now, bool(p.done_at)) == bool(p.done_at):
                return by_id[now]
            if now in by_id and self.ledger:
                known = next((k for k in self.ledger.known if k.id == deadline_id), None)
            elif not (known and known.lost) and all(d.id != now for d in self.deadlines):
                return None  # 장부가 모르는 번호다
            return _as_saved(known, days) if known else None

        return [find(p) for p in picks]

    def numbered(self, pick: PickedDeadline) -> PickedDeadline:
        """등록하는 마감에 번호를 붙인다. 이미 있으면 그대로다. 똑같은 이름과 때로만 찾는다."""
        if self.ledger is None:
            return pick
        notice_id, _, deadline_id = pick.deadline_id.rpartition(":")
        if notice_id == self.id and self.ledger.has(deadline_id):
            return pick
        found = self.ledger.id_of(pick.label, pick.ends_at)
        return replace(pick, deadline_id=f"{self.id}:{found}") if found else pick

    def _shown_deadline(
        self, now: datetime, profile: StudentProfile | None, saved: BookmarkItem | None
    ) -> tuple[DeadlineSpec | None, bool]:
        """카드에 보일 마감과 찜 표시. 등록한 마감이 지났고 다음 모집이 남았으면 그것을 보인다."""
        primary = self.primary_deadline_for(now, profile)
        item = self.saved_deadline(saved, now) if saved else None
        end_dt = item.parse_end_datetime() if item else None
        if end_dt is not None and end_dt < now and not self.is_closed(now):
            item = None
        return item or primary, saved is not None

    def is_from(self, profile: StudentProfile | None) -> bool:
        """내 학과나 복수전공 학과, 그 단과대학이 올린 글인가."""
        return posted_for(self.department, self.title, profile)

    def fit(self, profile: StudentProfile | None, today: date) -> Fit:
        judge = EligibilityJudge(profile, today)
        fit = judge.overall(self.eligibility)
        if fit is Fit.CHECK and judge.is_shut_out_by_title(self.title, self.eligibility):
            return Fit.NO
        return fit

    def match(self, profile: StudentProfile | None, today: date) -> tuple[str, str]:
        """나에게 맞는 이유를 `(종류, 짧은 말)`로. 종류는 mine이나 grade고, 없으면 둘 다 빈 글자."""
        judge = EligibilityJudge(profile, today)
        if profile is None or self.fit(profile, today) is Fit.NO:
            return "", ""
        first = bool(profile.department) and self.department == profile.department
        if self.is_from(profile):
            if first:
                return "mine", "우리 학과"
            return "mine", "우리 단과대" if self.department == profile.college else "다전공"
        if names_major(self.title, profile.second_department):
            return "mine", "다전공"
        named = judge.named_majors(self.eligibility)
        if profile.department in named:
            return "mine", "우리 학과 대상"
        if profile.college in named:
            return "mine", "우리 단과대 대상"
        if named & {*profile.departments, *profile.colleges}:
            return "mine", "다전공 대상"
        if judge.is_for_my_grade(self.eligibility):
            return "grade", f"{profile.grade}학년 대상"
        return "", ""

    def to_summary_dict(
        self,
        now: datetime,
        profile: StudentProfile | None = None,
        match: tuple[str, str] | None = None,
        saved: BookmarkItem | None = None,
        elsewhere: bool = False,
    ) -> dict[str, object]:
        """`elsewhere`는 다른 학과나 대학원의 게시판에만 올라온 글이라는 뜻이다."""
        primary, bookmarked = self._shown_deadline(now, profile, saved)
        match_kind, match_reason = match or self.match(profile, now.date())
        dday = self.dday_value(primary, now)
        still_open = self.open_deadlines(now)
        poster = next((img for img in self.images if img.is_poster), None)
        cover = poster or (self.images[0] if self.images else None)
        return {
            "id": self.id,
            "source_board": self.source_board,
            "board_label": self.board_label,
            "department": self.department,
            "college": self.college,
            "title": self.title,
            "summary": undot(hide_in_fact(card_line(self.title, self.summary, self.body_text))),
            "source_url": self.source_url,
            "posted_at": self.posted_at,
            "purpose": self.purpose.value,
            "purpose_label": self.purpose.label,
            "benefit_text": undot(self.benefit_line),
            "primary_deadline": primary.to_dict() if primary else None,
            # 학년을 고르지 않은 사람은 남의 날을 제 날로 알 수 있다
            "due_for": some_grades(primary.label)
            if primary and not (profile and profile.grade)
            else "",
            "dday": dday,
            "deadline_count": len(self.actionable_deadlines()),
            "open_deadline_count": len(still_open),
            # 달력이 마감마다 제 날짜에 놓는다. 하나뿐이면 primary_deadline과 같아 비운다
            "open_deadlines": [
                {"label": d.label, "starts_at": d.starts_at, "ends_at": d.ends_at}
                for d in still_open
            ]
            if len(still_open) > 1
            else [],
            "eligibility_text": undot(self.eligibility.summary_text),
            "fit": self.fit(profile, now.date()).value,
            "cover_image_url": (
                f"/api/v1/notices/{self.id}/images/{cover.id}/view?card={CARD_EDITION}"
                if cover
                else ""
            ),
            "is_poster": poster is not None,
            "is_closed": self.is_closed(now),
            "match_kind": match_kind,
            "match_reason": match_reason,
            "from_my_department": self.is_from(profile),
            "is_elsewhere": elsewhere,
            "bookmarked": bookmarked,
            "analysis_source": self.analysis_source,
        }

    @property
    def is_edited(self) -> bool:
        """학교가 올린 뒤에 글을 고쳤다고 적었다. 같은 날 고친 것은 알 수 없다."""
        return self.updated_at[:10] > self.posted_at[:10]

    def _duties(self) -> tuple[list[str], list[int]]:
        """주의와, 그 가운데 접수를 못 하게 되는 것의 차례.

        같은 조건을 두 번 적었으면 하나만 남긴다. 방법이나 단추에서 이미 보이는 말은 올리지 않는다.
        """
        stops = [d for d in self.eligibility.duties if blocks_applying(d.text, d.quote)]
        again = [stops[i] for i in repeats([d.text for d in stops])]
        duties = [d for d in self.eligibility.duties if not any(d is x for x in again)]
        has_button = bool(self.apply_url) and self.apply_url != self.source_url
        blocking = [
            i
            for i, d in enumerate(duties)
            if any(d is x for x in stops)
            and not is_told_by(self.apply_method, d.text, has_button=has_button)
        ]
        told = [d.text for d in duties]
        # 찾아가 내는 곳이 문을 닫는 때는 접수처에만 적혀 있기도 하다. 주의에 있으면 그대로 둔다
        if self.actionable_deadlines() and not any(tells_closing(told[i]) for i in blocking):
            hours = [
                d.text
                for d in self.eligibility.details
                if d.slot is Slot.WHERE and not d.program and closes_the_counter(d.text)
            ]
            blocking += range(len(told), len(told) + len(hours))
            told += hours
        return told, blocking

    def to_detail_dict(
        self,
        now: datetime,
        profile: StudentProfile | None = None,
        saved: BookmarkItem | None = None,
    ) -> dict[str, object]:
        data = self.to_summary_dict(
            now=now,
            profile=profile,
            saved=saved,
        )
        from app.domain.benefit import amounts_that_differ
        from app.domain.deadline_steps import month_note

        eligibility = EligibilityJudge(profile, now.date()).to_dict(self.eligibility)
        months = [month_note(d) for d in self._month_only_deadlines()]
        duties, blocking = self._duties()
        eligibility["duties"] = [*months, *duties]
        # 접수를 못 하게 되는 조건이 `duties`의 몇째인가. 화면은 이것을 접지 않는다
        eligibility["blocking"] = [len(months) + i for i in blocking]
        eligibility["details"] = self.eligibility.details_by_slot()
        eligibility["glance"] = self.eligibility.glance_rows()
        amounts = amounts_that_differ(self.eligibility.programs)
        eligibility["programs"] = [
            {**p, "benefit_text": amounts.get(p["name"], "")} for p in eligibility["programs"]
        ]
        data.update(
            {
                "apply_method": self.apply_method,
                "apply_url": self.apply_url,
                "body_text": self.body_text,
                "is_edited": self.is_edited,
                "eligibility": eligibility,
                "deadlines": [d.to_dict() for d in self.settled_deadlines()],
                "attachments": [a.to_dict(self.id) for a in self.attachments],
                "images": [img.to_dict(self.id) for img in self.images],
                "merged_sources": [src.to_dict() for src in self.merged_sources],
                "detail_fetched": self.detail_fetched,
            }
        )
        return data
