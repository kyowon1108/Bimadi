"""`내 일정`의 이번 학기 할 일. 가이드의 단계에 학생이 어디까지 했는지를 붙인다.

할 일에는 일정에 등록한 마감만 들어온다. 찜만 한 공지는 없다.
끝낸 사실은 한 곳에만 적는다. 등록한 마감의 것은 그 마감에, 등록하지 않은 단계의 것은 단계에 적는다.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.adapters.db.term_repository import SqliteTermRepository
from app.domain.deadline_audience import grades_in, same_application
from app.domain.deadline_change import MovedDeadlines
from app.domain.journeys import Journey, JourneyBook
from app.domain.notice import Notice
from app.domain.periods import Period, When
from app.domain.plain_words import undot
from app.domain.student import BookmarkItem, PickedDeadline, StudentProfile
from app.domain.term import Term
from app.domain.term_task import (
    ASK_DAYS,
    TUITION_KEY,
    TUITION_PAYMENT_NOTICE,
    Begun,
    Posting,
    TaskStep,
    TaskSteps,
    can_follow_journey,
    group_term_view,
    pick_step_period,
    shape_coming_task,
    shape_task,
)
from app.services.campus_services import NoticeFeedService, Registered, ScheduleService
from app.services.guide_service import WHOLE_SCHOOL, GuideService
from app.services.opening_service import OpeningService
from app.services.past_service import PastNoticeService

KST = ZoneInfo("Asia/Seoul")
# 고르지 않아도 누구나 해마다 하는 일. 휴학 중이면 복학 안에 등록과 수강신청이 들어 있다
FOR_ENROLLED = ("tuition/national", "tuition/pay", "enroll/apply")
FOR_ON_LEAVE = ("leave/return",)
_NOTICE = "notice:"
Done = Mapping[tuple[str, str], str]


@dataclass(slots=True)
class _Guided:
    """가이드의 상황 하나와, 그 상황으로 이어진 등록한 마감."""

    journey: Journey
    saved: list[Registered] = field(default_factory=list)
    is_followed: bool = False  # 찜하지 않고 가이드에서 알림을 켰다

    def key(self, term: Term) -> str:
        return f"{self.journey.key}:{term.id}"

    def saved_for(self, step: str) -> Registered | None:
        """이 단계를 맡은 마감. 단과대학마다 갈린 날을 모두 등록했으면 아직 남은 날이다."""
        found = self.all_for(step)
        return next((s for s in found if s.is_open), found[-1] if found else None)

    def all_for(self, step: str) -> list[Registered]:
        return [s for s in self.saved if self.step_of(s) == step]

    def done_at(self, step: str) -> str:
        return min((s.done_at for s in self.all_for(step) if s.done_at), default="")

    def step_of(self, saved: Registered) -> str:
        return self.journey.step_named_by(_title(saved), saved.label)


@dataclass(slots=True)
class _Sorted:
    guided: dict[str, _Guided]
    alone: dict[str, list[Registered]] = field(default_factory=dict)  # 공지마다

    def of_notice(self, same: Collection[str], step: str) -> Registered | None:
        """가이드에 없는 공지의 마감 하나. 이름이 달라도 마감이 하나뿐이면 그것이다."""
        found = next((group for uid, group in self.alone.items() if uid in same), [])
        named = next((m for m in found if m.name in (step, undot(step))), None)
        return named or (found[0] if len(found) == 1 else None)


class TermService:
    def __init__(
        self,
        book: JourneyBook,
        guide: GuideService,
        schedule: ScheduleService,
        feed: NoticeFeedService,
        openings: OpeningService,
        past: PastNoticeService,
        steps: SqliteTermRepository,
        *,
        moved: Callable[[], MovedDeadlines] = MovedDeadlines,
        now: Callable[[], datetime] = lambda: datetime.now(KST).replace(tzinfo=None),
    ) -> None:
        self._moved = moved
        self._book = book
        self._guide = guide
        self._schedule = schedule
        self._feed = feed
        self._openings = openings
        self._past = past
        self._steps = steps
        self._now = now

    def view(self, profile: StudentProfile | None) -> dict[str, Any]:
        """지금 할 일, 기다리는 중, 완료. 하나도 못 한 채 지난 일은 싣지 않는다."""
        now = self._now()
        term = Term.at(now.date())
        coming = [i for i in self._past_items() if i["kind"] == "usual"]
        done = self._steps.done(profile.id) if profile else {}
        found = self._sort_saved(profile, term)
        notices = self._feed.for_students()
        notices_by_id = {n.id: n for n in notices}
        tasks = [
            *self._guided_tasks(
                found.guided, done, profile, term, now, coming, notices, notices_by_id
            ),
            *(
                self._notice_task(uid, mine, now, notices_by_id)
                for uid, mine in found.alone.items()
            ),
        ]
        belled = {t["bell"]["id"] for t in tasks if t["bell"] and t["bell"]["kind"] == "watch"}
        tasks += self._coming_tasks(profile, coming, belled)
        self._say_moved(tasks, found)
        return group_term_view(term.to_dict(), tasks)

    def _say_moved(self, tasks: Sequence[Mapping[str, Any]], found: _Sorted) -> None:
        """등록한 마감이 원문에서 바뀌었으면 그 단계에 표시한다."""
        saved = [m for g in found.guided.values() for m in g.saved]
        saved += [m for group in found.alone.values() for m in group]
        if not saved:
            return
        moved = self._moved()
        marked = {
            (m.notice_id, m.ends_at, m.label)
            for m in saved
            if moved.has(m.notice_id, m.label, m.ends_at)
        }
        for step in (s for t in tasks for s in t["steps"]):
            when = step["when"]
            if when and not step["done_at"]:
                here = when["notice_id"], when["ends_at"], when["deadline"]
                step["is_edited"] = here in marked

    def begun(self, profile: StudentProfile) -> Iterator[Begun]:
        """신청을 마친 이번 학기의 일. 고르지 않은 다음 단계의 마감까지 알리는 데 쓴다."""

        def is_begun(one: _Guided, key: str, done: Done) -> bool:
            return any(k == key for k, _ in done) or any(s.done_at for s in one.saved)

        for one, steps in self._steps_of_mine(profile, is_begun):
            first = one.journey.applies_with()
            if first and not any(s.title == first and s.done_at for s in steps.steps):
                continue  # 신청을 물렸다. 뒤의 단계만 적혀 있어도 알리지 않는다
            if since := min((s.done_at for s in steps.steps if s.done_at), default=""):
                yield Begun(one.journey.name, steps, since)

    def awaiting(self, profile: StudentProfile) -> Iterator[Begun]:
        """따로 예정 공지를 기다리는 일. 등록했거나 알림을 켰으면 신청했다고 적지 않아도 된다."""
        term = Term.at(self._now().date())
        followed = self._steps.followed_since(profile.id)

        def is_awaited(one: _Guided, key: str, _done: Done) -> bool:
            if one.journey.key == TUITION_KEY and one.is_followed:
                return True
            return bool(one.journey.applies_with()) and (bool(one.saved) or one.is_followed)

        for one, steps in self._steps_of_mine(profile, is_awaited):
            followed_at = followed.get(one.key(term), "")
            days = [s.saved_at for s in one.saved] + [s.done_at for s in steps.steps]
            if followed_at:
                days.append(followed_at)
            if since := min((d for d in days if d), default=""):
                yield Begun(one.journey.name, steps, since)

    def finished(self, profile: StudentProfile) -> set[tuple[str, str, str]]:
        """이미 끝낸 단계의 마감. 같은 신청의 다른 단과대학 날도 함께 끝난 것이다.

        가이드에서 끝낸 단계의 공지를 찜만 해 둔 것도 들어 있다. 학년을 고르지 않았으면 끝낸 단계와
        다른 학년의 날도 넣는다. 등록한 날은 고른 것이라 넣지 않는다.
        """
        now = self._now()
        term = Term.at(now.date())
        done = self._steps.done(profile.id)
        guided = self._sort_saved(profile, term).guided

        def is_done(one: _Guided, step: str) -> bool:
            return bool(one.done_at(step) or done.get((one.key(term), step)))

        found = {
            (mine.notice_id, mine.label, mine.ends_at)
            for one in guided.values()
            for mine in one.saved
            if is_done(one, one.step_of(mine))
        }
        for saved, notice, d in self._schedule.open_deadlines(profile, now):
            journey = (
                None if saved.is_registered else self._book.for_deadline(notice.title, d.label)
            )
            if journey is None:
                continue
            one = guided.get(journey.key) or _Guided(journey)
            step = journey.step_named_by(notice.title, d.label)
            finished = [s.title for s in journey.steps if is_done(one, s.title)]
            if step in finished or (not profile.grade and _is_other_grades(step, finished)):
                found.add((notice.id, d.label, d.ends_at))
        return found

    def _steps_of_mine(
        self, profile: StudentProfile, wanted: Callable[[_Guided, str, Done], bool]
    ) -> Iterator[tuple[_Guided, TaskSteps]]:
        now = self._now()
        term = Term.at(now.date())
        done = self._steps.done(profile.id)
        everything = self._sort_saved(profile, term).guided
        guided = {name: g for name, g in everything.items() if wanted(g, g.key(term), done)}
        if not guided:
            return
        notices = self._feed.for_students()
        notices_by_id = {n.id: n for n in notices}
        found = self._guide.task_steps((g.journey for g in guided.values()), profile, term, now)
        for name, one in guided.items():
            yield (
                one,
                self._steps_of(one, found[name], done, profile, term, now, notices, notices_by_id),
            )

    def mark(
        self,
        profile: StudentProfile,
        key: str,
        step: str,
        *,
        done: bool,
        at: datetime | None = None,
    ) -> bool:
        """단계를 끝냈다고 적거나 되돌린다. `at`은 되돌린 것을 다시 되돌릴 때 처음 끝낸 때다."""
        when = _utc(at) if done else ""
        term = Term.at(self._now().date())
        mine = self._sort_saved(profile, term)
        if key.startswith(_NOTICE):
            one = mine.of_notice(self._schedule.copies_of(key.removeprefix(_NOTICE)), step)
            if one is not None:
                self._schedule.finish(profile, one, when)
            return one is not None
        name, _, given = key.rpartition(":")
        journey = self._book.get(name)
        if journey is None or given != term.id or step not in journey.todos():
            return False
        guided = mine.guided.get(name) or _Guided(journey)
        if done:
            if saved := guided.saved_for(step):
                self._schedule.finish(profile, saved, when)
                return True
            self._steps.mark(profile.id, key, step, when)
            if step == journey.applies_with():
                self._steps.follow(profile.id, key, _utc(None))
            return True
        for saved in guided.all_for(step):
            if saved.done_at:
                self._schedule.finish(profile, saved, "")
        self._steps.unmark(profile.id, key, step)
        if step == journey.applies_with():
            self._steps.unfollow(profile.id, key)
        return True

    def follow(self, profile: StudentProfile, key: str, *, on: bool) -> bool:
        """아직 공지가 없는 학기 일(예: 등록금 납부)의 공고 알림을 켜거나 끈다."""
        term = Term.at(self._now().date())
        name, _, given = key.rpartition(":")
        journey = self._book.get(name) if given == term.id else None
        if journey is None or not can_follow_journey(journey.key, journey.applies_with()):
            return False
        if on:
            self._steps.follow(profile.id, key, _utc(None))
        else:
            self._steps.unfollow(profile.id, key)
        return True

    def give_up(self, profile: StudentProfile, key: str, step: str = "") -> bool:
        """`신청 안 함`. 이 일에 등록한 마감만 푼다. 끝낸 마감, 찜, 공지의 다른 일은 남는다.

        `step`이 있으면 그 마감 하나만 푼다. 가이드에 없는 공지의 마감들은 서로 따로다.
        """
        term = Term.at(self._now().date())
        mine = self._sort_saved(profile, term)
        if key.startswith(_NOTICE):
            same = self._schedule.copies_of(key.removeprefix(_NOTICE))
            found = [m for uid, group in mine.alone.items() if uid in same for m in group]
            found = [m for m in found if not step or m.name in (step, undot(step))]
        else:
            name, _, given = key.rpartition(":")
            guided = mine.guided.get(name) if given == term.id else None  # 지난 학기의 화면이다
            found = (guided.all_for(step) if step else guided.saved) if guided else []
        left = [m for m in found if not m.done_at]
        for notice_id in {m.notice_id for m in left}:
            self._schedule.release(profile, [m for m in left if m.notice_id == notice_id])
        return bool(left)

    def save(
        self,
        profile: StudentProfile,
        notice_id: str,
        picks: Sequence[PickedDeadline] | None = None,
        memo: str = "",
    ) -> dict[str, Any] | None:
        """찜하거나 등록한 마감을 바꾼다. 등록하기 전에 끝냈다고 적은 단계면 그때를 옮겨 온다."""
        if not self._schedule.bookmark(profile, notice_id, picks, memo):
            return None
        self.settle(profile)
        return self._schedule.item(profile, notice_id)

    def save_from_old_screen(self, profile: StudentProfile, notice_id: str) -> object | None:
        """배포 전에 열어 둔 화면의 찜. 그 화면은 대표 마감이 함께 등록되는 줄 안다."""
        one = self._schedule.main_deadline(profile, notice_id)
        return self.save(profile, notice_id, [one] if one else None)

    def set_applied(
        self, profile: StudentProfile, notice_id: str, applied: bool, at: datetime | None = None
    ) -> dict[str, Any] | None:
        """공지에서 신청을 적거나 물린다. 물리면 가이드에서 시작한 것도 함께 끝난다."""
        term = Term.at(self._now().date())
        same = self._schedule.copies_of(notice_id)
        guided = [] if applied else self._sort_saved(profile, term).guided.values()
        taken_back = {
            (one.key(term), one.journey.applies_with())
            for one in guided
            for m in one.all_for(one.journey.applies_with())
            if m.done_at and m.notice_id in same
        }
        if not self._schedule.apply(profile, notice_id, applied, at):
            return None
        for key, step in taken_back:
            self._steps.unmark(profile.id, key, step)
            self._steps.unfollow(profile.id, key)
        return self._schedule.item(profile, notice_id)

    def remove(self, profile: StudentProfile, notice_id: str) -> BookmarkItem | None:
        """찜과 등록한 마감을 함께 뺀다. 할 일과 알림에서도 빠지고, 끝낸 단계의 기록만 남는다."""
        term = Term.at(self._now().date())
        same = self._schedule.copies_of(notice_id)
        for one in self._sort_saved(profile, term).guided.values():
            for mine in one.saved:
                if mine.done_at and mine.notice_id in same:
                    self._steps.mark(profile.id, one.key(term), one.step_of(mine), mine.done_at)
        return self._schedule.remove_bookmark(profile, notice_id)

    def settle(self, profile: StudentProfile) -> None:
        """단계에 적어 둔 끝낸 때를, 그 단계의 마감을 등록하고 있으면 그 마감으로 옮긴다."""
        done = self._steps.done(profile.id)
        if not done:
            return
        term = Term.at(self._now().date())
        for one in self._sort_saved(profile, term).guided.values():
            for (key, step), at in done.items():
                saved = one.saved_for(step) if key == one.key(term) else None
                if saved is not None:
                    if not one.done_at(step):
                        self._schedule.finish(profile, saved, at)
                    self._steps.unmark(profile.id, key, step)

    def _past_items(self) -> Sequence[Mapping[str, Any]]:
        return self._past.upcoming(today=self._now().date())["items"]  # type: ignore[return-value]

    def _sort_saved(self, profile: StudentProfile | None, term: Term) -> _Sorted:
        """등록한 마감을 이번 학기의 상황과 어느 상황에도 들지 않는 공지로 나눈다.

        찜을 뺀 일은 싣지 않는다. 끝낸 단계의 기록은 남아 있어 다시 찜하면 이어진다.
        """
        on_leave = profile is not None and profile.enrollment == "leave"
        guided = {
            key: _Guided(journey)
            for key in (FOR_ON_LEAVE if on_leave else FOR_ENROLLED)
            if (journey := self._book.get(key)) is not None
        }
        for followed in self._steps.followed(profile.id) if profile else ():
            name, _, given = followed.rpartition(":")
            if given == term.id and (journey := self._book.get(name)):
                guided.setdefault(name, _Guided(journey)).is_followed = True
        found = _Sorted(guided)
        asked_since = (self._now() - timedelta(days=ASK_DAYS)).date().isoformat()
        for mine in self._schedule.registered(profile):
            is_past = mine.ends_at[:10] < term.starts_on
            if is_past and (mine.done_at or mine.ends_at[:10] < asked_since):
                continue
            # 지난 학기의 일은 이번 학기의 단계에 넣지 않고, 했는지만 마저 묻는다
            journey = None if is_past else self._book.for_deadline(_title(mine), mine.label)
            if journey is None:
                found.alone.setdefault(mine.notice_id, []).append(mine)
            else:
                guided.setdefault(journey.key, _Guided(journey)).saved.append(mine)
        return found

    def _guided_tasks(
        self,
        guided: Mapping[str, _Guided],
        done: Done,
        profile: StudentProfile | None,
        term: Term,
        now: datetime,
        coming: Sequence[Mapping[str, Any]],
        notices: Sequence[Notice],
        notices_by_id: Mapping[str, Notice],
    ) -> list[dict[str, Any]]:
        found = self._guide.task_steps((g.journey for g in guided.values()), profile, term, now)
        tasks = [
            self._guided_task(
                g, found[key], done, profile, term, now, coming, notices, notices_by_id
            )
            for key, g in guided.items()
        ]
        # 누구나 하는 일이라도 날짜도 공지도 모르면 할 말이 없다
        return [t for t in tasks if t["is_mine"] or t["next"] or t["bell"]]

    def _guided_task(
        self,
        guided: _Guided,
        plain: Sequence[TaskStep],
        done: Done,
        profile: StudentProfile | None,
        term: Term,
        now: datetime,
        coming: Sequence[Mapping[str, Any]],
        notices: Sequence[Notice],
        notices_by_id: Mapping[str, Notice],
    ) -> dict[str, Any]:
        steps = self._steps_of(
            guided, plain, done, profile, term, now, notices, notices_by_id, with_past=True
        )
        j = guided.journey
        return {
            **shape_task(guided.key(term), "guide", steps),
            "title": j.name,
            "mascot": j.mascot,
            "notice": self._notice_of(guided, steps, profile),
            "saved_ids": list(dict.fromkeys(s.notice_id for s in guided.saved)),
            "is_mine": bool(guided.saved)
            or guided.is_followed
            or any(s.done_at for s in steps.steps),
            "is_followed": guided.is_followed,
            "bell": self._bell(guided, steps, profile, coming),
        }

    def _steps_of(
        self,
        guided: _Guided,
        plain: Sequence[TaskStep],
        done: Done,
        profile: StudentProfile | None,
        term: Term,
        now: datetime,
        notices: Sequence[Notice],
        notices_by_id: Mapping[str, Notice],
        *,
        with_past: bool = False,
    ) -> TaskSteps:
        """가이드의 단계에 고른 마감, 끝낸 때, 따로 올라온 공지를 붙인다."""
        key = guided.key(term)
        rules = {s.title: s.told_by for s in guided.journey.steps if s.told_by}

        def mine(step: TaskStep) -> TaskStep:
            saved = guided.saved_for(step.title)
            at = guided.done_at(step.title) or done.get((key, step.title), "")
            found = replace(_picked(step, saved, _minute(now)), done_at=at)
            rule = rules.get(step.title)
            if rule is not None:
                past = self._past.told_before(rule, term) if with_past else ()
                found = replace(
                    found,
                    is_told=True,
                    news=self._news_of(rule, profile, term, notices),
                    past=past,
                )
            elif guided.journey.key == TUITION_KEY:
                found = replace(
                    found,
                    news=self._news_of(TUITION_PAYMENT_NOTICE.when, profile, term, notices),
                )
            if not found.url and not found.klas:
                notice_id = (found.period.notice_id if found.period else "") or (
                    found.news.id if found.news else ""
                )
                if apply_url := _separate_apply_url(notices_by_id.get(notice_id), now):
                    found = replace(found, url=apply_url)
            return found

        steps = [mine(s) for s in plain]
        if profile is None or not profile.grade:
            steps = _without_other_grades(steps, lambda s: guided.saved_for(s.title) is not None)
        for i, step in enumerate(steps):
            # 날짜를 못 읽은 모집이라도 그 결과가 나왔으면 끝난 것이다
            if step.is_told and step.period is None and any(s.news for s in steps[i + 1 :]):
                steps[i] = replace(step, is_over=True)
        return TaskSteps(tuple(steps), _minute(now))

    def _news_of(
        self, rule: When, profile: StudentProfile | None, term: Term, notices: Sequence[Notice]
    ) -> Posting | None:
        """이번 학기에 올라온 그 공지. 고쳐서 다시 올렸으면 나중 것이다."""
        told = [
            n
            for n in notices
            if term.has(n.title, n.posted_at)
            and rule.cites(n.title)
            and (n.source_board == WHOLE_SCHOOL or n.is_from(profile))
        ]
        if not told:
            return None
        n = max(told, key=lambda n: (n.posted_at, n.id))
        return Posting(n.id, n.title, n.posted_at, n.source_url, term.title)

    def _notice_of(
        self, guided: _Guided, steps: TaskSteps, profile: StudentProfile | None
    ) -> object:
        """지금 단계의 날짜가 적힌 공지. 없으면 찜해 둔 공지다."""
        at = steps.current()
        period = steps.steps[at].period if at >= 0 else None
        if period is not None and period.notice_id:
            return self._feed.card(period.notice_id, profile)
        if at >= 0 and (news := steps.steps[at].news):
            return self._feed.card(news.id, profile)
        return guided.saved[0].card if guided.saved else None

    def _bell(
        self,
        guided: _Guided,
        steps: TaskSteps,
        profile: StudentProfile | None,
        coming: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any] | None:
        """기다리는 일에 알림을 켜는 길. 공지가 있으면 그 마감, 없으면 예정 공지다."""
        ahead = steps.next_day()
        if ahead is not None and ahead.period is not None and ahead.period.notice_id:
            return self._bell_of(ahead.period, profile)
        at = steps.current()
        is_mine = guided.saved or any(s.done_at for s in steps.steps)
        if is_mine and any(s.is_told for s in steps.steps):
            return None  # 등록하거나 신청한 사람에게는 따로 켜지 않아도 알린다
        waiting = {s.title for s in steps.steps[at:]} if at >= 0 else set()
        rules = [s.when for s in guided.journey.steps if s.when and s.title in waiting]
        for item in coming:
            if any(w.cites(str(item["name"])) for w in rules):
                return {"kind": "watch", "id": item["id"]}
        return None

    def _bell_of(self, period: Period, profile: StudentProfile | None) -> dict[str, Any] | None:
        notice = self._feed.card(period.notice_id, profile)
        if notice is None:
            return None
        # 단과대학마다 날이 갈려 있으면 어느 마감인지 학생이 고른다
        named = {"label": period.deadline, "starts_at": period.starts_at, "ends_at": period.ends_at}
        return {"kind": "save", "notice": notice, "deadline": named if period.deadline else None}

    def _notice_task(
        self,
        notice_id: str,
        mine: Sequence[Registered],
        now: datetime,
        notices_by_id: Mapping[str, Notice],
    ) -> dict[str, Any]:
        """가이드에 없는 공지는 등록한 마감이 단계다."""
        apply_url = _separate_apply_url(notices_by_id.get(notice_id), now)
        found = [
            replace(
                _picked(TaskStep(one.name, url=apply_url), one, _minute(now)),
                done_at=one.done_at,
            )
            for one in mine
        ]
        card = mine[0].card
        return {
            **shape_task(f"{_NOTICE}{notice_id}", "notice", TaskSteps(tuple(found), _minute(now))),
            "title": card["title"],
            "mascot": "",
            "notice": card,
            "saved_ids": [notice_id],
            "is_mine": True,
            "is_followed": False,
            "bell": None,
        }

    def _coming_tasks(
        self,
        profile: StudentProfile | None,
        coming: Sequence[Mapping[str, Any]],
        belled: set[str],
    ) -> list[dict[str, Any]]:
        """알림을 켠 예정 공지. 이미 다른 일의 종이 맡고 있으면 다시 싣지 않는다."""
        mine = set(self._openings.ids_of(profile)) - belled if profile else set()
        return [shape_coming_task(item) for item in coming if item["id"] in mine]


def _without_other_grades(
    steps: Sequence[TaskStep], is_registered: Callable[[TaskStep], bool]
) -> list[TaskStep]:
    """`2~4학년 신청`을 마쳤으면 `1학년 신청`은 남의 단계다. 학년을 고르지 않은 학생에게 쓴다."""
    mine = [s.title for s in steps if s.done_at]
    return [
        s for s in steps if s.done_at or is_registered(s) or not _is_other_grades(s.title, mine)
    ]


def _is_other_grades(step: str, finished: Collection[str]) -> bool:
    """마친 단계와 같은 신청인데 학년이 겹치지 않는가."""
    grades = grades_in(step)
    return bool(grades) and any(
        same_application(step, title) and grades.isdisjoint(theirs)
        for title in finished
        if (theirs := grades_in(title))
    )


def _separate_apply_url(notice: Notice | None, now: datetime) -> str:
    """공지에 원문과 다른 별도 신청 주소가 있으면 돌려준다."""
    if notice is None or notice.is_closed(now):
        return ""
    apply_url = notice.apply_url.strip()
    source_url = notice.source_url.strip()
    return apply_url if apply_url and apply_url != source_url else ""


def _title(mine: Registered) -> str:
    return str(mine.card["title"])


def _utc(at: datetime | None) -> str:
    """끝낸 때. 앞날은 적지 않는다."""
    now = datetime.now(UTC)
    return (at.astimezone(UTC) if at and at < now else now).isoformat(timespec="seconds")


def _minute(now: datetime) -> str:
    return now.isoformat(timespec="minutes")


def _picked(step: TaskStep, saved: Registered | None, now: str) -> TaskStep:
    if saved is None:
        return step
    return pick_step_period(
        step,
        starts_at=saved.starts_at,
        ends_at=saved.ends_at,
        notice_id=saved.notice_id,
        label=saved.label,
        is_open=saved.is_open,
        now=now,
    )
