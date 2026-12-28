"""신청할 공지, 내 경우를 묻는 질문, 날짜를 한데 묶는 주제."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from app.domain.plain_words import undot
from app.domain.series import is_afterward

LEAD_BEFORE_DAYS = 14
# 끝난 일을 알리는 글. `신청 기간 연장`은 아직 신청할 수 있다
_OVER = re.compile(r"결과|합격|명단|발표|확정|후기|수기|수상|인터뷰|전시회")
_ASKS = re.compile(r"신청|모집|접수|선발|채용")


@dataclass(frozen=True, slots=True)
class ThemeDate:
    name: str
    starts_on: str
    ends_on: str

    def is_near(self, today: date) -> bool:
        """곧 시작하거나 지금 하고 있다."""
        opens = date.fromisoformat(self.starts_on) - timedelta(days=LEAD_BEFORE_DAYS)
        return opens <= today <= date.fromisoformat(self.ends_on)

    def to_dict(self) -> dict[str, str]:
        return {"name": undot(self.name), "starts_on": self.starts_on, "ends_on": self.ends_on}


@dataclass(frozen=True, slots=True)
class Theme:
    id: str
    title: str
    notices: re.Pattern[str]
    dates: re.Pattern[str]
    questions: tuple[str, ...]
    unlike: re.Pattern[str] = re.compile(r"(?!)")
    categories: tuple[str, ...] = ()  # 이 주제가 맡는 질문 분류. 한 분류는 한 주제에만 있다
    notices_first: bool = False  # 신청이 먼저인 주제와 절차가 먼저인 주제

    def takes(self, title: str) -> bool:
        if not self.notices.search(title) or self.unlike.search(title) or _OVER.search(title):
            return False
        return bool(_ASKS.search(title)) or not is_afterward(title)

    def can_apply(self, title: str, has_deadline: bool) -> bool:
        """주제에 맞고 신청할 것이 있다. 마감도 신청이라는 말도 없으면 읽을거리일 뿐이다."""
        return self.takes(title) and (has_deadline or bool(_ASKS.search(title)))

    def takes_date(self, name: str) -> bool:
        return bool(self.dates.search(name))


THEMES: tuple[Theme, ...] = (
    Theme(
        id="tuition",
        title="등록금, 장학금",
        notices=re.compile(r"장학|학자금|등록금|국가근로"),
        dates=re.compile(r"등록$|장학금 신청"),
        questions=(
            "scholar-merit-criteria",
            "scholar-national-type1-income",
            "scholar-duplicate",
            "scholar-min-credits",
            "scholar-leave-carryover",
            "scholar-need-based",
            "tuition-installment",
            "tuition-missed-deadline",
        ),
        unlike=re.compile(r"대학원|정부\s*초[청정]|어학\s*연수|생활생"),
        categories=("장학", "등록·등록금"),
        notices_first=True,
    ),
    Theme(
        id="leave",
        title="복학, 휴학",
        notices=re.compile(r"복학|휴학|재입학"),
        dates=re.compile(r"복학|휴학"),
        questions=(
            "status-return-apply",
            "status-leave-how-to-apply",
            "status-leave-limit",
            "status-leave-late-application",
            "tuition-refund-schedule",
            "scholar-national-leave-withdraw",
            "status-return-after-military",
            "enroll-returning-student",
        ),
        categories=("학적변동", "병무·예비군"),
    ),
    Theme(
        id="major",
        title="다전공, 전과",
        notices=re.compile(
            r"다전공|복수전공|부전공|연계전공|융합전공|마이크로전공|세부전공|주전공|전과(?!정|목)"
        ),
        dates=re.compile(r"다전공|주전공|학과\(부\)|전과(?!정|목)"),
        questions=(
            "multi-apply-eligibility",
            "multi-double-credits",
            "multi-minor-credits",
            "multi-mutual-recognition",
            "multi-major-credit-reduction",
            "multi-cancel",
            "transfer-eligibility",
            "transfer-procedure-timing",
        ),
        categories=("다전공", "전과·전공배정"),
    ),
    Theme(
        id="enroll",
        title="수강신청",
        notices=re.compile(r"수강\s*신청|수강\s*정정|수강\s*포기|재수강|계절\s*(?:학기|수업)"),
        dates=re.compile(r"수강\s*(?:신청|정정|포기)"),
        questions=(
            "enroll-notice-search",
            "enroll-max-credits",
            "enroll-extra-credits",
            "grade-retake-eligibility",
            "enroll-retake",
            "enroll-change-period",
            "enroll-closed-course-change",
            "enroll-other-major-courses",
        ),
        unlike=re.compile(r"MOOC", re.I),
        categories=("수강신청", "재수강·성적", "수업·출석", "계절학기"),
    ),
    Theme(
        id="grad",
        title="졸업",
        notices=re.compile(r"졸업|학위"),
        dates=re.compile(r"졸업|학위수여"),
        questions=(
            "grad-requirements-overview",
            "grad-total-credits",
            "grad-deferral-eligibility",
            "grad-deferral-tuition",
            "grad-early-eligibility",
            "grad-thesis-substitute",
            "grad-english-certification",
            "multi-incomplete-graduation",
        ),
        unlike=re.compile(r"취업|채용|졸업생"),
        categories=("졸업",),
    ),
    Theme(
        id="earn",
        title="근로, 인턴",
        notices=re.compile(r"근로|인턴|조교|현장\s*실습|멘토|튜터|아르바이트"),
        dates=re.compile(r"(?!)"),
        questions=(
            "scholar-work-study",
            "career-internship-pay-hours",
            "career-internship-apply-contact",
            "class-field-practice-credit",
            "class-early-employment",
            "career-national-employment-support",
        ),
        unlike=re.compile(r"보고서|설명회"),
        categories=("진로·취업",),
        notices_first=True,
    ),
)
BY_ID: dict[str, Theme] = {t.id: t for t in THEMES}


@dataclass(frozen=True, slots=True)
class MoreTopic:
    """공지와 날짜 없이 질문만 있는 나머지."""

    id: str
    title: str
    categories: tuple[str, ...]
    summary: str


MORE: tuple[MoreTopic, ...] = (
    MoreTopic(
        id="exchange",
        title="교환학생",
        categories=("학점교류·교환학생",),
        summary="파견 선발, 학점 인정, 국내 학점교류",
    ),
    MoreTopic(
        id="campus",
        title="학교생활",
        categories=("기숙사", "학식·편의시설", "셔틀·교통", "도서관", "동아리·학생자치"),
        summary="기숙사, 도서관, 동아리",
    ),
    MoreTopic(
        id="office",
        title="증명서, 상담",
        categories=("증명서·학생증", "IT·계정", "상담·학생지원", "기타"),
        summary="학생증, KLAS 계정, 학과 사무실",
    ),
)
MORE_BY_ID: dict[str, MoreTopic] = {m.id: m for m in MORE}
TOPIC_OF_CATEGORY: dict[str, str] = {c: t.id for t in (*THEMES, *MORE) for c in t.categories}
THEME_OF_CATEGORY: dict[str, Theme] = {c: t for t in THEMES for c in t.categories}


def topic_of_category(category: str) -> str:
    return TOPIC_OF_CATEGORY.get(category, "office")


def in_order(
    dates: Mapping[str, Sequence[ThemeDate]], counts: Mapping[str, int], today: date
) -> list[Theme]:
    """먼저 끝나는 학사일정이 있는 주제가 앞에 온다. 없으면 신청할 공지가 많은 순이다."""

    def key(theme: Theme) -> tuple[str, int]:
        ends = [d.ends_on for d in dates.get(theme.id, ()) if d.is_near(today)]
        return min(ends, default="9999"), -counts.get(theme.id, 0)

    return sorted(THEMES, key=key)
