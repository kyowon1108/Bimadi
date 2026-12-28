"""지난 공지로 할 수 있는 일. 예정 공지, 이 공지의 지난 공고, 지난 공지 찾기."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta
from itertools import zip_longest
from zoneinfo import ZoneInfo

from app.adapters.ai.redactor import PiiRedactor
from app.adapters.db.daily_counter import SqliteDailyCounter
from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.domain.departments import COLLEGES_AND_DEPARTMENTS
from app.domain.notice import Notice, posted_for
from app.domain.originals import readable_url
from app.domain.periods import When
from app.domain.plain_words import undot
from app.domain.ranking import normalize_title_key
from app.domain.search import Reading
from app.domain.series import SAME_SEASON_DAYS, PastNotice, Upcoming, forecast, series_key
from app.domain.sources import NoticeScope, SourceDirectory
from app.domain.student import StudentProfile
from app.domain.term import Term
from app.domain.term_task import Posting
from app.ports.gateways import NoticeAIAnalyzer
from app.ports.repositories import CampusInfoRepository, NoticeRepository
from app.services.kept_fresh import KeptFresh
from app.services.past_backfill import PastNoticeBackfill

KST = ZoneInfo("Asia/Seoul")
SHOWN = 20
FACTS_A_DAY = 15
FORECAST_REST_S = 600.0
_ASKS = re.compile(r"장학|모집|교환|파견|인턴|공모|대회|대출|근로|서포터즈|봉사단|연수|신청|튜터")
_NOT_FOR_STUDENTS = re.compile(
    r"확정|결과|합격|발표|입찰|채용|외국인|유학생|정부\s*초청|업체|폐강|기간제|교직원|조교|대학원|졸업앨범"
    r"|석\s*[·ㆍ]?\s*박사|석사\s*과정\s*중|박사\s*과정|박사\s*후|로그인"
    r"|(?i:(?<!korean/)international\s+students?|for\s+foreign)"
)
# 학사일정 가운데 학생이 신청하거나 챙겨야 하는 것
_DATED = r"휴학|복학|다전공|등록$|수강\s*(?:신청|정정|포기)|주전공|학과\(부\)|성적|이의|학위수여"
_CALENDAR = re.compile(_DATED + r"|장학금 신청")
# 학사일정의 장학 날짜는 강의평가와 함께 받는 것뿐이다. 보훈이나 국가고시 장학금은 예상해야 한다
_ON_CALENDAR = re.compile(_DATED)
_NOT_CALENDAR = re.compile(r"신입생|교수|수업일수|미등록")
FIXED_AHEAD_DAYS = 70
_LEAD = re.compile(r"^(?:\s*(?:\[[^\]]*\]+|【[^】]*】|▶|★|※))+\s*")
_YEAR = re.compile(
    r"(?!2030(?!\s*(?:학년도|년|학기|-)))"  # `2030 자문단`의 2030은 세대다
    r"(?:(?:19|20)\d{2}\s*[-~]\s*(?:(?:19|20)\d{2}\s*(?:학년도|년도|년)?|[12]\s*학기?|[12](?!\d))"
    r"|(?:19|20)\d{2}\s*(?:학년도|년도|년)?|(?<!\d)\d{2}\s*(?:학년도|년도))"
    r"\s*(?:[1-2]\s*학기|상반기|하반기)?\s*"
)
_DATED_PAREN = re.compile(r"\([^)]*(?:\d\s*[./월-]\s*\d|까지|마감|기간|~)[^)]*\)")
_BARE_DATE = re.compile(
    r"~?\s*\d{1,2}\s*[./월]\s*\d{1,2}\s*(?:일|\.)?\s*(?:\([월화수목금토일]\))?\s*(?:까지)?"
)
# 올해는 다음 기수다. `66·67기`, `1기, 2기`는 함께 뗀다. `NOVA1기`처럼 붙은 것은 둔다
_COUNTED = re.compile(
    r"(?<![\w-])(?:(?:제\s*)?\d+\s*(?:기|회)?\s*[·~∼,.]\s*)*(?:제\s*)?\d+\s*(?:기|회)(?![\w])"
)
_EMPTIED = re.compile(r"\(\s*\)|(?<=\S)\s+(?=[’」』]|'(?:\s|$))")
_TAIL = re.compile(r"\s*(?:_.*|\((?:연장|재공지|생활비|등록금)[^)]*\)|안내|공고|관련)\s*$")


def display_name(title: str) -> str:
    """연도와 `안내`를 뗀 이름. 올해 공지로 오해하지 않게 한다."""
    name = _DATED_PAREN.sub(" ", _LEAD.sub("", title))
    name = _BARE_DATE.sub(" ", _YEAR.sub("", name))
    name = _EMPTIED.sub("", _COUNTED.sub("", name))
    for _ in range(3):
        name = _TAIL.sub("", name)
    return re.sub(r"\s+", " ", name).strip() or title


def _around(day: date) -> str:
    part = "초순" if day.day <= 10 else "중순" if day.day <= 20 else "하순"
    return f"{day.month}월 {part}"


def calendar_name(title: str) -> str:
    """`2027학년도 1학기 [다전공] 신청`은 `다전공 신청`. 학기는 되풀이하지 않는다."""
    name = re.sub(
        r"^(?:20\d{2}\s*학년도\s*)?(?:[12]\s*학기\s*|전기\s*|후기\s*)?", "", title.strip()
    )
    name = name.replace("[", "").replace("]", "")
    name = re.sub(r"\((?:전체|대학원별[^)]*)\)$", "", name)
    return re.sub(r"(?<=[가-힣])신청$", " 신청", name).replace("  ", " ").strip() or title


def _span(start: str, end: str) -> str:
    """`2.1 ~ 2.26`. 하루짜리는 `2.23`."""
    a, b = date.fromisoformat(start[:10]), date.fromisoformat((end or start)[:10])
    first = f"{a.month}.{a.day}"
    return first if a == b else f"{first} ~ {b.month}.{b.day}"


def _upcoming_purpose(title: str, department: str) -> str:
    if re.search(r"장학|대출|근로", title):
        return "money"
    if re.search(r"교환|파견|해외|유럽|글로벌|어학연수", title):
        return "global"
    if re.search(r"기숙사|생활관|빛솔재", f"{title} {department}"):
        return "life"
    if re.search(r"인턴|취업|현장실습|채용", title):
        return "career"
    if re.search(r"휴학|복학|수강|다전공|전과|재입학|졸업|학위수여|등록", title):
        return "academic"
    return "experience"


def _past_dict(n: PastNotice, today: date) -> dict[str, object]:
    return {
        "id": n.id,
        "title": n.title,
        "department": n.department,
        "source_url": readable_url(n.source_url, n.posted_at, today),
        "posted_at": n.posted_at,
        "ends_at": n.ends_at,
        "benefit_text": n.benefit_text,
    }


SEARCH_LIMIT = 400
TOLD_YEARS = 3
PAGE_SIZE = 20


def _same_post(notice: Notice | PastNotice) -> tuple[str, str]:
    return normalize_title_key(notice.title), notice.posted_at[:10]


def _page_of(found: list[PastNotice], page: int, corrected: str = "") -> dict[str, object]:
    pages = max(1, math.ceil(len(found) / PAGE_SIZE))
    page, today = min(page, pages), datetime.now(KST).date()
    return {
        "items": [_past_dict(n, today) for n in found[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]],
        "total": len(found),
        "page": page,
        "pages": pages,
        "corrected": corrected,
    }


def _one_per_title(found: list[PastNotice]) -> list[PastNotice]:
    """같은 날 여러 게시판에 올라온 같은 글은 한 번만 보여 준다."""
    seen: set[tuple[str, str]] = set()
    out = []
    for n in found:
        if (key := _same_post(n)) not in seen:
            seen.add(key)
            out.append(n)
    return out


class _Remembered[T]:
    """물은 것마다 답을 적어 둔다. 지난 공지가 늘면 처음부터 다시 찾는다."""

    def __init__(self) -> None:
        self._version: object = None
        self._found: dict[tuple[object, ...], T] = {}

    def get(self, key: tuple[When, Term, object], find: Callable[[], T]) -> T:
        *asked, version = key
        if version != self._version:
            self._version, self._found = version, {}
        if tuple(asked) not in self._found:
            self._found[tuple(asked)] = find()
        return self._found[tuple(asked)]


class PastNoticeService:
    def __init__(
        self,
        repo: SqlitePastNoticeRepository,
        notices: NoticeRepository,
        backfill: PastNoticeBackfill,
        analyzer: NoticeAIAnalyzer,
        counter: SqliteDailyCounter,
        campus: CampusInfoRepository | None = None,
        *,
        refresh_behind: bool = False,
    ) -> None:
        self._campus = campus
        self._repo = repo
        self._notices = notices
        self._backfill = backfill
        self._analyzer = analyzer
        self._counter = counter
        self._redactor = PiiRedactor()
        self._sources = SourceDirectory(COLLEGES_AND_DEPARTMENTS)
        self._forecasts: KeptFresh[list[Upcoming]] = KeptFresh(
            "past", behind=refresh_behind, rest_s=FORECAST_REST_S
        )
        self._told = _Remembered[tuple[Posting, ...]]()

    def warm(self) -> None:
        """첫 학생이 기다리지 않게 미리 짚어 둔다."""
        self._expected(datetime.now(KST).date())

    def _expected(self, day: date, *, notice_rev: int | None = None) -> list[Upcoming]:
        rev = self._notices.revision() if notice_rev is None else notice_rev
        key = (day, rev, self._repo.version())
        return self._forecasts.get(key, lambda: self._forecast(day))

    def _forecast(self, today: date) -> list[Upcoming]:
        live = [(n.title, n.posted_at) for n in self._notices.list_cards()]
        return [
            u
            for u in forecast(self._repo.named(), live, today)
            if _ASKS.search(u.last.title)
            and not _NOT_FOR_STUDENTS.search(u.last.title)
            and not _ON_CALENDAR.search(u.last.title)  # 학사일정에 확정된 날짜가 있다
        ]

    def expected(self, today: date | None = None) -> list[Upcoming]:
        """지금 보여 주는, 해마다 올라오는 공지."""
        return self._expected(today or datetime.now(KST).date())[:SHOWN]

    def listed(self, after: str, limit: int = 2000) -> dict[str, object]:
        return {"items": self._repo.listed(after, limit)}

    def upcoming_usual(
        self,
        limit: int = SHOWN,
        today: date | None = None,
        *,
        notice_rev: int | None = None,
    ) -> list[dict[str, object]]:
        """해마다 올라오는 예정 공지만. 학사일정 고정 항목 조회를 건너뛴다."""
        day = today or datetime.now(KST).date()
        found = self._expected(day, notice_rev=notice_rev)
        return [
            {
                "id": u.last.id,
                "name": display_name(u.last.title),
                "department": u.last.department,
                "kind": "usual",
                "when": _around(u.expected_on),
                "starts_on": u.expected_on.isoformat(),
                "ends_on": "",
                "years": list(u.years),
                "last_posted_at": u.last.posted_at,
                "last_ends_at": u.last.ends_at,
                "last_benefit_text": undot(u.last.benefit_text),
                "source_url": readable_url(u.last.source_url, u.last.posted_at, day),
                "history": [
                    _past_dict(n, day) | {"benefit_text": undot(n.benefit_text)} for n in u.history
                ],
                "purpose": _upcoming_purpose(u.last.title, u.last.department),
            }
            for u in found[:limit]
        ]

    def upcoming(self, limit: int = SHOWN, today: date | None = None) -> dict[str, object]:
        """미리 챙길 일정. 학사일정에 확정된 것과 해마다 같은 때 올라온 것을 나눠 밝힌다."""
        day = today or datetime.now(KST).date()
        usual = self.upcoming_usual(limit=limit, today=day)
        items = sorted(self._fixed(day) + usual, key=lambda i: str(i["starts_on"]))
        return {"items": items}

    def _fixed(self, today: date) -> list[dict[str, object]]:
        if self._campus is None:
            return []
        until = today + timedelta(days=FIXED_AHEAD_DAYS)
        out = []
        for e in self._campus.list_calendar(start=today.isoformat(), end=until.isoformat()):
            name = calendar_name(e.title)
            if e.start < today.isoformat() or not _CALENDAR.search(name):
                continue
            if _NOT_CALENDAR.search(name):
                continue
            out.append(
                {
                    "id": f"cal-{e.start}-{name}",
                    "name": name,
                    "department": "학사일정",
                    "kind": "fixed",
                    "when": _span(e.start, e.end),
                    "starts_on": e.start,
                    "ends_on": e.end,
                    "years": [],
                    "last_posted_at": "",
                    "last_ends_at": "",
                    "history": [],
                    "last_benefit_text": "",
                    "source_url": "",
                    "purpose": "academic",
                }
            )
        return out

    def told_before(self, rule: When, term: Term) -> tuple[Posting, ...]:
        """지난 해 같은 학기에 이 단계를 알린 공지. 해마다 먼저 올라온 하나다."""
        key = (rule, term, self._repo.version())
        today = datetime.now(KST).date()
        return tuple(
            replace(p, source_url=readable_url(p.source_url, p.posted_at, today))
            for p in self._told.get(key, lambda: self._find_told(rule, term))
        )

    def _find_told(self, rule: When, term: Term) -> tuple[Posting, ...]:
        named = [n for n in self._repo.named() if rule.cites(n.title)]
        found = []
        for years in range(1, TOLD_YEARS + 1):
            then = term.years_ago(years)
            same = [n for n in named if then.has(n.title, n.posted_at)]
            if same:
                n = min(same, key=lambda n: n.posted_at)
                found.append(Posting(n.id, n.title, n.posted_at, n.source_url, then.title))
        return tuple(found)

    def previous(self, title: str, posted_at: str, limit: int = 3) -> list[dict[str, object]]:
        """같은 이름으로 전에 올라온 공지. 해마다 하나씩만 보여 준다."""
        shown: set[str] = set()
        out = []
        today = datetime.now(KST).date()
        for n in self._repo.same_series(series_key(title)):
            year = n.posted_at[:4]
            same = normalize_title_key(n.title) == normalize_title_key(title)
            if same or year in shown or not _same_season(posted_at, n.posted_at):
                continue
            shown.add(year)
            out.append(_past_dict(n, today))
        return out[:limit]

    def search(
        self,
        reading: Reading,
        student: StudentProfile | None = None,
        page: int = 1,
        *,
        live_ids: set[str] | None = None,
    ) -> dict[str, object]:
        """최근 것부터. 내 학과가 올린 글이 있으면 그것을 앞에 둔다."""
        words = [tuple(t.text for t in same) for same in reading.groups]
        # 지금 볼 수 있는 공지와 최근 것은 위 목록에 이미 있다
        live = live_ids if live_ids is not None else {n.id for n in self._notices.list_cards()}
        recent = (datetime.now(KST).date() - timedelta(days=60)).isoformat()
        found = [
            n for n in self._repo.search(words, recent, limit=SEARCH_LIMIT) if n.id not in live
        ]
        if student and student.departments:
            boards = (*student.departments, *student.colleges)
            own = self._repo.search(words, recent, limit=20, departments=boards)
            first = [
                n for n in own if n.id not in live and posted_for(n.department, n.title, student)
            ][:10]
            known = {n.id for n in first}
            found = first + [n for n in found if n.id not in known]
        return _page_of(_one_per_title(found), page, reading.corrected)

    def posted_by(
        self, scope: NoticeScope, names: Sequence[str], page: int = 1
    ) -> dict[str, object]:
        """그 학과나 단과대학이 올린 지난 공지. 지금 공지가 없는 곳을 골랐을 때 보여 준다."""
        if scope in (NoticeScope.DEPT, NoticeScope.COLLEGE) and not names:
            return _page_of([], page)
        cards = self._notices.list_cards()
        live = {n.id for n in cards}
        # 다른 곳에 올라온 같은 글은 이 목록의 지금 공지에 없으니 지난 공지에 둔다
        copies = {_same_post(n) for n in cards if self._sources.within(n, scope, names)}
        found = [
            n
            for _, n in self._repo.posted_since("0")
            if n.id not in live
            and _same_post(n) not in copies
            and self._sources.within(n, scope, names)
        ]
        return _page_of(_one_per_title(found), page)

    def night_step(self) -> None:
        """새벽에 한 바퀴. 목록을 읽고, 예정 공지의 지난 공고 하나에서 마감과 금액을 읽는다."""
        self.read_one_fact()  # 목록보다 먼저. 같은 서버는 1분에 한 번만 묻는다
        self._backfill.run_round()

    def read_one_fact(self, today: date | None = None) -> str:
        """화면에 나오는 것만, 하루 15건까지. 새 공지를 읽을 AI 횟수를 남겨 둔다."""
        if not getattr(self._analyzer, "has_budget", True):
            return ""  # 규칙으로 읽으면 실패로 적힌다. 세 번이면 다시 읽지 않는다
        day = today or datetime.now(KST).date()
        shown = self._expected(day)[:SHOWN]
        # 가까운 해부터 읽는다. 공지마다 작년 것을 다 읽은 다음 그 전 해로 간다
        by_year = zip_longest(*(u.history or (u.last,) for u in shown))
        found = {
            n.id: n
            for year in by_year
            for n in year
            if n is not None and readable_url(n.source_url, n.posted_at, day)
        }
        for notice_id in self._repo.without_facts(list(found), day.isoformat()):
            if self._counter.used("past_ai", day.isoformat()) >= FACTS_A_DAY:
                return ""
            notice = found[notice_id]
            body = self._backfill.read_body(notice.id, notice.source_url)
            if body is None:  # 방금 물어본 서버거나 쉬는 서버다. 다음 바퀴에 읽는다
                continue
            if not body.strip():
                self._repo.note_failed_facts(notice_id, day.isoformat())
                return ""
            self._counter.take("past_ai", day.isoformat(), FACTS_A_DAY)
            result = self._analyzer.analyze(
                title=notice.title,
                body_text=self._redactor.redact(body)[:12000],
                board_label=notice.department,
                department=notice.department,
                posted_at=notice.posted_at,
            )
            if result.source == "rule":  # AI가 읽지 못했다
                self._repo.note_failed_facts(notice_id, day.isoformat())
                return ""
            ends = sorted(d.ends_at for d in result.deadlines if d.kind.is_actionable)
            self._repo.set_facts(notice_id, result.benefit_text, ends[-1] if ends else "")
            return notice_id
        return ""


def _same_season(now: str, then: str) -> bool:
    """한 해 이상 전, 같은 철에 올라왔는가. 1차 공지에 2차가 붙지 않게 한다."""
    try:
        gap = (date.fromisoformat(now[:10]) - date.fromisoformat(then[:10])).days
    except ValueError:
        return False
    return gap >= 300 and min(gap % 365, 365 - gap % 365) <= SAME_SEASON_DAYS
