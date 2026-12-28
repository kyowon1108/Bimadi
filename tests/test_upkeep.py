"""운영 달력과 오늘 정할 것: 때맞춰 볼 것을 모으고, 새로 정할 것이 생긴 날 아침에 한 번 알린다."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.backlog_repository import SqliteBacklog
from app.domain.card_doubts import Doubt, Turn
from app.domain.newer_notice import Post
from app.domain.next_date import NextDate, Unsure
from app.domain.term import Term
from app.domain.told_days import ToldDay
from app.seed import upkeep
from app.seed.upkeep import BusyDay, SeasonalTask, UpkeepPlan
from app.services.upkeep_service import KST
from tests.support.notices import make_notice, read_notice, store

ADMIN = {"X-Admin-Token": "admin-token-for-test"}
TASK = SeasonalTask(
    "check-cards", "2026-12-30", "2027-01-08", "카드가 넘어가는지", "/theme/?id=enroll"
)
LATER = SeasonalTask("later", "2027-03-02", "2027-03-05", "학년이 바뀌는지", "/me/")
PLAN = UpkeepPlan((TASK, LATER), (BusyDay("2027-02-18", "2~4학년 수강신청"),), frozenset())


class _Phone:
    def __init__(self) -> None:
        self.devices, self.is_heard = 1, True
        self.sent: list[tuple[str, str]] = []

    def device_count(self) -> int:
        return self.devices

    def notify(self, title: str, body: str, tag: str) -> bool:
        self.sent.append((title, body))
        return self.is_heard


@pytest.fixture
def settings() -> dict[str, str]:
    return {"ADMIN_TOKEN": ADMIN["X-Admin-Token"]}


@pytest.fixture
def service(client: TestClient):
    made = client.app.state.container.upkeep  # type: ignore[attr-defined]
    made._plan, made._teller = PLAN, _Phone()
    made._questions, made._cards, made._alerts = _Questions(), _Cards(), _Alerts()
    made._notices, made._fixes, made._pauses = _Unread(), _Fixes(), _Pauses()
    return made


class _Questions:
    """답 하나는 곧 끝나고, 하나는 새 공고가 나왔고, 하나는 규정이 개정됐다."""

    def __init__(self, *, quiet: bool = False) -> None:
        self.sentences: list[tuple[str, str, ToldDay]] = []
        self.quiet = quiet
        self.notice = "2026학년도 동계 수강신청 안내"
        self.fills: list[tuple[str, str, NextDate]] = []
        self.stuck: list[tuple[str, str, Unsure]] = []

    def filled(self):
        return self.fills

    def unfilled(self):
        return self.stuck

    def to_review(self):
        return [{"id": "season-fee", "question": "계절학기 수강료는 얼마인가요?"}]

    def left_behind(self):
        fee = ("season-fee", "계절학기 수강료는 얼마인가요?", Post(self.notice, "", "10"))
        return [] if self.quiet else [fee]

    def revised(self):
        return [] if self.quiet else [("grade-retake", "재수강은 몇 번까지 할 수 있나요?")]

    def expiring(self, since: str, until: str):
        if self.quiet:
            return []
        rows = [("status-readmission", "재입학할 수 있나요?", "2026-12-30")]
        return [r for r in rows if since <= r[2] <= until]

    def told(self, today: date):
        return self.sentences


class _Cards:
    """학생이 보는 카드. 틀린 것이 없다."""

    def __init__(self) -> None:
        self.wrong: list[Doubt] = []
        self.crowded = {"2027-02-18": "2~4학년 수강신청"}

    def doubts(self, now: datetime | None = None) -> list[Doubt]:
        return self.wrong

    def turns(self, until: date, now: datetime | None = None) -> list[Turn]:
        return [Turn("turn/a", "국가장학금 신청: 1차 신청 끝", "2027-01-07", "/theme/?id=tuition")]

    def crowded_days(self, now: datetime | None = None) -> dict[str, str]:
        return self.crowded


class _Unread:
    """이틀이 지나도 읽지 못한 공지."""

    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []
        self.asked = ("", "")

    def unread(self, since: str, until: str) -> list[tuple[str, str, str]]:
        self.asked = (since, until)
        return self.rows


class _Pauses:
    """알림을 멈춰 둔 때들."""

    def __init__(self) -> None:
        self.held: list[tuple[datetime, datetime]] = []

    def forgotten(self, now: datetime) -> list[Doubt]:
        return []

    def gaps(self, switch: str) -> list[tuple[datetime, datetime]]:
        assert switch == "alerts"
        return self.held


class _Fixes:
    """관리자가 넣은 고침. 하나는 학교가 원문을 고쳐 쓰이지 않는다."""

    def __init__(self) -> None:
        self.rows: list[dict[str, str]] = []

    def items(self) -> list[dict[str, str]]:
        return self.rows


class _Alerts:
    """보낼 알림이 있었는데 하나도 가지 않은 밤."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.missed, self.heard = True, False

    def find(self, now: datetime) -> list[Doubt]:
        day = now.date().isoformat()
        self.asked.append(now.isoformat()[:16])
        return [Doubt("silent/n/1", "silent", "공지", "가지 않았다", day)] if self.missed else []

    def waiting(self, now: datetime) -> list[str]:
        return [d.id for d in self.find(now)]

    def is_silent(self, doubt: Doubt) -> bool:
        return not self.heard


def _at(service, moment: str) -> list[tuple[str, str]]:
    service._now = lambda: datetime.fromisoformat(moment).replace(tzinfo=KST)
    service._teller.sent.clear()
    service.step()
    return list(service._teller.sent)


def test_what_needs_a_look_now_comes_first_then_by_day(service) -> None:
    items = service.items(date(2026, 12, 28))
    assert [(i.kind, i.day) for i in items] == [
        ("newer", ""),
        ("rule", ""),
        ("answer", "2026-12-30"),
        ("task", "2026-12-30"),
        ("busy", "2027-02-18"),
        ("task", "2027-03-02"),
    ]


PLANNED = ToldDay("자료집은 2027년 1월 초에 올라올 예정입니다.", date(2027, 1, 10), True)


def test_a_day_written_in_an_answer_becomes_a_task_and_then_a_mistake(service) -> None:
    service._questions.sentences = [("book", "자료집은 어디에 있나요?", PLANNED)]

    def seen(moment: str) -> tuple[list[str], list[str]]:
        now = datetime.fromisoformat(moment).replace(tzinfo=KST)
        tasks = [i.day for i in service.items(now.date()) if i.id == "book"]
        return tasks, [c.why for c in service.checks(now) if c.kind == "stale"]

    assert seen("2026-12-01T09:00") == ([], [])  # 아직 멀다
    assert seen("2027-01-10T09:00") == (["2027-01-10"], [])
    # 지나면 고칠 때까지 두 곳에 남는다
    assert seen("2027-02-20T09:00") == (["2027-01-10"], ["1.10까지"])
    service._questions.sentences = []
    assert seen("2027-02-20T09:00") == ([], [])


def test_the_earlier_of_two_days_of_one_answer_is_shown(service) -> None:
    told = ToldDay("신청은 2026년 12월 29일까지입니다.", date(2026, 12, 29), False)
    service._questions.sentences = [("status-readmission", "재입학할 수 있나요?", told)]
    days = [i.day for i in service.items(date(2026, 12, 28)) if i.kind == "answer"]
    assert days == ["2026-12-29"]


def test_a_crowded_day_missing_from_the_plan_is_found(service) -> None:
    now = datetime(2027, 1, 5, 9, tzinfo=KST)
    assert service.checks(now) == []
    service._cards.crowded["2027-02-19"] = "자연과학대 수강신청"
    assert [(c.id, c.title) for c in service.checks(now)] == [
        ("busy/2027-02-19", "자연과학대 수강신청")
    ]


def test_missed_alerts_are_counted_once_a_night_and_kept_three_days(service) -> None:
    service._teller.devices = 0  # 운영자의 휴대폰이 없어도 센다
    for clock in ("20:05", "20:10", "21:59", "22:01", "22:06"):
        _at(service, f"2027-01-06T{clock}")
    assert service._alerts.asked == ["2027-01-06T20:05", "2027-01-06T22:01"]
    service._alerts.missed = False
    _at(service, "2027-01-07T20:05")
    _at(service, "2027-01-07T22:01")

    def silent(moment: str) -> list[str]:
        now = datetime.fromisoformat(moment).replace(tzinfo=KST)
        return [c.day for c in service.checks(now) if c.kind == "silent"]

    assert silent("2027-01-09T09:00") == ["2027-01-06"]
    assert silent("2027-01-10T09:00") == []

    service._alerts.missed = True
    _at(service, "2027-01-08T20:05")
    _at(service, "2027-01-08T22:01")
    assert silent("2027-01-09T09:00") == ["2027-01-08"]  # 같은 것은 마지막 하나만 남는다
    service._alerts.heard = True
    assert silent("2027-01-09T09:00") == []


@pytest.mark.parametrize(
    ("since", "until", "is_counted"),
    [
        ("06T09:00", "06T19:59", True),  # 저녁 전에 다시 켰다
        ("06T09:00", "06T20:30", True),  # 켠 뒤에도 가지 않았다
        ("06T20:50", "06T21:10", True),  # 잠깐 멈춘 것이 진짜 고장을 가리지 않는다
        ("06T20:06", "06T22:01", True),  # 저녁에 볼 때는 켜져 있었다
        ("06T20:05", "06T22:01", False),
        ("06T09:00", "06T21:59", True),
        ("06T09:00", "06T22:00", False),  # 보내는 시간이 끝난 뒤에 켰다
        ("04T09:00", "06T22:01", False),  # 며칠째 멈춰 있다
        ("06T22:00", "06T22:01", True),
        ("05T20:00", "05T22:00", True),  # 어제 멈췄던 것은 오늘과 상관없다
    ],
)
def test_a_night_we_stopped_the_alerts_is_not_a_missed_one(
    service, since: str, until: str, is_counted: bool
) -> None:
    service._pauses.held = [
        tuple(datetime.fromisoformat(f"2027-01-{x}").replace(tzinfo=KST) for x in (since, until))
    ]
    _at(service, "2027-01-06T20:05")
    _at(service, "2027-01-06T22:01")
    found = service.checks(datetime(2027, 1, 7, 9, tzinfo=KST))
    assert [c.kind for c in found] == (["silent"] if is_counted else [])


def _kinds(service, moment: str) -> list[str]:
    return [d.kind for d in service.to_decide(datetime.fromisoformat(moment).replace(tzinfo=KST))]


def test_what_is_already_wrong_for_students_comes_first(service) -> None:
    service._notices.rows = [("n1", "읽지 못한 공지", "2026-12-28")]
    service._cards.wrong = [Doubt("ended/a", "ended", "국가장학금 신청", "끝났다", "2026-12-29")]
    kinds = ["ended", "newer", "rule", "answer", "unread", "task"]
    assert _kinds(service, "2026-12-30T09:00") == kinds
    assert service._notices.asked == ("2026-12-16", "2026-12-28")  # 어제 글은 아직 기다린다


def test_a_fix_the_school_overtook_is_listed_until_it_is_removed(service) -> None:
    service._questions = _Questions(quiet=True)
    fix = {"name": "a.json", "notice_id": "53831", "title": "공지", "added_at": "2026-12-19T09:00"}
    why = "원문이 바뀌어 이 고침을 쓰지 않습니다."
    service._fixes.rows = [
        fix | {"state": "used", "why": "마감이 틀렸다"},
        fix | {"state": "waiting", "why": ""},
        fix | {"state": "stale", "why": why},
        {"name": "b.json", "notice_id": "", "title": "", "added_at": "", "state": "rejected"}
        | {"why": "읽을 수 없는 파일"},
    ]
    found = service.to_decide(datetime(2026, 12, 20, 9, tzinfo=KST))
    assert [(d.kind, d.title, d.url) for d in found] == [
        ("fix", "b.json", "/admin/#inbox"),
        ("fix", "공지", "/admin/#notice/53831"),
    ]
    assert found[1].why == why
    assert _at(service, "2026-12-20T09:01")[0][1] == "미적용 고침 2건"


def test_nothing_to_decide_is_an_empty_list_and_no_alert(service) -> None:
    service._questions = _Questions(quiet=True)
    assert _kinds(service, "2026-12-20T09:00") == []
    assert _at(service, "2026-12-20T09:01") == []


def test_a_wrong_answer_is_one_line_even_when_its_day_is_over(service) -> None:
    told = ToldDay("신청은 2026년 12월 29일까지입니다.", date(2026, 12, 29), False)
    service._questions.sentences = [("status-readmission", "재입학할 수 있나요?", told)]
    assert _kinds(service, "2026-12-30T09:00").count("stale") == 1
    assert "answer" not in _kinds(service, "2026-12-30T09:00")


def test_a_morning_alert_comes_once_and_only_for_something_new(service) -> None:
    assert _at(service, "2026-12-28T08:50") == []
    [(title, body)] = _at(service, "2026-12-28T09:01")
    assert title == "오늘 정할 것 3건"
    assert body.splitlines() == [
        "새 공고 미반영: 계절학기 수강료는 얼마인가요?",
        "규정 개정 미반영: 재수강은 몇 번까지 할 수 있나요?",
        "답변 기한 임박: 재입학할 수 있나요?",
    ]
    assert _at(service, "2026-12-28T12:00") == _at(service, "2026-12-29T09:01") == []
    [(title, body)] = _at(service, "2026-12-30T09:01")
    assert (title, body) == ("오늘 정할 것 4건", "할 일: 카드가 넘어가는지")  # 새것만 적는다

    service._cards.wrong = [Doubt("ended/a", "ended", "국가장학금 신청", "끝났다", "2026-12-30")]
    assert _at(service, "2026-12-30T15:00") == []  # 그날은 이미 보냈다
    assert _at(service, "2026-12-31T09:01")[0][1] == "마감 후 신청 표시: 국가장학금 신청"


def test_a_mistake_that_comes_back_is_told_again(service) -> None:
    service._questions = _Questions(quiet=True)
    wrong = [Doubt("ended/a", "ended", "국가장학금 신청", "끝났다", "2026-12-20")]
    told = []
    for day, now in ((20, wrong), (21, wrong), (22, []), (23, wrong)):
        service._cards.wrong = now
        told.append(len(_at(service, f"2026-12-{day}T09:01")))
    assert told == [1, 0, 0, 1]


def test_a_retitled_notice_and_a_fixed_sentence_bring_no_second_alert(service) -> None:
    told = ToldDay("신청은 2026년 12월 20일까지입니다.", date(2026, 12, 20), False)
    service._questions.expiring = lambda *_: []
    assert len(_at(service, "2026-12-18T09:01")) == 1
    service._questions.notice = "[필독] 2026학년도 동계 수강신청 안내"
    assert _at(service, "2026-12-19T09:01") == []
    service._questions.sentences = [("grade-retake", "재수강은 몇 번까지 할 수 있나요?", told)]
    [(_, body)] = _at(service, "2026-12-21T09:01")
    assert body == "기한 지난 답변: 재수강은 몇 번까지 할 수 있나요?"
    assert "rule" in _kinds(service, "2026-12-21T10:00")
    service._questions.sentences = []
    assert _at(service, "2026-12-22T09:01") == []


def test_many_of_one_kind_are_one_line(service) -> None:
    service._questions = _Questions(quiet=True)
    service._cards.wrong = [
        Doubt(f"{kind}/{n}", kind, f"{kind} {n}", "", "2026-12-20")
        for kind in ("ended", "dayless", "stale", "silent", "busy")
        for n in range(3)
    ]
    service._notices.rows = [("n1", "읽지 못한 공지", "2026-12-18")]
    [(title, body)] = _at(service, "2026-12-20T09:01")
    lines = body.splitlines()
    assert title == "오늘 정할 것 16건" and lines[0] == "미발송 알림 3건"
    assert len(lines) == 6 and lines[-1] == "그 밖에 1가지"


def test_a_finished_task_is_not_told_again(service) -> None:
    service._questions = _Questions(quiet=True)
    service._now = lambda: datetime(2026, 12, 28, 8, tzinfo=KST)
    assert service.set_done("check-cards", True) == "2026-12-28T08:00:00+09:00"
    assert _at(service, "2026-12-30T09:01") == []
    assert service.set_done("check-cards", False) == ""
    assert len(_at(service, "2026-12-31T09:01")) == 1
    assert service.set_done("없는 일", True) is None


def test_the_morning_before_a_busy_day(service) -> None:
    service._questions = _Questions(quiet=True)
    assert _at(service, "2027-02-16T09:01") == []
    body = "내일 배포 금지: 2~4학년 수강신청"
    assert _at(service, "2027-02-17T09:01") == [("오늘 정할 것 1건", body)]
    assert _at(service, "2027-02-18T09:01") == []


def test_an_alert_that_did_not_arrive_is_sent_again(service) -> None:
    service._teller.is_heard = False
    assert len(_at(service, "2026-12-28T09:01")) == 1
    service._teller.is_heard = True
    assert len(_at(service, "2026-12-28T09:06")) == 1
    assert _at(service, "2026-12-28T09:11") == []


def test_without_a_phone_nothing_is_used_up(service) -> None:
    service._teller.devices = 0
    assert _at(service, "2026-12-28T09:01") == []
    service._teller.devices = 1
    assert len(_at(service, "2026-12-28T13:00")) == 1


def test_only_old_notices_that_nobody_read_are_listed(client: TestClient) -> None:
    store(
        client,
        read_notice("read", "읽은 공지", posted="2026-12-20"),
        make_notice("page", "원문을 못 받은 공지", analysis_source="pending"),
        make_notice("ai", "AI가 못 읽은 공지", analysis_source="rule", detail_fetched=True),
        make_notice("late", "어제 올라온 공지", analysis_source="pending", posted_at="2026-12-29"),
        make_notice("gone", "지워진 공지", analysis_source="pending"),
    )
    container = client.app.state.container  # type: ignore[attr-defined]
    with container.db.connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO notice_sync_state (notice_id, last_error) "
            "VALUES ('gone', 'gone')"
        )
    found = SqliteBacklog(container.db).unread("2026-12-15", "2026-12-28")
    assert [i for i, _, _ in found] == ["ai", "page"]


def test_the_admin_reads_and_checks_off(client: TestClient, service) -> None:
    assert client.get("/api/v1/admin/upkeep").status_code == 401
    service._now = lambda: datetime(2027, 2, 18, 9, tzinfo=KST)
    seen = client.get("/api/v1/admin/upkeep", headers=ADMIN).json()
    assert (seen["today"], seen["deploy_blocked"]) == ("2027-02-18", "2~4학년 수강신청")
    assert {d["kind"] for d in seen["to_decide"]} == {"newer", "rule"}
    assert seen["checks"] == [] and seen["turns"][0]["day"] == "2027-01-07"
    done = client.put("/api/v1/admin/upkeep/later", headers=ADMIN, json={"done": True}).json()
    assert done["id"] == "later" and done["done_at"]
    missing = client.put("/api/v1/admin/upkeep/x", headers=ADMIN, json={"done": True})
    assert missing.status_code == 404


def test_the_plan_we_ship_is_sound(client: TestClient) -> None:
    ours = upkeep.plan()
    assert len({t.id for t in ours.tasks}) == len(ours.tasks)
    for t in ours.tasks:
        assert date.fromisoformat(t.starts_on) <= date.fromisoformat(t.ends_on)
        assert client.get(t.url.split("#")[0]).status_code in {200, 404}  # 화면을 짓지 않았으면 404
    for b in ours.busy_days:
        assert date.fromisoformat(b.day).weekday() < 5


@pytest.mark.today("2027-02-17")
def test_deploys_stop_on_busy_days_unless_we_say_so(monkeypatch, capsys) -> None:
    busy = date(2027, 2, 18)
    assert PLAN.blocks_deploy(busy) == "2~4학년 수강신청"
    assert UpkeepPlan((), PLAN.busy_days, frozenset({"2027-02-18"})).blocks_deploy(busy) == ""
    assert PLAN.blocks_deploy(date(2027, 2, 17)) == ""
    monkeypatch.setattr(upkeep, "plan", lambda: PLAN)
    assert upkeep.main() == 0
    capsys.readouterr()


@pytest.mark.today("2027-02-18")
def test_the_gate_says_why(monkeypatch, capsys) -> None:
    monkeypatch.setattr(upkeep, "plan", lambda: PLAN)
    assert upkeep.main() == 1
    assert "2~4학년 수강신청" in capsys.readouterr().out


def test_two_marks_at_once_are_both_kept(service) -> None:
    """누르는 사이에 다른 요청이 저장돼도 서로의 기록을 지우지 않는다."""
    with ThreadPoolExecutor(2) as both:
        list(both.map(lambda t: service.set_done(t.id, True), (TASK, LATER) * 10))
    assert set(service._load()["done"]) == {TASK.id, LATER.id}


def test_a_busy_day_we_chose_to_deploy_on_is_not_listed_as_blocked(service) -> None:
    service._plan = replace(PLAN, deploy_anyway=frozenset({"2027-02-18"}))
    assert not [i for i in service.items(date(2026, 12, 28)) if i.kind == "busy"]


# ── 스스로 채운 날짜 ─────────────────────────────────────────────────────

FILLED = NextDate(
    Term(2027, 2),
    date(2027, 8, 2),
    date(2027, 8, 31),
    "n9",
    "2027학년도 2학기 복학 일정 안내",
    "https://www.kw.ac.kr/n9",
    "2027-06-22",
)


def test_filled_days_are_shown_for_two_days_without_an_alert(service) -> None:
    service._questions = _Questions(quiet=True)
    service._questions.fills = [("a", "복학은 언제 하나요?", FILLED), ("b", "예비군은요?", FILLED)]
    assert _at(service, "2027-06-23T09:01") == []  # 정할 것이 아니다
    [line] = service.to_decide(datetime(2027, 6, 23, 10, tzinfo=KST))
    assert (line.kind, line.title, line.url) == ("filled", FILLED.title, "/notice/?id=n9")
    assert line.why == "8.2~8.31, 답변 2건"
    assert _kinds(service, "2027-06-24T10:00") == ["filled"]
    _at(service, "2027-06-25T09:01")
    assert _kinds(service, "2027-06-25T10:00") == []


def test_filled_days_ride_along_when_there_is_something_to_decide(service) -> None:
    service._questions = _Questions(quiet=True)
    service._questions.fills = [("a", "복학은 언제 하나요?", FILLED)]
    service._cards.wrong = [Doubt("ended/a", "ended", "국가장학금 신청", "끝났다", "2027-06-22")]
    [(title, body)] = _at(service, "2027-06-23T09:01")
    assert title == "오늘 정할 것 1건"
    assert body.splitlines()[-1] == f"자동 반영 날짜: {FILLED.title}"


def test_a_day_that_changed_is_told_as_new(service) -> None:
    service._questions = _Questions(quiet=True)
    service._questions.fills = [("a", "복학은 언제 하나요?", FILLED)]
    _at(service, "2027-06-23T09:01")
    moved = replace(FILLED, ends_on=date(2027, 9, 3))
    service._questions.fills = [("a", "복학은 언제 하나요?", moved)]
    _at(service, "2027-07-10T09:01")
    [line] = service.to_decide(datetime(2027, 7, 10, 10, tzinfo=KST))
    assert line.why == "8.2~9.3, 답변 1건"


def test_a_notice_we_could_not_use_is_told_with_the_reason(service) -> None:
    service._questions = _Questions(quiet=True)
    unsure = Unsure("n9", FILLED.title, "2027-06-22", "해당 마감 둘 이상")
    service._questions.stuck = [("a", "복학은 언제 하나요?", unsure), ("b", "예비군은요?", unsure)]
    assert _at(service, "2027-06-23T09:01") == _at(service, "2027-06-24T09:01") == []
    [(title, body)] = _at(service, "2027-06-25T09:01")  # 이틀이 지나도 그대로다
    assert title == "오늘 정할 것 1건" and body == f"날짜 미반영: {FILLED.title}"
    [line] = service.to_decide(datetime(2027, 6, 25, 10, tzinfo=KST))
    assert line.why == "해당 마감 둘 이상, 답변 2건"
    assert _at(service, "2027-06-26T09:01") == []


def test_a_notice_read_again_for_a_day_brings_no_alert(service) -> None:
    service._questions = _Questions(quiet=True)
    unsure = Unsure("n9", FILLED.title, "2027-06-22", "공고 분석 미완료")
    asked = ("a", "복학은 언제 하나요?")
    for day in range(1, 13):  # 사흘마다 하루씩 원문을 다시 받는다
        is_reading = day % 3 == 0
        service._questions.stuck = [(*asked, unsure)] if is_reading else []
        service._questions.fills = [] if is_reading else [(*asked, FILLED)]
        assert _at(service, f"2027-07-{day:02}T09:01") == []


def test_a_notice_that_never_came_has_nowhere_to_go(service) -> None:
    service._questions = _Questions(quiet=True)
    missing = Unsure("", "2027학년도 2학기 휴학 일정", "2027-07-01", "공고 없음")
    service._questions.stuck = [("a", "휴학은 언제 하나요?", missing)]
    _at(service, "2027-07-01T09:01")
    [line] = service.to_decide(datetime(2027, 7, 3, 10, tzinfo=KST))
    assert (line.kind, line.title, line.url) == ("unfilled", missing.title, "")
