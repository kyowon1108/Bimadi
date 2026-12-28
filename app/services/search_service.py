"""공지, 상황, 과거 공지, 질문이 함께 쓰는 검색. 검색어는 어디에도 남기지 않는다."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.domain.cache_stats import CacheStats
from app.domain.questions import QuestionIndex
from app.domain.ranking import normalize_title_key
from app.domain.search import (
    Lexicon,
    Normalizer,
    Place,
    Reading,
    SearchKit,
    SearchResult,
    Suggester,
    Suggestion,
    SuggestKind,
    build_search,
)
from app.domain.short_answer import SHORT_ANSWER_GUARD
from app.domain.themes import MORE, THEMES
from app.ports.repositories import NoticeRepository
from app.seed.guide import journeys as default_journeys
from app.services.kept_fresh import TURNS
from app.services.question_book import QuestionBook
from app.services.search_parts import (
    SituationIndex,
    UpcomingIndex,
    empty_search_payload,
    open_notices_from,
    search_fields,
)

if TYPE_CHECKING:
    from app.domain.notice import Notice
    from app.domain.student import StudentProfile
    from app.services.campus_services import NoticeFeedService
    from app.services.guide_service import GuideService
    from app.services.past_service import PastNoticeService

KST = timezone(timedelta(hours=9))
REBUILD_REST_S = 60.0
WORDS_AT_ONCE, BREATH_S = 25, 0.01
KEEP_BUILT_S = 300.0  # 공지가 잇달아 바뀔 때 짓기만 하지 않는다


@dataclass(frozen=True, slots=True)
class _Built:
    key: tuple[object, ...]
    kit: SearchKit
    normalizer: Normalizer
    situations: SituationIndex


class CampusSearch:
    """자료가 바뀌었을 때만 엔진을 다시 짓는다."""

    def __init__(
        self,
        notices: NoticeRepository,
        past: SqlitePastNoticeRepository,
        questions: QuestionBook,
        college_of: Mapping[str, str],
        *,
        refresh_behind: bool = False,
    ) -> None:
        """`refresh_behind`이면 새로 짓는 동안 옛 엔진으로 답한다."""
        self._notices = notices
        self._past = past
        self._questions = questions
        self._places = tuple(dict.fromkeys([*college_of, *college_of.values()]))
        self._refresh_behind = refresh_behind
        self._built: _Built | None = None
        self._suggester: tuple[tuple[object, ...], Suggester] | None = None
        self._suggester_lock = threading.Lock()
        self._upcoming_cache: tuple[tuple[object, ...], UpcomingIndex] | None = None
        self._building = False
        self._rest = 0.0  # 이때까지는 다시 짓지 않는다
        self._lock = threading.Lock()
        self.stats = CacheStats()

    def warm(self) -> None:
        """학생이 찾기 전에 미리 짓는다. 찾을 때 짓기 시작하면 그 계산이 답까지 늦춘다."""
        self._current()

    def warm_suggestions(self) -> None:
        """자동 완성은 낱말마다 공지 수를 세느라 오래 걸린다. 검색이 기다리지 않게 따로 짓는다."""
        built = self._current()
        if self._suggester is None:
            with TURNS.turn("suggest"):
                self._suggestions(built, gently=True)

    def notices(self, query: str, exact: bool = False) -> SearchResult:
        return self._current().kit.engine.search(query, exact)

    def read(self, query: str, exact: bool = False) -> Reading:
        return self._current().kit.reader.read(query, exact)

    def suggest(self, query: str, kinds: Iterable[str] = ()) -> list[dict[str, str]]:
        wanted = [SuggestKind(k) for k in kinds if k in set(SuggestKind)] or tuple(SuggestKind)
        now = self._current()
        suggester = self._suggestions(now)
        found = suggester.suggest(query, wanted)
        if not found:
            corrected = now.kit.reader.read(query).corrected
            found = suggester.suggest(corrected, wanted) if corrected else []
        return [s.to_dict() for s in found]

    def search_all(
        self,
        query: str,
        *,
        exact: bool = False,
        profile: StudentProfile | None = None,
        feed: NoticeFeedService,
        guide: GuideService,
        past_service: PastNoticeService,
    ) -> dict[str, Any]:
        """찾기 화면을 한 번에 그릴 결과. 이미 지어 둔 색인과 개정 번호를 한 번만 읽는다."""
        clean = query.strip()
        if not clean:
            return empty_search_payload()

        now = datetime.now(KST).replace(tzinfo=None)
        rev = self._notices.revision()
        q_index = self._questions.index()
        past_count = self._past.count()
        built = self._current(rev=rev, q_index=q_index, past_count=past_count, now=now)

        reading = built.kit.reader.read(clean, exact)
        corrected = "" if exact else reading.corrected
        notice_hit = built.kit.engine.search_reading(reading)

        cards = feed.source_cards(rev=rev)
        feed_res = feed.get_feed(
            profile,
            query=clean,
            exact=exact,
            include_closed=True,
            found_override=notice_hit,
            source_override=cards,
            has_real_override=bool(cards),
        )
        raw_notices = feed_res.get("items")
        all_notices = list(raw_notices) if isinstance(raw_notices, list) else []
        has_title_notice = any(str(n.get("id", "")) in notice_hit.title_ids for n in all_notices)

        places = [notice_hit.places.get(str(n.get("id", "")), 0) for n in all_notices]
        named = max((k for k, p in enumerate(places, 1) if p >= Place.IN_CONDITIONS), default=0)

        situations = built.situations.search(reading, built.kit, guide, profile, cards=cards)

        upcoming_index = self._upcoming_index(
            (rev, past_count, now.date()), past_service, built.normalizer, notice_rev=rev
        )
        upcoming = upcoming_index.search(reading, built.kit, open_notices_from(cards, now))

        q_rows = self._questions.search(
            corrected or clean, limit=100, index=q_index, notice_rev=rev
        )
        by_qid = q_index.by_id
        questions = [
            {**row, "short": SHORT_ANSWER_GUARD.for_question(by_qid.get(str(row.get("id", ""))))}
            for row in q_rows
        ]

        if len(clean) >= 2:
            live_ids = {n.id for n in cards}
            past_res = past_service.search(reading, profile, page=1, live_ids=live_ids)
            past_total = int(past_res["total"])  # type: ignore[arg-type]
            past_page = {
                "items": past_res["items"],
                "total": past_total,
                "page": int(past_res["page"]),  # type: ignore[arg-type]
                "pages": int(past_res["pages"]),  # type: ignore[arg-type]
            }
        else:
            past_total = 0
            past_page = {"items": [], "total": 0, "page": 1, "pages": 1}

        return {
            "query": clean,
            "corrected": corrected,
            "in_conditions_only": notice_hit.in_conditions_only,
            "has_title_notice": has_title_notice,
            "situations": situations,
            "notices": all_notices,
            # 본문에만 스친 공지. 마감순으로 세워도 제목에 맞는 것보다 뒤에 둔다
            "passing_ids": [n["id"] for n in all_notices[named:]] if named else [],
            "upcoming": upcoming,
            "questions": questions,
            "past": past_page,
            "counts": {
                "notice": len(all_notices),
                "upcoming": len(upcoming),
                "ask": len(questions),
                "situations": len(situations),
                "past": past_total,
            },
        }

    def _upcoming_index(
        self,
        key: tuple[object, ...],
        past_service: PastNoticeService,
        normalizer: Normalizer,
        *,
        notice_rev: int,
    ) -> UpcomingIndex:
        with self._lock:
            cached = self._upcoming_cache
            if cached is not None and cached[0] == key:
                return cached[1]
        items = past_service.upcoming_usual(limit=100, notice_rev=notice_rev)
        index = UpcomingIndex(items, normalizer)
        with self._lock:
            self._upcoming_cache = (key, index)
        return index

    def _current(
        self,
        *,
        rev: int | None = None,
        q_index: QuestionIndex | None = None,
        past_count: int | None = None,
        now: datetime | None = None,
    ) -> _Built:
        with self._lock:
            at = now or datetime.now(KST).replace(tzinfo=None)  # 공지의 마감에도 시간대가 없다
            notice_rev = self._notices.revision() if rev is None else rev
            book_index = self._questions.index() if q_index is None else q_index
            count = self._past.count() if past_count is None else past_count
            key = (notice_rev, count, id(book_index), at.date())
            if self._built is not None and self._built.key == key:
                self.stats.hits += 1
            else:
                self.stats.misses += 1
            if self._built is None or (self._built.key != key and not self._refresh_behind):
                self._built = self._build(key, at, book_index)
            elif self._built.key != key and not self._building and time.monotonic() > self._rest:
                self._building = True
                try:
                    threading.Thread(
                        target=self._rebuild, args=(key, at, book_index), daemon=True
                    ).start()
                except RuntimeError:  # 스레드를 더 만들 수 없다. 다음 검색 때 다시 한다
                    self._building = False
            return self._built

    def _rebuild(self, key: tuple[object, ...], now: datetime, book_index: QuestionIndex) -> None:
        try:
            with TURNS.turn("search"):
                built = self._build(key, now, book_index)
                suggester = self._build_suggester(built, gently=True)
            self._built, self._suggester = built, (key, suggester)
            self._rest = time.monotonic() + KEEP_BUILT_S
        except Exception as exc:  # 옛 엔진으로 계속 답하고 다음 검색 때 다시 짓는다
            self._rest = time.monotonic() + REBUILD_REST_S
            print(f"[search] 다시 짓지 못했다: {type(exc).__name__}", flush=True)
        finally:
            self._building = False

    def _suggestions(self, built: _Built, gently: bool = False) -> Suggester:
        """처음 한 번은 여기서 짓고, 그 뒤에는 `_rebuild`가 엔진과 함께 바꾼다."""
        with self._suggester_lock:
            kept = self._suggester
            if kept is None or (kept[0] != built.key and not self._refresh_behind):
                kept = self._suggester = (built.key, self._build_suggester(built, gently))
            return kept[1]

    def _build(self, key: tuple[object, ...], now: datetime, book_index: QuestionIndex) -> _Built:
        started = time.perf_counter()
        built = self._read_and_build(key, now, book_index)
        self.stats.built(time.perf_counter() - started)
        return built

    def _read_and_build(
        self, key: tuple[object, ...], now: datetime, book_index: QuestionIndex
    ) -> _Built:
        bodies = self._notices.list_body_texts()
        notices: list[Notice] = [n for n in self._notices.list_cards() if not n.is_ad]
        questions = book_index.questions
        phrasings = [p for q in questions for p in q.phrasings]
        journeys = [j for t in (*THEMES, *MORE) for j in default_journeys().of_theme(t.id)]
        journey_names = [f"{j.tab} {j.label} {j.task}" for j in journeys]
        kit = build_search(
            {n.id: search_fields(n, bodies.get(n.id, "")) for n in notices},
            other_names=[
                *journey_names,
                *self._past.titles(),
                *self._places,
            ],
            other_texts=[" ".join((q.answer, q.how_to, *q.conditions)) for q in questions],
            asked=phrasings,
        )
        normalizer = Normalizer()
        situations = SituationIndex(journeys, normalizer)
        return _Built(key, kit, normalizer, situations)

    def _build_suggester(self, built: _Built, gently: bool = False) -> Suggester:
        now = datetime.now(KST).replace(tzinfo=None)
        notices = [n for n in self._notices.list_cards() if not n.is_ad]
        questions = self._questions.index().questions
        once = {normalize_title_key(n.title): n for n in reversed(notices) if not n.is_closed(now)}
        return Suggester(
            [
                *self._words(built.kit, notices, gently),
                *(Suggestion(p, SuggestKind.DEPARTMENT) for p in self._places),
                *(Suggestion(q.title, SuggestKind.QUESTION, q.id) for q in questions),
                *(
                    Suggestion(n.title, SuggestKind.NOTICE, n.id, _day_number(n.posted_at))
                    for n in once.values()
                ),
            ],
            built.normalizer,
            Lexicon(),
        )

    @staticmethod
    def _words(kit: SearchKit, notices: list[Notice], gently: bool = False) -> list[Suggestion]:
        """주제어와 아는 말 가운데 실제로 공지가 나오는 것. 많이 나오는 말이 먼저다.

        `gently`이면 사이사이 쉰다. 뒤에서 세는 동안에도 학생의 검색이 먼저 돈다.
        """
        words = {*(t for n in notices for t in n.topics), *Lexicon().words}
        found = []
        for k, word in enumerate(sorted(words), 1):
            if n := kit.engine.count(word):
                found.append(Suggestion(word, SuggestKind.WORD, weight=n))
            if gently and k % WORDS_AT_ONCE == 0:
                time.sleep(BREATH_S)
        return found


def _day_number(day: str) -> float:
    digits = day[:10].replace("-", "")
    return float(digits) if digits.isdigit() else 0.0
