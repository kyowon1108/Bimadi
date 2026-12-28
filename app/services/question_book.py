"""자주 묻는 질문 화면과 검색. 자료는 KW Campus의 새 판을 하루 한 번 받아 바꾼다.

받지 못하거나 서명이 맞지 않으면 갖고 있던 판을 그대로 쓴다. 검색어는 남기지 않는다.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Set
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.adapters.ai.redactor import PiiRedactor
from app.adapters.db.question_repository import SqliteQuestionRepository
from app.adapters.db.repositories import SqliteCampusInfoRepository
from app.adapters.question_source import FAQ, LINKS, BadRelease, SignedQuestionSource
from app.domain.emphasis import mark
from app.domain.newer_notice import (
    Folding,
    Post,
    PostedNotices,
    Renewal,
    folding_of,
    is_about,
    is_outdated,
    set_aside,
)
from app.domain.next_date import NextDate, Unsure
from app.domain.passing_lines import (
    AS_WRITTEN,
    LinesToday,
    for_people_to_fix,
    lines_on,
    question_on,
    shape_on,
)
from app.domain.plain_words import undot
from app.domain.questions import (
    GROUPS,
    Question,
    QuestionIndex,
    parse_questions,
    scholarship_names,
    topic_words,
)
from app.domain.related_notice_rules import NoticeRule
from app.domain.related_notices import notice_rule_for
from app.domain.told_days import ToldDay, told_days
from app.ports.repositories import NoticeRepository
from app.seed.asks import ask_of
from app.seed.checked_answers import with_added, with_checked
from app.seed.guide import shape_of
from app.seed.passing_lines import passing_lines
from app.services.kept_fresh import KeptFresh
from app.services.next_dates import NextDates

KST = ZoneInfo("Asia/Seoul")
CHECK_EVERY_S = 24 * 3600.0
RETRY_S = 3600.0
MIN_QUESTIONS = 50  # 이보다 적으면 자료가 깨진 것으로 보고 바꾸지 않는다
VIEW_FOR_S = 600.0
NOW_DAYS = 60
NOW_LIMIT = 5
SHORTCUTS = 3
RELATED = 3
NOTICES_REST_S = 5.0
TOLD_DAYS = 365  # 이보다 오래된 날은 지난 일정이 아니라 제도가 바뀐 때다
# 일정 이름에서 해마다 바뀌는 말. `2027학년도 1학기 휴학신청` → `휴학신청`
_TERM = re.compile(r"\d{4}(?:학년도|년도?)|[1-4]학기|\([^)]*\)|[\[\]]")

_WHEN_WHERE = re.compile(r"언제|어디서|어떻게")

_redactor = PiiRedactor()


def _cleaned(body: bytes) -> bytes:
    """개인 전화번호와 메일은 저장하기 전에 가린다."""
    return _redactor.redact(body.decode("utf-8")).encode()


def _load(
    files: dict[str, bytes], *, added: bool = True
) -> tuple[QuestionIndex, dict[str, list[dict[str, str]]]]:
    """저장한 자료를 읽는다. 받은 자료가 이 꼴이 아니면 저장하지 않는다."""
    questions = parse_questions(json.loads(files.get(FAQ, b"{}")))
    raw = json.loads(files.get(LINKS, b"{}"))
    links = raw.get("links", {}) if isinstance(raw, dict) else None
    if not isinstance(links, dict) or not all(isinstance(v, list) for v in links.values()):
        raise BadRelease("이어진 공지 목록의 꼴이 다르다")
    kept = {
        k: [x for x in v if isinstance(x, dict) and all(isinstance(t, str) for t in x.values())]
        for k, v in links.items()
    }
    known = with_checked(questions)
    return QuestionIndex(with_added(known) if added else known), kept


@dataclass(frozen=True, slots=True)
class _Announced:
    """답마다 이어진 공고. 근거로 쓴 공고보다 나중 학기의 것과, 지금 열 수 있는 근거.

    `review`는 새 공고가 나온 답 전부, `newer`는 그 가운데 화면에도 새 공고를 보일 답이다.
    `to_fix`는 옛 학기의 말이 글에 남은 답이다. 나머지는 새 공고가 나와도 고칠 것이 없다.
    `day`의 답으로 견줬다. 접을 줄을 차례로 적어 두므로 화면에도 그날의 답을 보인다.
    """

    day: date

    review: dict[str, Renewal]
    newer: dict[str, tuple[Renewal, Folding]]
    basis: dict[str, Post]
    to_fix: frozenset[str] = frozenset()
    lines: Mapping[str, LinesToday] = field(default_factory=dict)  # 때를 타는 줄이 있는 답


class QuestionBook:
    def __init__(
        self,
        repo: SqliteQuestionRepository,
        campus: SqliteCampusInfoRepository,
        source: SignedQuestionSource,
        notices: NoticeRepository | None = None,
        *,
        next_dates: NextDates | None = None,
        now: Callable[[], float] = time.time,
        refresh_behind: bool = False,
    ) -> None:
        self._next_dates = next_dates
        self._repo = repo
        self._campus = campus
        self._source = source
        self._notices = notices
        self._now = now
        self._next_check = 0.0
        self._lock = threading.Lock()
        self._shown: (
            tuple[
                tuple[QuestionIndex, date, Set[str], Set[str]],
                float,
                dict[str, Any],
                list[dict[str, Any]],
            ]
            | None
        ) = None
        self._announcements: KeptFresh[_Announced] = KeptFresh(
            "answers", behind=refresh_behind, rest_s=NOTICES_REST_S
        )
        self._loaded: tuple[int, QuestionIndex, dict[str, list[dict[str, str]]]] | None = None

    def _today(self) -> date:
        return datetime.fromtimestamp(self._now(), KST).date()

    def step(self) -> bool:
        """새 판이 있으면 받는다. 바꿨으면 참."""
        if not self._source.configured or self._now() < self._next_check:
            return False
        self._next_check = self._now() + RETRY_S
        try:
            release = self._source.fetch(self._repo.version())
            if release is not None:
                files = {name: _cleaned(body) for name, body in release.files.items()}
                count = len(_load(files, added=False)[0].questions)  # 받은 것만 센다
                if count < MIN_QUESTIONS:
                    raise BadRelease(f"질문이 {count}개뿐이다")
        except (httpx.HTTPError, BadRelease, ValueError) as error:
            print(f"[questions] 받지 못했다: {type(error).__name__}", flush=True)
            return False
        self._next_check = self._now() + CHECK_EVERY_S
        if release is None:
            return False
        self._repo.replace(release.version, files)
        print(f"[questions] 새 판 {release.version}, 질문 {count}개", flush=True)
        return True

    def _book(self) -> tuple[QuestionIndex, dict[str, list[dict[str, str]]]]:
        with self._lock:
            version = self._repo.version()
            if self._loaded is None or self._loaded[0] != version:
                self._loaded = (version, *_load(self._repo.files()))
                self._shown = None
            return self._loaded[1], self._loaded[2]

    def index(self) -> QuestionIndex:
        return self._book()[0]

    def warm(self) -> None:
        """새 공지가 들어왔으면 학생이 열기 전에 미리 견줘 둔다."""
        self._announced()

    def _announced(
        self, *, index: QuestionIndex | None = None, notice_rev: int | None = None
    ) -> _Announced:
        """답의 근거와 모인 공지를 견준 것. 공지나 질문 자료가 바뀌었을 때만 다시 견준다."""
        if self._notices is None:
            day = self._today()
            return _Announced(day, {}, {}, {}, lines=self._lines(day))
        book_index = index if index is not None else self._book()[0]
        rev = notice_rev if notice_rev is not None else self._notices.revision()
        day = self._today()
        return self._announcements.get(
            (book_index, rev, day), lambda: self._compare(book_index, self._notices, day)
        )

    def _compare(self, index: QuestionIndex, notices: NoticeRepository, day: date) -> _Announced:
        posted = PostedNotices(
            Post(n.title, n.source_url, n.id, n.posted_at)
            for n in notices.list_cards()
            if not n.is_ad
        )
        review, newer, basis = {}, {}, {}
        to_fix = set()
        lines = self._lines(day)
        for q in index.questions:
            cited = [Post(s.title, s.url) for s in q.sources]
            if renewal := posted.renewal(cited):
                review[q.id] = renewal
                folding = folding_of(self._answer(q, day, lines), renewal)
                if folding != Folding():
                    to_fix.add(q.id)
                # 옛 날짜가 없는 답에는 새 공고가 묻는 말과 닿을 때만 보인다
                asked = [*q.phrasings, q.category]
                if folding.shown and (folding != Folding() or is_about(renewal.new.title, asked)):
                    newer[q.id] = (renewal, folding)
                    continue
            if post := posted.basis(cited):
                basis[q.id] = post
        return _Announced(day, review, newer, basis, frozenset(to_fix), lines)

    def _lines(self, day: date) -> dict[str, LinesToday]:
        """때를 타는 줄이 있는 답마다 오늘 바꿔 보일 것."""
        find = self._next_dates.finder(day) if self._next_dates else lambda _: None
        return {key: lines_on(lines, day, find) for key, lines in passing_lines().items()}

    def _answer(
        self,
        q: Question,
        day: date,
        lines: Mapping[str, LinesToday],
        editions: dict[int, int] | None = None,
    ) -> dict[str, Any]:
        """그날의 답. 때가 지난 줄은 새 공고의 날로 채워졌거나 빠져 있다."""
        today = lines.get(q.id, AS_WRITTEN)
        shown = question_on(q, today)
        return {**shown.to_dict(day, editions or {}), "shape": self._shape(q, today)}

    def _past(
        self, *, index: QuestionIndex | None = None, notice_rev: int | None = None
    ) -> Set[str]:
        """`지난 학기`를 붙일 답. 새 공고가 나와 옛 날짜를 모두 접은 답에는 붙이지 않는다."""
        book_index = index if index is not None else self._book()[0]
        today = self._today()
        newer = self._announced(index=book_index, notice_rev=notice_rev).newer
        folded = {key for key, (_, folding) in newer.items() if folding.clean}
        marked = {key for key, (_, folding) in newer.items() if folding.past}
        return marked | {q.id for q in book_index.questions if q.past(today) and q.id not in folded}

    def _gone(
        self, past: Set[str], *, index: QuestionIndex | None = None, notice_rev: int | None = None
    ) -> Set[str]:
        """뒤에 둘 답. 새 공고가 나온 답은 지난 것이어도 새 공고로 가는 길이라 제자리에 둔다.

        찾는 답이 말없이 사라지지 않게 목록과 바로가기에서는 빼지 않는다. 곁들여 권하는 비슷한
        질문과 다가오는 일정의 질문에서만 뺀다.
        """
        return past - self._announced(index=index, notice_rev=notice_rev).newer.keys()

    def _row(self, q: Question, past: Set[str]) -> dict[str, Any]:
        return {**q.to_row(self._today()), "past": q.id in past}

    def to_review(self) -> list[dict[str, Any]]:
        """근거로 쓴 공고가 새로 나와 다시 볼 답."""
        by_id = self._book()[0].by_id
        return [
            {
                "id": key,
                "question": by_id[key].title,
                "category": by_id[key].category,
                "old": {"title": r.old.title, "url": r.old.url},
                "newer": {
                    "notice_id": r.new.id,
                    "title": r.new.title,
                    "posted_at": r.new.posted_at,
                    "url": r.new.url,
                },
            }
            for key, r in self._announced().review.items()
            if key in by_id
        ]

    def left_behind(self) -> list[tuple[str, str, Post]]:
        """새 공고가 나왔는데 옛 학기의 말이 남은 답의 번호, 제목, 새 공고."""
        by_id, announced = self._book()[0].by_id, self._announced()
        return [
            (key, by_id[key].title, renewal.new)
            for key, renewal in announced.review.items()
            if key in announced.to_fix and key in by_id
        ]

    def revised(self) -> list[tuple[str, str]]:
        """근거로 삼은 규정이 그 뒤에 개정된 답의 번호와 제목."""
        editions = {seq: edition for seq, (edition, _) in self._repo.editions().items()}
        return [(q.id, q.title) for q in self._book()[0].questions if q.revised(editions)]

    def expiring(self, since: str, until: str) -> list[tuple[str, str, str]]:
        """적힌 날짜가 이 사이에 지나는 답의 번호, 제목, 마지막 날."""
        return [
            (q.id, q.title, q.valid_until)
            for q in self._book()[0].questions
            if q.valid_until and since <= q.valid_until <= until
        ]

    def told(self, today: date) -> list[tuple[str, str, ToldDay]]:
        """글에 적힌 때가 지나면 틀리는 답의 번호, 제목, 가장 먼저 지나는 문장.

        `지난 학기`가 붙은 답과 옛 학기의 말이 남은 답은 이미 다시 볼 것에 있다. 유효한
        날을 따로 적은 답은 그날을 믿고 `예정`만 본다.
        """
        seen = self._announced().to_fix
        oldest = today - timedelta(days=TOLD_DAYS)
        out = []
        for q in self._book()[0].questions:
            if q.past(today) or q.id in seen:
                continue
            shown = question_on(q, for_people_to_fix(passing_lines().get(q.id, ()), today))
            days = [
                d
                for d in told_days([*shown.answer.split("\n"), *shown.conditions, shown.how_to])
                if d.day >= oldest and (d.is_planned or not q.valid_until)
            ]
            if first := min(days, key=lambda d: d.day, default=None):
                out.append((q.id, q.title, first))
        return out

    def filled(self) -> list[tuple[str, str, NextDate]]:
        """새 공고의 날로 스스로 채운 답의 번호, 제목, 그 기간."""
        return [(k, t, one) for k, t, lines in self._timed() for one in lines.filled]

    def unfilled(self) -> list[tuple[str, str, Unsure]]:
        """새 공고는 왔는데 채우지 못한 답의 번호, 제목, 까닭."""
        return [(k, t, one) for k, t, lines in self._timed() for one in lines.unsure]

    def _timed(self) -> Iterator[tuple[str, str, LinesToday]]:
        by_id = self._book()[0].by_id
        for key, lines in self._announced().lines.items():
            if key in by_id:
                yield key, by_id[key].title, lines

    def cited_rules(self) -> set[int]:
        """답이 근거로 인용한 규정 번호. rule_reader가 이 규정들의 판 번호를 본다."""
        editions = (s.rule_edition for q in self._book()[0].questions for s in q.sources)
        return {e[0] for e in editions if e is not None}

    def overview(self) -> dict[str, Any]:
        """묶음과 분류별 질문 전부. 날짜가 지난 답은 새 공고가 없으면 분류의 끝에 둔다."""
        return self._today_view()[0]

    def _today_view(
        self, *, index: QuestionIndex | None = None, notice_rev: int | None = None
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """첫 화면과 다가오는 질문. 모두에게 같으므로 잠시 두고 쓴다."""
        book_index = index if index is not None else self._book()[0]
        past = self._past(index=book_index, notice_rev=notice_rev)
        gone = self._gone(past, index=book_index, notice_rev=notice_rev)
        key = (book_index, self._today(), past, gone)
        shown = self._shown
        if shown is None or shown[0] != key or self._now() >= shown[1]:
            now = self._for_now(index=book_index, past=past, gone=gone)
            view = self._groups()
            shown = (key, self._now() + VIEW_FOR_S, {"now": now, "groups": view}, now)
            self._shown = shown
        return shown[2], shown[3]

    def _groups(self) -> list[dict[str, Any]]:
        index, past = self._book()[0], self._past()
        gone = self._gone(past)
        groups = []
        for key, name, categories in GROUPS:
            mine = [q for q in index.questions if q.group == key]
            order = [*categories, *dict.fromkeys(q.category for q in mine)]
            sections = []
            for category in dict.fromkeys(order):
                items = sorted(
                    (q for q in mine if q.category == category), key=lambda q: q.id in gone
                )
                if items:
                    sections.append(
                        {"name": undot(category), "items": [self._row(q, past) for q in items]}
                    )
            if sections:
                groups.append({"key": key, "name": name, "sections": sections})
        return groups

    def _for_now(
        self,
        *,
        index: QuestionIndex | None = None,
        past: Set[str] | None = None,
        gone: Set[str] | None = None,
    ) -> list[dict[str, Any]]:
        """두 달 안의 학사일정과 이어진 질문. 일정마다 하나씩 고른다."""
        book_index = index if index is not None else self._book()[0]
        today = self._today()
        past_set = past if past is not None else self._past(index=book_index)
        gone_set = gone if gone is not None else self._gone(past_set, index=book_index)
        until = (today + timedelta(days=NOW_DAYS)).isoformat()
        out: dict[str, dict[str, Any]] = {}
        for event in self._campus.list_calendar(start=today.isoformat(), end=until):
            name = " ".join(_TERM.sub(" ", event.title).replace("신청", " 신청").split())
            found = [
                h.question
                for h in book_index.search(name, 5)
                if h.strong
                and h.asked
                and h.question.id not in gone_set
                and h.question.id not in out
            ]
            if found:  # 일정이 다가올 때는 언제, 어디서 하는지가 먼저다
                q = next((q for q in found if _WHEN_WHERE.search(q.title)), found[0])
                when = {"title": name, "start": event.start, "end": event.end}
                out[q.id] = {**self._row(q, past_set), "event": when}
        return list(out.values())[:NOW_LIMIT]

    def search(
        self,
        query: str,
        limit: int = 20,
        *,
        index: QuestionIndex | None = None,
        notice_rev: int | None = None,
    ) -> list[dict[str, Any]]:
        """다가오는 일정과 이어진 질문은 날짜와 함께 맨 앞에 둔다."""
        book_index = index if index is not None else self._book()[0]
        past = self._past(index=book_index, notice_rev=notice_rev)
        found = book_index.search(query, limit)
        words = topic_words(query)
        # 문장으로 물으면 결과를 많이 자른다. `휴학 언제까지`의 날짜가 함께 잘리면 안 된다
        soon = [
            q
            for q in self._today_view(index=book_index, notice_rev=notice_rev)[1]
            if words and all(w in q["event"]["title"].replace(" ", "") for w in words)
        ]
        first = {q["id"] for q in soon}
        return soon + [self._row(h.question, past) for h in found if h.question.id not in first]

    def rows(self, question_ids: Iterable[str]) -> list[dict[str, Any]]:
        """고른 질문을 그 순서대로. 때가 지난 답은 빼지 않고 뒤에 둔다."""
        by_id, past = self._book()[0].by_id, self._past()
        gone = self._gone(past)
        found = sorted((i for i in question_ids if i in by_id), key=lambda i: i in gone)
        return [self._row(by_id[i], past) for i in found]

    def by_category(
        self, categories: Iterable[str], first: Iterable[str] = ()
    ) -> list[dict[str, Any]]:
        """분류마다 묶은 질문. 먼저 볼 것은 이름 없는 묶음으로 맨 앞에 한 번만 나온다."""
        past = self._past()
        gone = self._gone(past)
        picked = self.rows(first)
        shown = {q["id"] for q in picked}
        groups = [{"label": "", "items": picked}] if picked else []
        for name in categories:
            rows = [
                self._row(q, past)
                for q in self._book()[0].questions
                if q.category == name and q.id not in shown
            ]
            if rows:
                rows.sort(key=lambda r: r["id"] in gone)
                groups.append({"label": undot(name), "items": rows})
        return groups

    def shortcuts(self, query: str) -> list[dict[str, Any]]:
        """공지 검색 결과에 함께 보일 질문. 찾는 말이 질문 문장에 든 것만 고른다."""
        past = self._past()
        gone = self._gone(past)
        hits = self._book()[0].search(query, 10)
        found = [h.question for h in hits if h.strong and h.asked]
        found.sort(key=lambda q: q.id in gone)
        return [self._row(q, past) for q in found[:SHORTCUTS]]

    def nearest(self, query: str) -> list[dict[str, Any]]:
        """결과가 없을 때 건네줄 비슷한 질문 하나."""
        past = self._past()
        gone = self._gone(past)
        found = [h.question for h in self._book()[0].alike(query)]
        found.sort(key=lambda q: q.id in gone)
        return [self._row(q, past) for q in found[:1]]

    def detail(self, question_id: str, near: Iterable[str] = ()) -> dict[str, Any] | None:
        """답 하나. `near`는 같은 상황의 질문이라 비슷한 질문보다 앞에 둔다."""
        index = self._book()[0]
        found = index.by_id.get(question_id)
        if found is None:
            return None
        editions = {seq: edition for seq, (edition, _) in self._repo.editions().items()}
        announced, past = self._announced(), self._past()
        renewal, folding = announced.newer.get(found.id, (None, None))
        post = renewal.new if renewal else announced.basis.get(found.id)
        lines = announced.lines.get(found.id, AS_WRITTEN)
        if lines.filled and (folding is None or folding == Folding()):
            told = lines.filled[0]  # 채운 날짜는 그 공고와 함께 보인다
            renewal, post = None, Post(told.title, told.url, told.notice_id, told.posted_at)
        ask = ask_of(found.id, found.fingerprint)
        answer = {
            **self._answer(found, announced.day, announced.lines, editions),
            **self._row(found, past),
            "related": self._related(found, near, past),
            "announcement": {
                "kind": "newer" if renewal else "basis",
                "notice_id": post.id,
                "title": post.title,
                "posted_at": post.posted_at,
            }
            if post
            else None,
            "outdated": None,
            "ask": "" if (r := announced.review.get(found.id)) and is_outdated(ask, r) else ask,
        }
        return set_aside(answer, renewal, folding) if renewal and folding else answer

    def _related(
        self, found: Question, near: Iterable[str], past: Set[str]
    ) -> list[dict[str, Any]]:
        """같은 상황의 질문이 먼저, 나머지는 비슷한 질문. 저마다 내용이 가까운 것이 앞이다."""
        index, gone = self._book()[0], self._gone(past)
        alike = [h.question for h in index.alike(found.title)]
        close = {q.id: at for at, q in enumerate(alike)}
        same = [index.by_id[i] for i in near if i in index.by_id and i not in gone]
        same.sort(key=lambda q: close.get(q.id, len(close)))
        alike = [q for q in alike[:8] if q.group == found.group]
        picked = {q.id: q for q in [*same, *alike] if q.id != found.id}
        return [self._row(q, past) for q in list(picked.values())[:RELATED]]

    def office(self, question_id: str) -> dict[str, Any] | None:
        """담당 부서만. 비슷한 질문까지 찾지 않는다."""
        found = self._book()[0].by_id.get(question_id)
        return found.to_dict(self._today(), {})["office"] if found else None

    @staticmethod
    def _shape(found: Question, today: LinesToday = AS_WRITTEN) -> dict[str, Any] | None:
        """한눈에 보이게 옮긴 모양. 답이 그 뒤에 바뀌었거나 자료가 서로 다르면 원래 글을 보인다."""
        shape = shape_of(found.id, found.fingerprint) if found.sure else None
        if shape is None:
            return None
        shape = shape_on(shape, today)
        shown: set[str] = set()
        return {
            "short": shape["short"],
            "figure": shape["figure"],
            "points": [mark(x, shown) for x in shape["points"]],
            "steps": [{**s, "text": mark(s["text"])} for s in shape["steps"]],
            "warn": [mark(x) for x in shape["warn"]],
            "cases": [{"if": c["if"], "then": mark(c["then"])} for c in shape["cases"]],
            "contacts": shape["contacts"],
        }

    def notice_rule(self, question_id: str) -> NoticeRule:
        """이 질문의 상황과 이어진 공지를 찾고 거르는 단일 규칙."""
        index, links = self._book()
        found = index.by_id.get(question_id)
        if found is None:
            return NoticeRule()
        kinds = [w for w in scholarship_names(found.title) if w != "장학금"]
        return notice_rule_for(
            found.category, found.title, links.get(found.category, []), kinds, has_links=bool(links)
        )

    def notice_links(self, question_id: str) -> list[dict[str, str]]:
        """이 질문의 상황과 이어진 공지를 찾는 말."""
        return self.notice_rule(question_id).queries()

    def suits(self, question_id: str, title: str) -> bool:
        """이은 공지가 이 질문의 상황과 맞는가."""
        return self.notice_rule(question_id).matches(title)
