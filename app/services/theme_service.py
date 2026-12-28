"""주제 화면. 공지는 공지 목록에서, 질문은 질문 책에서, 날짜는 학사일정에서 가져온다."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domain.frequent_questions import (
    FREQUENT_LIMIT,
    PER_TOPIC_LIMIT,
    frequent_candidates,
)
from app.domain.plain_words import undot
from app.domain.student import StudentProfile
from app.domain.themes import (
    BY_ID,
    MORE,
    MORE_BY_ID,
    THEMES,
    Theme,
    ThemeDate,
    in_order,
    topic_of_category,
)
from app.ports.repositories import CampusInfoRepository
from app.services.campus_services import NoticeFeedService
from app.services.guide_service import GuideService
from app.services.past_service import PastNoticeService, calendar_name
from app.services.question_book import QuestionBook

KST = ZoneInfo("Asia/Seoul")
AHEAD_DAYS = 120
DATES = 3


class ThemeService:
    def __init__(
        self,
        feed: NoticeFeedService,
        questions: QuestionBook,
        past: PastNoticeService,
        campus: CampusInfoRepository,
        guide: GuideService,
    ) -> None:
        self._feed = feed
        self._questions = questions
        self._past = past
        self._campus = campus
        self._guide = guide

    @staticmethod
    def has(theme_id: str) -> bool:
        return theme_id in BY_ID or theme_id in MORE_BY_ID

    def overview(
        self, profile: StudentProfile | None, today: date | None = None
    ) -> dict[str, object]:
        day = today or datetime.now(KST).date()
        now = datetime.combine(today, time()) if today else None
        items = self._rows(self._notices(profile), day)
        leads = self._guide.leads([t.id for t in THEMES], profile, now, limit=3)
        lead = leads[0] if leads else None
        for item in items:
            item["situations"] = self._guide.tabs(str(item["id"]))
        more = [
            {
                "id": m.id,
                "title": m.title,
                "summary": m.summary,
                "question_count": self._count(m.categories),
            }
            for m in MORE
        ]
        asked = self._frequent_questions(profile, day)
        return {
            "items": items,
            "more": more,
            "lead": lead,
            "leads": leads,
            "asked": asked,
        }

    def detail(
        self, theme_id: str, profile: StudentProfile | None, today: date | None = None
    ) -> dict[str, object]:
        now = datetime.combine(today, time()) if today else None
        default_case = self._guide.default_case(theme_id, profile, now)
        if more := MORE_BY_ID.get(theme_id):
            return {
                "id": more.id,
                "default_case": default_case,
                "situations": self._guide.situations(more.id, profile, now),
                "title": more.title,
                "notices_first": False,
                "notices": [],
                "questions": self._questions.by_category(more.categories),
                "dates": [],
                "coming": [],
            }
        theme = BY_ID[theme_id]
        day = today or datetime.now(KST).date()
        notices = self._notices(profile)
        coming = [
            i
            for i in self._past.upcoming(today=day)["items"]
            if i["kind"] == "usual" and theme.takes(i["name"])
        ]
        return {
            "id": theme.id,
            "default_case": default_case,
            "situations": self._guide.situations(
                theme.id,
                profile,
                now,
                notices={str(n["id"]): str(n["title"]) for n in notices[theme.id]},
                coming={i["id"]: i["name"] for i in coming},
            ),
            "title": theme.title,
            "notices_first": theme.notices_first,
            "notices": notices[theme.id],
            "questions": self._questions.by_category(theme.categories, theme.questions),
            "dates": [d.to_dict() for d in self._dates(theme, day)],
            "coming": coming,
        }

    def _frequent_questions(
        self, profile: StudentProfile | None, today: date
    ) -> list[dict[str, str]]:
        """끝난 답과 확실하지 않은 답을 빼고, 같은 주제에서 둘까지만 다섯 개를 고른다."""
        enrollment = profile.enrollment if profile else ""
        grade = profile.grade if profile else 0
        candidates = frequent_candidates(enrollment, grade, today.month)
        by_id = self._questions.index().by_id
        counts: Counter[str] = Counter()
        out: list[dict[str, str]] = []
        for row in self._questions.rows(candidates):
            q = by_id.get(str(row["id"]))
            if q is None or not q.sure or row["past"] or q.past(today):
                continue
            topic = topic_of_category(q.category)
            if counts[topic] >= PER_TOPIC_LIMIT:
                continue
            counts[topic] += 1
            out.append({"id": str(row["id"]), "question": undot(str(row["question"]))})
            if len(out) >= FREQUENT_LIMIT:
                break
        return out

    def _count(self, categories: tuple[str, ...], first: tuple[str, ...] = ()) -> int:
        return sum(len(g["items"]) for g in self._questions.by_category(categories, first))

    def _notices(self, profile: StudentProfile | None) -> dict[str, list[dict[str, object]]]:
        return self._feed.titled(profile, {t.id: t.can_apply for t in THEMES})

    def _rows(
        self, notices: dict[str, list[dict[str, object]]], today: date
    ) -> list[dict[str, object]]:
        dates = {t.id: self._dates(t, today) for t in THEMES}
        ordered = in_order(dates, {i: len(found) for i, found in notices.items()}, today)
        return [self._row(t, len(notices[t.id]), dates[t.id]) for t in ordered]

    def _row(self, theme: Theme, notices: int, dates: list[ThemeDate]) -> dict[str, object]:
        return {
            "id": theme.id,
            "title": theme.title,
            "notice_count": notices,
            "question_count": self._count(theme.categories, theme.questions),
            "next_date": dates[0].to_dict() if dates else None,
        }

    def _dates(self, theme: Theme, today: date) -> list[ThemeDate]:
        until = (today + timedelta(days=AHEAD_DAYS)).isoformat()
        found = [
            ThemeDate(name, e.start, e.end)
            for e in self._campus.list_calendar(start=today.isoformat(), end=until)
            if e.end >= today.isoformat()
            and theme.takes_date(name := calendar_name(e.title))
            and "신입생" not in name
        ]
        return sorted(found, key=lambda d: (d.starts_on, d.ends_on))[:DATES]
