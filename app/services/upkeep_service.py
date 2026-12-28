"""운영자가 때맞춰 볼 것을 한 목록으로 모으고, 새로 정할 것이 생긴 날 아침에 한 번 알린다."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from threading import Lock
from typing import Any, Protocol
from urllib.parse import quote
from zoneinfo import ZoneInfo

from app.domain.card_doubts import Doubt, Turn, short_day
from app.domain.next_date import NextDate, Unsure
from app.ports.ops import OpsRepository
from app.seed.upkeep import UpkeepPlan
from app.services.pauses import Gap, Switch
from app.services.question_book import QuestionBook

KST = ZoneInfo("Asia/Seoul")
STATE = "upkeep"
AHEAD_DAYS = 30  # 기한이 이 안에 끝나는 답을 미리 본다
FORGET_DAYS = 14  # 지난 할 일은 이만큼 더 보인다
FIRST_HOUR, LAST_HOUR = 9, 22
MOST_LINES = 5
# 마감 알림은 21시에 끝난다. 그 전에 기다리던 것이 밤에도 그대로인지 본다
EVENING_HOUR, EVENING_MINUTES = 20, 40
SILENT_HOUR = 22
SILENT_DAYS = 3
ANSWER_AHEAD_DAYS = 7  # 기한이 끝나는 답은 고칠 틈을 두고 올린다
UNREAD_AFTER_DAYS = 2  # 올린 때는 날만 안다. 이틀 전 글이면 하루는 지났다
UNREAD_WITHIN_DAYS = 14
# 학생에게 이미 틀린 말을 하는 것이 앞이다. 하나뿐이면 제목을, 여럿이면 이 이름과 수를 보낸다
KINDS = {
    "paused": "장기 중지",
    "silent": "미발송 알림",
    "ended": "마감 후 신청 표시",
    "dayless": "날짜 누락",
    "stale": "기한 지난 답변",
    "fix": "미적용 고침",
    "unfilled": "날짜 미반영",
    "newer": "새 공고 미반영",
    "rule": "규정 개정 미반영",
    "answer": "답변 기한 임박",
    "unread": "미분석 공지",
    "busy": "배포 금지일 누락",
    "eve": "내일 배포 금지",
    "task": "할 일",
    "filled": "자동 반영 날짜",
}
FILLED = "filled"  # 정할 것이 아니라 알려 두는 것이다. 이것만으로는 휴대폰에 보내지 않는다
FILLED_DAYS = 1  # 채운 날과 그 이튿날까지 보인다


class Teller(Protocol):
    def device_count(self) -> int: ...
    def notify(self, title: str, body: str, tag: str) -> bool: ...


class Cards(Protocol):
    """학생이 보는 상황 카드."""

    def doubts(self, now: datetime | None = None) -> list[Doubt]: ...
    def turns(self, until: date, now: datetime | None = None) -> list[Turn]: ...
    def crowded_days(self, now: datetime | None = None) -> dict[str, str]: ...


class Unread(Protocol):
    def unread(self, since: str, until: str) -> list[tuple[str, str, str]]: ...


class Fixes(Protocol):
    def items(self) -> list[dict[str, str]]: ...


class Pauses(Protocol):
    def forgotten(self, now: datetime) -> list[Doubt]: ...
    def gaps(self, switch: Switch) -> list[Gap]: ...


class Alerts(Protocol):
    def waiting(self, now: datetime) -> list[str]: ...
    def find(self, now: datetime) -> list[Doubt]: ...
    def is_silent(self, doubt: Doubt) -> bool: ...


@dataclass(frozen=True, slots=True)
class UpkeepItem:
    id: str
    kind: str  # answer, newer, rule, task, busy
    title: str
    day: str = ""
    until: str = ""
    url: str = ""
    done_at: str = ""


class UpkeepService:
    def __init__(
        self,
        plan: UpkeepPlan,
        questions: QuestionBook,
        state: OpsRepository,
        teller: Teller,
        cards: Cards,
        alerts: Alerts,
        notices: Unread,
        fixes: Fixes,
        pauses: Pauses,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(KST),
    ) -> None:
        self._plan = plan
        self._questions = questions
        self._state = state
        self._teller = teller
        self._cards = cards
        self._alerts = alerts
        self._notices = notices
        self._fixes = fixes
        self._pauses = pauses
        self._now = now
        self._writing = Lock()

    def view(self) -> dict[str, Any]:
        now = self._now()
        today = now.date()
        until = today + timedelta(days=AHEAD_DAYS)
        return {
            "today": today.isoformat(),
            "items": [asdict(i) for i in self.items(today)],
            "to_decide": [asdict(d) for d in self.to_decide(now)],
            "checks": [asdict(d) for d in self.checks(now)],
            "turns": [asdict(t) for t in self._cards.turns(until, now.replace(tzinfo=None))],
            "deploy_blocked": self._plan.blocks_deploy(today),
        }

    def items(self, today: date) -> list[UpkeepItem]:
        """지금 볼 것이 앞, 그다음은 날짜 차례."""
        done = self._load()["done"]
        horizon = (today + timedelta(days=AHEAD_DAYS)).isoformat()
        oldest = (today - timedelta(days=FORGET_DAYS)).isoformat()
        found = [
            *(UpkeepItem(key, "newer", title, url=_ask(key)) for key, title in self._newer()),
            *(
                UpkeepItem(key, "rule", title, url=_ask(key))
                for key, title in self._questions.revised()
            ),
            *(
                UpkeepItem(key, "answer", title, day=day, url=_ask(key))
                for key, (title, day) in self._ending(today, oldest, horizon).items()
            ),
            *(
                UpkeepItem(t.id, "task", t.title, t.starts_on, t.ends_on, t.url, done.get(t.id, ""))
                for t in self._plan.tasks
                if t.ends_on >= oldest
            ),
            *(
                UpkeepItem(f"busy-{b.day}", "busy", b.title, b.day)
                for b in self._plan.busy_days
                if b.day >= today.isoformat() and b.day not in self._plan.deploy_anyway
            ),
        ]
        return sorted(found, key=lambda i: (i.day, i.kind, i.id))

    def _ending(self, today: date, oldest: str, horizon: str) -> dict[str, tuple[str, str]]:
        """기한이 끝나는 답. 적어 둔 유효한 날과 글에 적힌 때 가운데 먼저 오는 날이다."""
        found = {k: (t, day) for k, t, day in self._questions.expiring(oldest, horizon)}
        for key, title, told in self._questions.told(today):
            day = told.day.isoformat()
            if day <= horizon and (key not in found or day < found[key][1]):
                found[key] = (title, day)
        return found

    def checks(self, now: datetime) -> list[Doubt]:
        """학생 화면이 틀린 자리. 아무것도 저장하지 않아 고쳐지면 저절로 사라진다."""
        today, local = now.date(), now.replace(tzinfo=None)
        stale = [
            Doubt(
                f"stale/{key}/{told.day}",
                "stale",
                title,
                f"{short_day(told.day.isoformat())}까지",
                told.day.isoformat(),
                _ask(key),
            )
            for key, title, told in self._questions.told(today)
            if told.day < today
        ]
        since = (today - timedelta(days=SILENT_DAYS)).isoformat()
        missed = [Doubt(**d) for d in self._load()["silent"] if d["day"] >= since]
        silent = [d for d in missed if self._alerts.is_silent(d)]
        return [*self._cards.doubts(local), *stale, *silent, *self._unplanned(local)]

    def to_decide(self, now: datetime) -> list[Doubt]:
        """오늘 정할 것. 손댈 것이 없으면 비어 있다."""
        checks = self.checks(now)
        told = {d.url for d in checks if d.kind == "stale"}
        found = [
            *self._pauses.forgotten(now),
            *checks,
            *(d for d in self._due(now.date()) if d.kind != "answer" or d.url not in told),
        ]
        order = list(KINDS)
        return sorted(found, key=lambda d: (order.index(d.kind), d.day, d.id))

    def _due(self, today: date) -> Iterator[Doubt]:
        for key, title, notice in self._questions.left_behind():
            yield Doubt(
                f"newer/{key}/{notice.id}",
                "newer",
                title,
                notice.title,
                "",
                _ask(key),
            )
        yield from self._unfilled(today)
        yield from self._filled(today)
        for key, title in self._questions.revised():
            yield Doubt(f"rule/{key}", "rule", title, "", "", _ask(key))
        for f in self._fixes.items():
            if f["state"] in {"stale", "rejected"}:
                notice_id, name = f["notice_id"], f["name"]
                where = f"notice/{quote(notice_id, safe='')}" if notice_id else "inbox"
                key = f"fix/{name}/{notice_id}/{f['state']}"
                day = f["added_at"][:10]
                yield Doubt(key, "fix", f["title"] or name, f["why"], day, f"/admin/#{where}")
        oldest = (today - timedelta(days=FORGET_DAYS)).isoformat()
        soon = (today + timedelta(days=ANSWER_AHEAD_DAYS)).isoformat()
        for key, (title, day) in self._ending(today, oldest, soon).items():
            yield Doubt(
                f"answer/{key}/{day}", "answer", title, f"{short_day(day)}까지", day, _ask(key)
            )
        since = (today - timedelta(days=UNREAD_WITHIN_DAYS)).isoformat()
        until = (today - timedelta(days=UNREAD_AFTER_DAYS)).isoformat()
        for notice_id, title, day in self._notices.unread(since, until):
            yield Doubt(f"unread/{notice_id}", "unread", title, "", day, _notice(notice_id))
        tomorrow = today + timedelta(days=1)
        if why := self._plan.blocks_deploy(tomorrow):
            yield Doubt(f"eve/{tomorrow}", "eve", why, "", tomorrow.isoformat())
        done = self._load()["done"]
        for t in self._plan.tasks:
            if t.starts_on <= today.isoformat() and t.ends_on >= oldest and t.id not in done:
                yield Doubt(f"task/{t.id}", "task", t.title, "", t.starts_on, t.url)

    def _unfilled(self, today: date) -> Iterator[Doubt]:
        """답의 날짜를 이틀 넘게 채우지 못했다. 막 올라왔거나 다시 받는 공고는 곧 채워진다."""
        latest = (today - timedelta(days=UNREAD_AFTER_DAYS)).isoformat()
        seen = self._load()["marked"]
        for doubt in self._stuck():
            if seen.get(doubt.id, today.isoformat()) <= latest:
                yield doubt

    def _stuck(self) -> list[Doubt]:
        held: defaultdict[Unsure, list[str]] = defaultdict(list)
        for _, title, one in self._questions.unfilled():
            held[one].append(title)
        return [
            Doubt(
                f"unfilled/{one.notice_id or one.title}/{one.why}",
                "unfilled",
                one.title,
                f"{one.why}, 답변 {len(titles)}건",
                one.posted_at,
                _notice(one.notice_id) if one.notice_id else "",
            )
            for one, titles in held.items()
        ]

    def _filled(self, today: date) -> Iterator[Doubt]:
        since = (today - timedelta(days=FILLED_DAYS)).isoformat()
        seen = self._load()["marked"]
        for doubt in self._fillings():
            if seen.get(doubt.id, today.isoformat()) >= since:
                yield doubt

    def _fillings(self) -> list[Doubt]:
        """지금 스스로 채워 보이는 날짜. 한 공고의 같은 기간은 한 줄이다."""
        held: defaultdict[NextDate, list[str]] = defaultdict(list)
        for _, title, one in self._questions.filled():
            held[one].append(title)
        return [
            Doubt(
                f"filled/{one.notice_id}/{one.starts_on}/{one.ends_on}",
                FILLED,
                one.title,
                f"{_span(one)}, 답변 {len(titles)}건",
                one.posted_at,
                _notice(one.notice_id),
            )
            for one, titles in held.items()
        ]

    def _mark(self, today: date) -> None:
        """채웠거나 채우지 못한 것을 처음 본 날을 적는다. 바뀌었을 때만 적는다."""
        seen = self._load()["marked"]
        found = [*self._fillings(), *self._stuck()]
        now = {d.id: seen.get(d.id, today.isoformat()) for d in found}
        if now != seen:
            self._change(lambda _: {"marked": now})

    def _unplanned(self, now: datetime) -> list[Doubt]:
        """공고에서 읽은 몰리는 날이 `upkeep.json`에 없으면 그날 배포가 막히지 않는다."""
        planned = {b.day for b in self._plan.busy_days}
        return [
            Doubt(f"busy/{day}", "busy", name, "", day)
            for day, name in self._cards.crowded_days(now).items()
            if day not in planned
        ]

    def set_done(self, task_id: str, done: bool) -> str | None:
        """할 일을 끝냈다고 적는다. 없는 할 일이면 None."""
        if task_id not in {t.id for t in self._plan.tasks}:
            return None
        at = self._now().isoformat(timespec="seconds") if done else ""

        def mark(state: dict[str, Any]) -> dict[str, Any]:
            kept = {k: v for k, v in state["done"].items() if k != task_id}
            return {"done": {**kept, task_id: at} if done else kept}

        self._change(mark)
        return at

    def step(self) -> None:
        now = self._now()
        self._count_silent(now)
        self._mark(now.date())
        if not self._teller.device_count():
            return
        self._tell_day(now)

    def _count_silent(self, now: datetime) -> None:
        """보내는 시간이 끝난 뒤 하루 한 번. 지난 뒤에는 무엇을 보냈어야 했는지 알 수 없다.

        그동안 내내 알림을 일부러 멈춰 두었으면 가지 않은 것이 맞다. 멈춘 것은 따로 알린다.
        잠깐 멈췄다 켠 날은 센다. 켠 뒤에도 가지 않았으면 진짜 고장이다.
        """
        today = now.date().isoformat()
        state = self._load()
        if now.hour == EVENING_HOUR and now.minute < EVENING_MINUTES and state["seen"] != today:
            waiting = self._alerts.waiting(now)
            self._change(lambda _: {"seen": today, "looked": now.isoformat(), "waiting": waiting})
        if now.hour < SILENT_HOUR or state["counted"] == today or state["seen"] != today:
            return
        found = [
            asdict(d)
            for d in (() if self._was_paused(state["looked"], now) else self._alerts.find(now))
            if d.id in state["waiting"]
        ]
        since = (now.date() - timedelta(days=SILENT_DAYS)).isoformat()

        def keep(state: dict[str, Any]) -> dict[str, Any]:
            again = {d["id"] for d in found}
            kept = [d for d in state["silent"] if d["day"] >= since and d["id"] not in again]
            return {"counted": today, "silent": [*kept, *found]}

        self._change(keep)

    def _was_paused(self, looked: str, now: datetime) -> bool:
        """저녁에 본 때부터 보내는 시간이 끝날 때까지 한 번도 켜지 않았다."""
        if not looked:
            return False
        since = datetime.fromisoformat(looked)
        night = now.replace(hour=SILENT_HOUR, minute=0, second=0, microsecond=0)
        return any(a <= since and night <= b for a, b in self._pauses.gaps(Switch.ALERTS))

    def _tell_day(self, now: datetime) -> None:
        """9시부터 하루 한 번. 어제까지 알린 것뿐이면 보내지 않는다."""
        today, state = now.date().isoformat(), self._load()
        if not FIRST_HOUR <= now.hour < LAST_HOUR or state["day"] == today:
            return
        found = self.to_decide(now)
        new = [d for d in found if d.id not in state["told"]]
        if any(d.kind != FILLED for d in new):
            title = f"오늘 정할 것 {sum(d.kind != FILLED for d in found)}건"
            if not self._teller.notify(title, _digest(new), "operator-day"):
                return  # 다음에 다시 보낸다
        told = [d.id for d in found]  # 고쳐진 것은 잊는다. 다시 틀리면 다시 알린다
        self._change(lambda _: {"day": today, "told": told})

    def _newer(self) -> list[tuple[str, str]]:
        return [(r["id"], r["question"]) for r in self._questions.to_review()]

    def _load(self) -> dict[str, Any]:
        empty = {
            "day": "",
            "told": [],
            "done": {},
            "seen": "",
            "looked": "",
            "waiting": [],
            "counted": "",
            "silent": [],
            "marked": {},
        }
        return {**empty, **(self._state.load_state(STATE) or {})}

    def _change(self, change: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        """읽고 고쳐 적는 동안 다른 요청과 알림이 끼어들어 서로의 기록을 지우지 않게 한다."""
        with self._writing:
            state = self._load()
            self._state.save_states({STATE: {**state, **change(state)}})


def _digest(new: Sequence[Doubt]) -> str:
    """갈래마다 한 줄."""
    count = Counter(d.kind for d in new)
    lines = []
    for kind, name in KINDS.items():
        if count[kind] == 1:
            lines.append(f"{name}: {next(d.title for d in new if d.kind == kind)}")
        elif count[kind]:
            lines.append(f"{name} {count[kind]}건")
    left = lines[MOST_LINES:]
    return "\n".join([*lines[:MOST_LINES], *([f"그 밖에 {len(left)}가지"] if left else [])])


def _span(one: NextDate) -> str:
    return "~".join(short_day(d.isoformat()) for d in (one.starts_on, one.ends_on))


def _notice(notice_id: str) -> str:
    return f"/notice/?id={notice_id}"


def _ask(question_id: str) -> str:
    return f"/ask/view/?id={question_id}"
