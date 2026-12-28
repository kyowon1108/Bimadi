"""상황별 순서에 지금 날짜와 공지, 답, 담당 부서를 붙인다."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.card_doubts import CardDoubts, Doubt, Turn
from app.domain.deadline_audience import label_fits_grade
from app.domain.emphasis import mark
from app.domain.journeys import Journey, JourneyBook, Step, undot_figure, undot_period
from app.domain.notice import Notice
from app.domain.notice_audience import is_for_most_students
from app.domain.periods import ExpectedMonth, Period, PeriodFinder
from app.domain.plain_words import undot
from app.domain.student import StudentProfile
from app.domain.term import Term
from app.domain.term_task import TaskStep
from app.domain.themes import BY_ID, MORE, MORE_BY_ID, THEMES
from app.ports.repositories import CampusInfoRepository, NoticeRepository
from app.services.campus_services import NoticeFeedService
from app.services.question_book import QuestionBook

KST = ZoneInfo("Asia/Seoul")
AHEAD_DAYS = 240
SAME_TERM_DAYS = 100
LEAD_WITHIN_DAYS = 45
WHOLE_SCHOOL = "kw-notice"


def _now_kst() -> datetime:
    return datetime.now(KST).replace(tzinfo=None)


def _end_words(ends_at: str) -> str:
    """`1.7 (목) 18시`. 화면이 마감된 날을 적는 꼴과 같다. 뜻 없는 23:59는 적지 않는다."""
    end = datetime.fromisoformat(ends_at)
    day = f"{end.month}.{end.day} ({'월화수목금토일'[end.weekday()]})"
    if len(ends_at) == 10 or (end.hour, end.minute) in ((0, 0), (23, 59)):
        return day
    return f"{day} {end.hour}시" + (f" {end.minute}분" if end.minute else "")


class GuideService:
    def __init__(
        self,
        book: JourneyBook,
        feed: NoticeFeedService,
        questions: QuestionBook,
        campus: CampusInfoRepository,
        notices: NoticeRepository,
    ) -> None:
        self._book = book
        self._feed = feed
        self._questions = questions
        self._campus = campus
        self._notices = notices

    def journeys(self) -> list[Journey]:
        """모든 주제의 상황 목록. 검색 색인이 비공개 `_book`에 닿지 않게 공개로 준다."""
        return [j for t in (*THEMES, *MORE) for j in self._book.of_theme(t.id)]

    def situation_dates(
        self,
        keys: Sequence[str],
        profile: StudentProfile | None,
        now: datetime | None = None,
        *,
        cards: Sequence[Any] | None = None,
    ) -> dict[str, dict[str, object]]:
        """검색 결과 한 줄에 필요한 날짜와 문구만 한 번의 일정 조회로 돌려준다."""
        if not keys:
            return {}
        wanted = set(keys)
        dates = self._dates(profile, now, cards=cards)
        out: dict[str, dict[str, object]] = {}
        for j in self.journeys():
            if j.key not in wanted:
                continue
            first = dates.soonest(j.leads())
            lead = first if isinstance(first, Period) else None
            coming = first if isinstance(first, ExpectedMonth) else None
            out[j.key] = {
                "when": undot_period(lead),
                **self._without_day(j, dates, coming),
            }
        return out

    def situations(
        self,
        theme: str,
        profile: StudentProfile | None,
        now: datetime | None = None,
        notices: Mapping[str, str] | None = None,
        coming: Mapping[str, str] | None = None,
    ) -> list[dict[str, object]]:
        """`notices`와 `coming`은 주제에 보일 공지와 예정 공지의 id와 제목이다."""
        found = self._book.of_theme(theme)
        if not found:
            return []
        dates = self._dates(profile, now)
        now_ids = self._book.share(theme, notices or {})
        later_ids = self._book.share(theme, coming or {})
        return [
            {
                **self._situation(j, dates, profile),
                "notice_ids": now_ids[j.id],
                "coming_ids": later_ids[j.id],
            }
            for j in found
        ]

    def leads(
        self,
        themes: Sequence[str],
        profile: StudentProfile | None,
        now: datetime | None = None,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        """첫 화면에 세울 상황들. 열린 것 가운데 먼저 끝나는 것, 없으면 먼저 열리는 것."""
        at = now or _now_kst()
        dates = self._dates(profile, at)
        enrollment = profile.enrollment if profile else ""
        latest = (at + timedelta(days=LEAD_WITHIN_DAYS)).isoformat()
        # 오늘내일 여는 것은 열린 것과 견준다. 수강신청 날 아침에 등록금이 앞에 서지 않는다
        tomorrow = (at + timedelta(days=1)).date().isoformat()
        ranked: list[tuple[tuple[bool, str, bool, str], Journey, Period]] = []
        for j in (j for theme in themes for j in self._book.of_theme(theme)):
            period = dates.soonest(j.leads()) if j.can_lead(enrollment) else None
            if not isinstance(period, Period):
                continue
            waits = period.starts_at[:10] > tomorrow
            ends_at = period.next_active_end(at)
            moment = period.starts_at if waits else ends_at
            if moment <= latest:
                ranked.append(((waits, moment[:10], j.lead != enrollment, moment), j, period))
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for _, j, period in sorted(ranked, key=lambda x: x[0]):
            label = undot(j.label)
            tab = undot(j.tab)
            if j.key in seen or label in seen or tab in seen:
                continue
            seen.update((j.key, label, tab))
            link = self._link(j) or {}
            out.append(
                {
                    **link,
                    "mascot": j.mascot,
                    "label": label,
                    "big": undot(j.big),
                    "small": undot(j.small),
                    "when": undot_period(period),
                }
            )
            if len(out) >= limit:
                break
        return out

    def lead(
        self, themes: Sequence[str], profile: StudentProfile | None, now: datetime | None = None
    ) -> dict[str, Any] | None:
        found = self.leads(themes, profile, now, limit=1)
        return found[0] if found else None

    def default_case(
        self, theme: str, profile: StudentProfile | None, now: datetime | None = None
    ) -> str:
        """주제를 처음 열 때 고를 상황 탭. 내 재학 상태에 맞추고 모르면 마감이 가까운 순이다."""
        found = self._book.of_theme(theme)
        if not found:
            return ""
        enrollment = profile.enrollment if profile else ""
        pool = [j for j in found if j.can_lead(enrollment)] or list(found)
        if len(pool) == 1:
            return pool[0].id
        at = now or _now_kst()
        dates = self._dates(profile, at)
        dated = [
            ((p.next_active_end(at), p.starts_at, idx), j)
            for idx, j in enumerate(pool)
            if isinstance(p := dates.soonest(j.leads()), Period)
        ]
        if dated:
            return min(dated, key=lambda x: x[0])[1].id
        return pool[0].id

    def tabs(self, theme: str) -> list[dict[str, str]]:
        return [{"id": j.id, "tab": undot(j.tab)} for j in self._book.of_theme(theme)]

    def task_steps(
        self,
        found: Iterable[Journey],
        profile: StudentProfile | None,
        term: Term,
        now: datetime | None = None,
    ) -> dict[str, list[TaskStep]]:
        """`내 일정`에서 따라가는 단계. 그 학기의 날만 붙이고, 내가 하지 않을 단계는 뺀다."""
        dates = self._dates(profile, now, since=term.starts_on)
        grade = profile.grade if profile else 0
        return {
            j.key: [
                self._task_step(j, s, dates, term)
                for s in j.steps
                if s.todo and label_fits_grade(s.title, grade)
            ]
            for j in found
        }

    @staticmethod
    def _task_step(j: Journey, step: Step, dates: PeriodFinder, term: Term) -> TaskStep:
        period = dates.find(step.when)
        if period is not None and (period.starts_at or period.ends_at)[:10] > term.ends_on:
            period = None  # 다음 학기의 날이다
        coming = dates.expected(step.when)
        # 신청하는 단계에 제 주소가 없으면 그 상황의 신청하는 곳을 연다
        outside = j.action["url"] if j.action and step.when and not step.klas else ""
        return TaskStep(
            title=step.title,
            period=period,
            when_text=coming.text if coming else step.when_text,
            klas=step.klas,
            url=step.url or outside,
            is_over=period is None and dates.is_over(step.when, term.starts_on),
        )

    def _dates(
        self,
        profile: StudentProfile | None,
        now: datetime | None,
        since: str = "",
        *,
        cards: Sequence[Any] | None = None,
    ) -> PeriodFinder:
        """`since`를 주면 그날부터의 학사일정도 본다. 지난 단계를 알아볼 때 쓴다."""
        at = now or _now_kst()
        until = (at + timedelta(days=AHEAD_DAYS)).date().isoformat()
        events = self._campus.list_calendar(start=since or at.date().isoformat(), end=until)
        college, grade = (profile.college, profile.grade) if profile else ("", 0)
        told = self._told_to(profile, cards)
        return PeriodFinder(told, events, at, college, grade, self._full_body)

    def _told_to(
        self, profile: StudentProfile | None, cards: Sequence[Any] | None = None
    ) -> list[Notice]:
        # 받은 목록에는 외국인 전용 공지도 있다. 그 마감을 모두의 것으로 보이지 않는다
        base = self._feed.for_students() if cards is None else filter(is_for_most_students, cards)
        # 한 학과가 따로 정한 마감을 모두에게 보이지 않는다
        return [n for n in base if (n.source_board == WHOLE_SCHOOL or n.is_from(profile))]

    def doubts(self, now: datetime | None = None) -> list[Doubt]:
        """운영자가 볼 틀린 카드. 학생이 여는 카드와 같은 길로 만든 말을 본다."""
        at = now or _now_kst()
        dates, look = self._dates(None, at), self._look(at)
        found = []
        for j in self._book.dated():
            first = dates.soonest(j.leads())
            if first is None and (doubt := look.ended(j, self._without_day(j, dates, None)["big"])):
                found.append(doubt)
        return [*found, *look.dayless()]

    def turns(self, until: date, now: datetime | None = None) -> list[Turn]:
        return self._look(now or _now_kst()).turns(until)

    def crowded_days(self, now: datetime | None = None) -> dict[str, str]:
        return self._look(now or _now_kst()).crowded_days()

    def _look(self, at: datetime) -> CardDoubts:
        return CardDoubts(self._book, self._dates(None, at), self._told_to(None), at)

    def _full_body(self, notice_id: str) -> str:
        notice = self._notices.get_by_id(notice_id)
        return notice.body_text if notice else ""

    def _step_view(self, s: Step, dates: PeriodFinder, same_term: Period | None) -> dict[str, Any]:
        when_text = e.text if (e := dates.expected(s.when)) else s.when_text
        return {
            "title": undot(s.title),
            "text": mark(undot(s.text)),
            "when": undot_period(self._step_period(s, dates, same_term)),
            "when_text": undot(when_text),
            "klas": s.klas,
            "url": s.url,
            "question": s.question,
            "guide": self._link(self._book.get(s.guide)),
        }

    def _situation(
        self,
        j: Journey,
        dates: PeriodFinder,
        profile: StudentProfile | None,
        *,
        cards_by_id: Mapping[str, Any] | None = None,
    ) -> dict[str, object]:
        first = dates.soonest(j.leads())
        lead = first if isinstance(first, Period) else None
        coming = first if isinstance(first, ExpectedMonth) else None
        same_term = None if j.by_steps else lead
        first_warn, rest_warn = j.split_warnings()
        return {
            "id": j.id,
            "tab": undot(j.tab),
            "mascot": j.mascot,
            "label": undot(j.label),
            **self._without_day(j, dates, coming),
            "when": undot_period(lead),
            "notice": self._feed.card(lead.notice_id, profile, cards_by_id=cards_by_id)
            if lead
            else None,
            "action": j.action,
            "apply": self._told_next(j, dates),
            "figure": undot_figure(j.figure),
            "steps": [self._step_view(s, dates, same_term) for s in j.steps],
            "first_warn": [mark(undot(x)) for x in first_warn],
            "warn": [mark(undot(x)) for x in rest_warn],
            "cases": [
                {"if": undot(c.says), "then": mark(undot(c.then)), "question": c.question}
                for c in j.cases
            ],
            "questions": self._questions.rows(j.questions),
            "office": self._questions.office(j.office) if j.office else None,
        }

    def _without_day(
        self, j: Journey, dates: PeriodFinder, coming: ExpectedMonth | None
    ) -> dict[str, str]:
        """날짜 대신 크게 보일 말. 끝난 신청을 `1차에 신청해요`라고 하면 아직 되는 줄 안다."""
        if coming is not None:
            return {"big": undot(coming.text), "small": undot(coming.note)}
        others = self._book.others(j.when) if j.when else ()
        if closed := dates.just_closed(j.when, others):
            return {"big": f"{closed.nth} 마감".strip(), "small": _end_words(closed.ends_at)}
        return {"big": undot(j.big), "small": undot(j.small)}

    @staticmethod
    def _told_next(j: Journey, dates: PeriodFinder) -> dict[str, str] | None:
        """신청이 끝나고 다음 공지만 남은 상황. 여기서 알림을 켜면 할 일에 들어간다."""
        step = next((s for s in j.steps if s.title == j.applies_with()), None)
        if step is None or dates.find(step.when) is not None:
            return None
        told = next((s for s in j.steps if s.told_by and not dates.has_posted(s.told_by)), None)
        return {"key": j.key, "step": step.title, "told": told.told_name} if told else None

    @staticmethod
    def _step_period(step: Step, dates: PeriodFinder, lead: Period | None) -> Period | None:
        """한 순서에 두 학기가 섞이지 않게 한다. 이번 학기에 끝난 단계는 비워 둔다."""
        found = dates.find(step.when)
        if found is None or lead is None or found.notice_id:
            return found
        last = date.fromisoformat(lead.ends_at[:10]) + timedelta(days=SAME_TERM_DAYS)
        return found if found.starts_at[:10] <= last.isoformat() else None

    @staticmethod
    def _link(j: Journey | None) -> dict[str, str] | None:
        if j is None:
            return None
        title = undot((BY_ID.get(j.theme) or MORE_BY_ID[j.theme]).title)
        return {"theme": j.theme, "theme_title": title, "id": j.id, "tab": undot(j.tab)}

    def for_notice(self, title: str) -> dict[str, str] | None:
        return self._link(self._book.for_notice(title))

    def for_event(self, title: str) -> dict[str, str] | None:
        return self._link(self._book.for_event(title))

    def same_situation(self, question_id: str) -> list[str]:
        """`for_question`이 고르는 상황의 다른 질문. 화면 위의 길과 같은 상황이다."""
        j = self._book.for_question(question_id)
        return j.near(question_id) if j else []

    def for_question(self, question_id: str) -> dict[str, object] | None:
        """답이 어느 상황의 몇 번째 단계인지, 다음 단계는 무엇인지."""
        j = self._book.for_question(question_id)
        link = self._link(j)
        if j is None or link is None:
            return None
        at = j.step_of(question_id)
        after = j.steps[at + 1] if 0 <= at < len(j.steps) - 1 else None
        # 같은 답이 다음 단계까지 맡고 있으면 되돌아오지 않게 상황 화면으로 보낸다
        next_q = (
            "" if after and after.question == question_id else (after.question if after else "")
        )
        return {
            **link,
            "step": at + 1,
            "steps": len(j.steps),
            "next": {"title": undot(after.title), "question": next_q} if after else None,
        }
