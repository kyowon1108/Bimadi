"""일정에 등록한 마감이 원문에서 바뀌면 그 사람에게 한 번 알린다. 확실하지 않으면 알리지 않는다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.ai.grounding import quote_appears_in_text
from app.adapters.push.web_push import PushResult
from app.domain.deadline_change import (
    MovedDeadline,
    Reading,
    _by_new_names,
    changes_between,
    same_moment,
)
from app.domain.notice import Notice, NoticeAttachment, NoticeImage
from app.domain.student import BookmarkItem, PickedDeadline
from app.services.attachment_desk import READER_EDITION
from app.services.deadline_change_service import KST
from app.services.pauses import Switch
from tests.support.notices import due, read_notice, store
from tests.support.people import bookmark, join, me, register, saved_ids, student
from tests.support.push import FakeSender, device_body

NOTED = "2026-12-28T15:00:00+09:00"


@pytest.fixture
def settings() -> dict[str, str]:
    return {"TELL_MOVED_DEADLINES": "true"}


def _notice(ends_at: str, version: int = 1, label: str = "신청", **more) -> Notice:
    quote = f"신청 마감은 {ends_at}입니다"
    spec = replace(due(label, ends_at, quote=quote), **more.pop("spec", {}))
    usual = {"body_text": f"안내문 {quote}", "content_hash": f"h{version}"}
    return read_notice("n1", "캠퍼스 사진 공모전", spec, **(usual | more))


OLD = _notice("2027-01-09T18:00")


def _moved(new: Notice, old: Notice = OLD) -> list[tuple[str, str]]:
    found = changes_between(Reading.of(old), Reading.of(new), new, NOTED, quote_appears_in_text)
    return [(c.before, c.after) for c in found if c.is_real]


def test_a_day_brought_forward_or_put_off_is_a_change() -> None:
    assert _moved(_notice("2027-01-07T18:00", 2)) == [("2027-01-09T18:00", "2027-01-07T18:00")]
    assert _moved(_notice("2027-01-15T18:00", 2)) == [("2027-01-09T18:00", "2027-01-15T18:00")]


def test_reading_the_same_text_again_is_not_a_change() -> None:
    """원문은 그대로인데 다시 읽어 날짜만 달라졌다. 잘못 읽은 것이다."""
    assert _moved(_notice("2027-01-07T18:00", 1)) == []


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("2027-01-09", "2027-01-09T18:00"),  # 날만 있던 것에 시각이 붙었다
        ("2027-01-10T00:00", "2027-01-09"),  # 0시를 앞날로 옮겨 적었다
        ("2027-01-10T00:00", "2027-01-09T23:59"),
    ],
)
def test_writing_the_same_moment_differently_is_not_a_change(before: str, after: str) -> None:
    assert same_moment(before, after)
    assert _moved(_notice(after, 2), _notice(before)) == []


def test_unsure_cases_are_left_alone() -> None:
    new = "2027-01-07T18:00"
    # 새 날이 원문에 없다
    assert _moved(_notice(new, 2, body_text="마감일은 추후 공지")) == []
    # 이름이 다른 마감이다
    assert _moved(_notice(new, 2, label="작품 제출")) == []
    # 같은 이름이 둘이면 어느 것이 옮겨 갔는지 모른다
    two = replace(
        _notice(new, 2), deadlines=(*_notice(new, 2).deadlines, due("신청", "2027-02-01"))
    )
    assert _moved(two) == []


def test_a_day_read_from_a_poster_needs_a_new_poster() -> None:
    def poster(ends_at: str, version: int, url: str) -> Notice:
        image = NoticeImage("poster", url, is_poster=True)
        return _notice(ends_at, version, images=(image,), spec={"from_image": True})

    old = poster("2027-01-09T18:00", 1, "https://x/a.png")
    assert _moved(poster("2027-01-07T18:00", 2, "https://x/a.png"), old) == []
    assert len(_moved(poster("2027-01-07T18:00", 2, "https://x/b.png"), old)) == 1


@pytest.mark.parametrize(
    ("before", "after", "said"),
    [
        ("2027-01-09T18:00", "2027-01-07T18:00", "마감이 1.9에서 1.7로 바뀌었어요"),
        ("2027-01-09T18:00", "2027-01-10T18:00", "마감이 1.9에서 1.10으로 바뀌었어요"),
        ("2027-01-09T18:00", "2027-01-13", "마감이 1.9에서 1.13으로 바뀌었어요"),
        ("2027-01-09T18:00", "2027-01-09T15:00", "마감이 1.9 18:00에서 15:00로 바뀌었어요"),
        ("2027-01-09T18:00", "2027-01-09T15:30", "마감이 1.9 18:00에서 15:30으로 바뀌었어요"),
    ],
)
def test_it_says_from_when_to_when(before: str, after: str, said: str) -> None:
    assert MovedDeadline("신청", before, after).text == said


class _Life:
    """공지를 고쳐 올리고, 때를 옮겨 가며 알림을 보낸다."""

    def __init__(self, client: TestClient, sender: FakeSender) -> None:
        self.client, self.sender = client, sender
        self.container = client.app.state.container  # type: ignore[attr-defined]
        self.changes = self.container.deadline_changes
        self.changes._sender = sender

    def read(self, *notices: Notice) -> None:
        """원문을 끝까지 읽었다고 적는다."""
        store(self.client, *notices)
        with self.container.db.connection() as conn:
            for n in notices:
                conn.execute(
                    "INSERT OR REPLACE INTO notice_sync_state (notice_id, ai_attempt_hash, "
                    "ai_succeeded) VALUES (?, ?, 1)",
                    (n.id, n.content_hash),
                )

    def at(self, moment: str) -> int:
        now = datetime.fromisoformat(moment).replace(tzinfo=KST)
        self.changes._now, self.changes._looked_at = lambda: now, 0.0
        return self.changes.step()

    @property
    def bodies(self) -> list[str]:
        return [message.body for _, message in self.sender.sent]


@pytest.fixture
def life(client: TestClient, sender: FakeSender) -> _Life:
    join(client)
    client.put("/api/v1/push/subscription", json=device_body())
    sender.sent.clear()
    return _Life(client, sender)


pytestmark = pytest.mark.today("2026-12-28")


def test_whoever_registered_it_hears_once_in_the_morning(life: _Life) -> None:
    life.read(OLD)
    register(life.client, OLD, "신청")
    assert life.at("2026-12-28T14:00") == 0
    life.read(_notice("2027-01-07T18:00", 2))
    assert life.at("2026-12-28T15:00") == 0  # 급하지 않으면 다음 날 아침이다
    assert life.at("2026-12-29T08:30") == 0
    assert life.at("2026-12-29T09:10") == 1
    assert life.bodies == ["마감이 1.9에서 1.7로 바뀌었어요"]
    assert life.at("2026-12-29T09:30") == life.at("2026-12-30T09:30") == 0
    assert life.client.get("/api/v1/notices/n1").json()["is_edited"]
    [task] = [t for t in life.client.get("/api/v1/term").json()["now"] if t["key"] == "notice:n1"]
    assert task["steps"][0]["is_edited"]


def test_a_deadline_moved_to_tomorrow_is_told_right_away_but_not_at_night(life: _Life) -> None:
    life.read(OLD)
    register(life.client, OLD, "신청")
    life.at("2026-12-28T14:00")
    life.read(_notice("2026-12-30T18:00", 2))
    assert life.at("2026-12-28T23:30") == 0
    assert life.at("2026-12-29T07:00") == 0
    assert life.at("2026-12-29T13:00") == 1


def test_one_that_already_passed_is_only_shown(life: _Life) -> None:
    life.read(OLD)
    register(life.client, OLD, "신청")
    life.at("2026-12-28T14:00")
    life.read(_notice("2026-12-28T10:00", 2))
    assert life.at("2026-12-28T15:00") == life.at("2026-12-29T09:10") == 0


def test_an_extension_after_the_end_is_told(life: _Life) -> None:
    life.read(OLD)
    register(life.client, OLD, "신청")
    life.at("2026-12-28T14:00")
    life.read(_notice("2027-01-20T18:00", 2))
    assert life.at("2027-01-11T09:10") == 0  # 이때 알아챘으니 다음 아침이다
    assert life.at("2027-01-12T09:10") == 1


def test_twice_in_a_day_only_the_last_is_told(life: _Life) -> None:
    life.read(OLD)
    register(life.client, OLD, "신청")
    life.at("2026-12-28T10:00")
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.read(_notice("2027-01-05T18:00", 3))
    life.at("2026-12-28T12:00")
    assert life.at("2026-12-29T09:10") == 1
    assert life.bodies == ["마감이 1.9에서 1.5로 바뀌었어요"]


def test_put_back_to_the_first_day_is_not_told(life: _Life) -> None:
    life.read(OLD)
    register(life.client, OLD, "신청")
    life.at("2026-12-28T10:00")
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.read(_notice("2027-01-09T18:00", 3))
    life.at("2026-12-28T12:00")
    assert life.at("2026-12-29T09:10") == 0


def test_only_registered_and_unfinished_deadlines(life: _Life) -> None:
    life.read(OLD)
    bookmark(life.client, "n1")  # 찜만 했다
    life.at("2026-12-28T14:00")
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T15:00")
    assert life.at("2026-12-29T09:10") == 0


def test_one_who_registered_after_the_change_already_knows(life: _Life) -> None:
    life.read(OLD)
    register(life.client, OLD, "신청")
    life.at("2026-12-28T10:00")
    new = _notice("2027-01-07T18:00", 2)
    life.read(new)
    life.at("2026-12-28T11:00")
    register(life.client, new, "신청")  # 바뀐 날로 다시 등록했다
    assert life.at("2026-12-29T09:10") == 0


def test_a_finished_deadline_is_left_alone(life: _Life) -> None:
    life.read(OLD)
    register(life.client, OLD, "신청")
    life.at("2026-12-28T10:00")
    life.client.put("/api/v1/term/steps", json={"key": "notice:n1", "step": "신청", "done": True})
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    assert life.at("2026-12-29T09:10") == 0


def test_a_notice_changed_but_not_read_yet_waits(life: _Life) -> None:
    """글만 바뀌고 아직 다시 읽지 않았으면 마감은 옛것이다. 읽은 뒤에 견준다."""
    life.read(OLD)
    register(life.client, OLD, "신청")
    life.at("2026-12-28T10:00")
    store(life.client, _notice("2027-01-09T18:00", 2))
    life.at("2026-12-28T11:00")
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T12:00")
    assert life.at("2026-12-29T09:10") == 1


def test_a_failed_device_is_tried_again(life: _Life) -> None:
    life.read(OLD)
    register(life.client, OLD, "신청")
    life.at("2026-12-28T10:00")
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.sender.answer = PushResult.FAILED
    assert life.at("2026-12-29T09:10") == 0
    life.sender.answer = PushResult.SENT
    assert life.at("2026-12-29T09:20") == 1


def test_the_mark_stays_a_month(life: _Life) -> None:
    life.read(OLD)
    register(life.client, OLD, "신청")
    life.at("2026-12-28T10:00")
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.at("2027-01-20T10:00")
    assert life.changes.has_moved("n1")
    life.at("2027-01-28T10:00")
    assert not life.changes.has_moved("n1")


@pytest.mark.parametrize(
    ("posted_at", "updated_at", "is_edited"),
    [
        ("2026-12-21", "2026-12-22", True),
        ("2026-12-21", "2026-12-21", False),
        ("2026-12-21", "", False),
    ],
)
def test_the_day_the_school_edited_it(
    client: TestClient, posted_at: str, updated_at: str, is_edited: bool
) -> None:
    store(client, replace(OLD, posted_at=posted_at, updated_at=updated_at))
    assert client.get("/api/v1/notices/n1").json()["is_edited"] is is_edited


def _rows(life: _Life) -> int:
    with life.container.db.connection() as conn:
        return conn.execute("SELECT count(*) FROM push_sent").fetchone()[0]


def _told(life: _Life, *days: str) -> list[str]:
    """이날들 아침에 온 알림."""
    life.sender.sent.clear()
    for day in days:
        life.at(f"{day}T09:10")
    return life.bodies


def _start(life: _Life, *notices: Notice, labels: tuple[str, ...] = ("신청",)) -> None:
    life.read(*notices)
    register(life.client, notices[0], *labels)
    life.at("2026-12-28T10:00")


def test_it_does_not_come_back_every_month(life: _Life) -> None:
    """마감이 석 달 뒤여도 한 번만 알린다."""
    _start(life, _notice("2027-03-20"))
    life.read(_notice("2027-03-10", 2))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29", "2027-01-29", "2027-03-01")) == 1


def test_a_corrected_reading_is_never_told_later(life: _Life) -> None:
    """잘못 읽은 것을 고쳐 읽었고, 그 뒤 원문에 문의처만 더해졌다."""
    _start(life, _notice("2027-01-09"))
    life.read(_notice("2027-01-07"))
    life.at("2026-12-28T11:00")
    life.read(_notice("2027-01-07", 2, body_text="안내문 신청 마감은 2027-01-07입니다. 문의 5000"))
    life.at("2026-12-28T12:00")
    assert _told(life, "2026-12-29") == []


def test_picking_another_day_that_was_already_written_is_not_a_change() -> None:
    both = "신청 마감은 2027-01-07입니다. 2차 신청 마감은 2027-01-09입니다"
    old = _notice("2027-01-09", body_text=both)
    assert _moved(_notice("2027-01-07", 2, body_text=both + " 문의 5000"), old) == []


def test_a_deadline_one_did_not_register_is_not_told(life: _Life) -> None:
    """등록한 추천서가 사라지고, 등록하지 않은 신청이 당겨졌다."""
    letter = due("추천서 우편 제출", "2027-01-09T18:00", kind="document", quote="추천서 1월 9일")
    old = _notice("2027-01-09T18:00")
    _start(life, replace(old, deadlines=(*old.deadlines, letter)), labels=("추천서 우편 제출",))
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    assert _told(life, "2026-12-29") == []


def test_copies_ring_once_even_if_one_has_no_clock(life: _Life) -> None:
    twin = replace(OLD, id="n2", source_board="dept-law")
    _start(life, OLD, twin)
    new = _notice("2027-01-07T18:00", 2)
    life.read(new, replace(_notice("2027-01-07", 2), id="n2", source_board="dept-law"))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29", "2026-12-30")) == 1


def test_put_back_after_it_was_told_is_told_again(life: _Life) -> None:
    _start(life, OLD)
    life.read(_notice("2027-01-15T18:00", 2))
    life.at("2026-12-28T11:00")
    assert _told(life, "2026-12-29") == ["마감이 1.9에서 1.15로 바뀌었어요"]
    life.read(_notice("2027-01-09T18:00", 3))
    life.at("2026-12-29T15:00")
    assert _told(life, "2026-12-30", "2026-12-31") == ["마감이 1.15에서 1.9로 바뀌었어요"]


def test_a_name_written_a_little_differently_is_not_followed(life: _Life) -> None:
    """마감이 하나뿐이어도 이름이 달라지면 같은 마감인지 모른다."""
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29")) == 1
    life.read(_notice("2027-01-05T18:00", 3, label="신청 마감"))
    life.at("2026-12-29T15:00")
    assert _told(life, "2026-12-30") == []


def test_extended_after_the_told_day_passed(life: _Life) -> None:
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29")) == 1
    life.read(_notice("2027-01-20T18:00", 3))
    life.at("2027-01-08T15:00")
    assert _told(life, "2027-01-09") == ["마감이 1.7에서 1.20으로 바뀌었어요"]


def test_two_in_one_notice_come_as_one_alert(life: _Life) -> None:
    def both(first: str, second: str, version: int) -> Notice:
        one = _notice(first, version)
        paper = due("서류 제출", second, kind="document", quote=f"서류는 {second}까지")
        body = f"{one.body_text} 서류는 {second}까지"
        return replace(one, deadlines=(*one.deadlines, paper), body_text=body)

    _start(life, both("2027-01-09", "2027-01-15", 1), labels=("신청", "서류 제출"))
    life.read(both("2027-01-07", "2027-01-13", 2))
    life.at("2026-12-28T11:00")
    [body] = _told(life, "2026-12-29", "2026-12-30")
    assert body == "마감 2개가 바뀌었어요\n신청 1.9 → 1.7\n서류 제출 1.15 → 1.13"


def test_a_second_device_does_not_ring_for_old_news(life: _Life) -> None:
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29")) == 1
    life.client.put("/api/v1/push/subscription", json=device_body("second"))
    assert _told(life, "2026-12-30", "2027-01-05") == []


def test_registered_before_we_read_the_new_text(life: _Life) -> None:
    """원문은 이미 바뀌었는데 아직 읽지 않은 사이에 옛 날로 등록했다."""
    life.read(OLD)
    life.at("2026-12-28T10:00")
    store(life.client, _notice("2027-01-09T18:00", 2))
    register(life.client, OLD, "신청")
    life.at("2026-12-28T10:30")
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29")) == 1


def test_a_failing_device_is_tried_less_and_less_often(life: _Life) -> None:
    """알림 서버가 30분 막혔다 풀리면 그 뒤에 간다. 하루 내내 막히면 여섯 번에서 멈춘다."""
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.sender.answer = PushResult.FAILED
    life.sender.sent.clear()
    for minute in range(10, 50, 5):
        life.at(f"2026-12-29T09:{minute}")
    assert len(life.bodies) == 4
    for hour in range(10, 22):
        life.at(f"2026-12-29T{hour}:30")
    assert len(life.bodies) == 6
    life.sender.answer = PushResult.SENT
    assert life.at("2026-12-30T10:00") == 0


def test_only_the_deadline_that_moved_is_marked(life: _Life) -> None:
    paper = due("서류 제출", "2027-01-07T18:00", kind="document", quote="서류는 1월 7일까지")
    _start(life, replace(OLD, deadlines=(*OLD.deadlines, paper)), labels=("신청", "서류 제출"))
    new = _notice("2027-01-07T18:00", 2)
    life.read(replace(new, deadlines=(*new.deadlines, paper)))
    life.at("2026-12-28T11:00")
    [task] = [t for t in life.client.get("/api/v1/term").json()["now"] if t["key"] == "notice:n1"]
    assert {s["title"]: s["is_edited"] for s in task["steps"]} == {"신청": True, "서류 제출": False}


def test_a_table_can_be_the_evidence() -> None:
    row = "2. 18.(목) 10:00~15:00 | 공과대학"
    table = "2. 18.(목) 10:00~15:00\n공과대학"
    new = _notice("2027-02-18T15:00", 2, body_text=table, spec={"evidence_quote": row})
    assert len(_moved(new, _notice("2027-02-17T15:00"))) == 1


def test_a_day_that_was_always_there_is_not_new_even_if_the_notice_had_ended() -> None:
    text = "신청 마감은 2026-12-20입니다. 추가 신청 마감은 2027-01-20입니다"
    old = _notice("2026-12-20", body_text=text)
    assert _moved(_notice("2027-01-20", 2, body_text=text + " 문의 5000"), old) == []


def test_text_read_by_newer_code_is_not_a_change() -> None:
    new = _notice("2027-01-07T18:00", 2)

    def found(edition: str) -> int:
        before, now = Reading.of(OLD, "old"), Reading.of(new, edition)
        [one] = changes_between(before, now, new, NOTED, quote_appears_in_text)
        return int(one.is_real)

    assert (found("new"), found("old")) == (0, 1)


@pytest.mark.parametrize("before", ["2027-01-09T23:59", "2027-01-10T00:00"])
def test_midnight_brought_forward_to_the_evening_is_a_change(before: str) -> None:
    assert not same_moment(before, "2027-01-09T18:00")
    shown = MovedDeadline("신청", before, "2027-01-09T18:00").text
    assert shown == "마감이 1.9 24:00에서 18:00로 바뀌었어요"


def test_a_corrected_year_says_the_year() -> None:
    shown = MovedDeadline("신청", "2026-01-09", "2027-01-09").text
    assert shown == "마감이 2026.1.9에서 2027.1.9로 바뀌었어요"


def test_undoing_a_removal_keeps_what_was_told(life: _Life) -> None:
    """되돌리면 처음 등록한 날이 돌아온다. 이미 들은 날을 잊으면 같은 알림이 다시 간다."""
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29")) == 1
    removed = life.client.delete("/api/v1/bookmarks/n1").json()["bookmark"]
    body = {"notice_id": "n1", "deadlines": removed["deadlines"]}
    assert life.client.post("/api/v1/bookmarks", json=body).status_code == 200
    assert _told(life, "2026-12-30") == []


def test_a_misread_change_is_corrected_before_it_is_told(life: _Life) -> None:
    text = "안내문 신청 마감은 2027-01-07입니다 신청 마감은 2027-01-08입니다"
    _start(life, _notice("2027-01-09"))
    life.read(_notice("2027-01-07", 2, body_text=text))
    life.at("2026-12-28T11:00")
    life.read(_notice("2027-01-08", 2, body_text=text))
    life.at("2026-12-28T12:00")
    assert _told(life, "2026-12-29") == ["마감이 1.9에서 1.8로 바뀌었어요"]


BOTH = "안내문 신청 마감은 2027-01-07입니다 신청 마감은 2027-01-08입니다"


def test_reading_it_again_after_telling_does_not_ring_again(life: _Life) -> None:
    """원문은 그대로인데 알린 뒤에 다른 날로 고쳐 읽었다."""
    _start(life, _notice("2027-01-09"))
    life.read(_notice("2027-01-07", 2, body_text=BOTH))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29")) == 1
    life.read(_notice("2027-01-08", 2, body_text=BOTH))
    life.at("2026-12-29T11:00")
    assert _told(life, "2026-12-30", "2026-12-31") == []


def test_another_deadline_on_the_old_day_does_not_hide_it(life: _Life) -> None:
    """신청과 서류가 같은 날이었다. 신청만 당겨졌고 서류는 등록하지 않았다."""
    paper = due("서류 제출", "2027-01-09T18:00", kind="document", quote="서류는 1월 9일까지")
    _start(life, replace(OLD, deadlines=(*OLD.deadlines, paper)))
    new = _notice("2027-01-07T18:00", 2)
    life.read(replace(new, deadlines=(*new.deadlines, paper)))
    life.at("2026-12-28T11:00")
    assert _told(life, "2026-12-29") == ["마감이 1.9에서 1.7로 바뀌었어요"]


def test_a_new_photo_beside_the_same_poster_is_not_a_new_day() -> None:
    def poster(ends_at: str, version: int, *more: NoticeImage) -> Notice:
        images = (NoticeImage("p", "https://x/p.jpg", is_poster=True), *more)
        return _notice(ends_at, version, images=images, spec={"from_image": True})

    photo = NoticeImage("x", "https://x/x.jpg")
    assert _moved(poster("2027-01-07T18:00", 2, photo), poster("2027-01-09T18:00", 1)) == []


@pytest.mark.parametrize(("had_all", "found"), [(True, 1), (False, 0)])
def test_a_day_deep_in_an_attachment(had_all: bool, found: int) -> None:
    """앞서 첨부를 다 읽지 못했으면 그때도 있던 말인지 알 수 없다."""
    new = _notice("2027-01-07T18:00", 2, body_text="첨부 참고")
    old = _notice("2027-01-09T18:00", body_text="첨부 참고")
    before = Reading.of(old, files="신청 마감은 2027-01-09T18:00입니다" if had_all else None)
    now = Reading.of(new, files="가" * 900 + " 신청 마감은 2027-01-07T18:00입니다")
    [one] = changes_between(before, now, new, NOTED, quote_appears_in_text)
    assert one.is_real is bool(found)


def test_the_whole_attachment_is_read_from_what_we_kept(life: _Life) -> None:
    file = NoticeAttachment(
        "a", "요강.pdf", "pdf", "https://www.kw.ac.kr/a.pdf", "https://www.kw.ac.kr/"
    )
    _start(life, _notice("2027-01-09T18:00", body_text="첨부 참고", attachments=(file,)))
    repo = life.container.notice_repo

    def keep(version: int, day: str) -> None:
        text = "가" * 900 + f" 신청 마감은 {day}입니다"
        kept = {
            "attachment_texts": [["요강.pdf", text]],
            "attachment_states": {"a": "read"},
            "full_attachments_complete": True,
            "reader": READER_EDITION,
        }
        repo.save_cached_analysis(f"h{version}", "llm", kept)

    keep(2, "2027-01-09T18:00")
    life.read(_notice("2027-01-09T18:00", 2, body_text="첨부 참고", attachments=(file,)))
    life.at("2026-12-28T10:30")
    keep(3, "2027-01-07T18:00")
    life.read(_notice("2027-01-07T18:00", 3, body_text="첨부 참고", attachments=(file,)))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29")) == 1


def test_only_the_device_that_missed_it_is_tried_again(life: _Life) -> None:
    life.client.put("/api/v1/push/subscription", json=device_body("b"))
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.sender.answers = {"b": PushResult.FAILED}
    life.sender.sent.clear()
    life.at("2026-12-29T09:10")
    life.sender.answers = {}
    life.changes._tries.clear()  # 그사이 서버가 다시 켜졌다
    life.at("2026-12-29T09:20")
    assert sorted(name for name, _ in life.sender.sent) == ["a", "b", "b"]


def test_put_back_a_month_later_is_told(life: _Life) -> None:
    """알린 기록이 지워진 뒤다. 학생이 마지막으로 들은 날은 3월 10일이다."""
    _start(life, _notice("2027-03-20"))
    life.read(_notice("2027-03-10", 2))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29")) == 1
    life.read(_notice("2027-03-20", 3))
    life.at("2027-01-31T15:00")
    assert _told(life, "2027-02-01") == ["마감이 3.10에서 3.20으로 바뀌었어요"]


def test_nothing_about_a_student_is_kept_after_telling(life: _Life) -> None:
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    assert len(_told(life, "2026-12-29")) == 1

    assert _rows(life) == 0


def test_the_mark_on_a_deadline_stays_until_it_ends(life: _Life) -> None:
    _start(life, _notice("2027-03-20"))
    life.read(_notice("2027-03-10", 2))
    life.at("2026-12-28T11:00")
    life.at("2027-02-20T10:00")
    assert life.changes.moved().has("n1", "신청", "2027-03-10")
    life.at("2027-03-10T10:00")  # 날만 적힌 마감은 그날 밤에 끝난다
    assert life.changes.moved().has("n1", "신청", "2027-03-10")
    life.at("2027-03-11T10:00")
    assert not life.changes.moved().has("n1", "신청", "2027-03-10")


def test_a_notice_saved_while_we_compare_is_left_for_later(life: _Life, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """고른 뒤 읽기 전에 새 원문이 옛 마감과 함께 저장됐다."""
    _start(life, OLD)
    life.read(_notice("2027-01-09T18:00", 2))
    repo = life.container.notice_repo
    real = repo.get_many

    def saved_meanwhile(ids):  # type: ignore[no-untyped-def]
        store(life.client, _notice("2027-01-09T18:00", 3, body_text="마감은 1월 7일"))
        return real(ids)

    monkeypatch.setattr(repo, "get_many", saved_meanwhile)
    life.at("2026-12-28T11:00")
    monkeypatch.setattr(repo, "get_many", real)
    life.read(_notice("2027-01-07T18:00", 3))
    life.at("2026-12-28T12:00")
    assert len(_told(life, "2026-12-29")) == 1


# --- 배포를 막은 두 검토에서 재현된 것


def _both(first: str, second: str, version: int, paper: str = "서류 제출") -> Notice:
    """신청과 서류 마감이 따로 있는 공지."""
    one = _notice(first, version)
    papers = due(paper, second, kind="document", quote=f"서류는 {second}까지")
    body = f"{one.body_text} 서류는 {second}까지"
    return replace(one, deadlines=(*one.deadlines, papers), body_text=body)


def _picks(life: _Life, student_id: str = "") -> list[tuple[str, str, str, bool]]:
    """저장된 그대로의 (공지, 이름, 때, 끝냈는가)."""
    who = student_id or (me(life.client) or {})["id"]
    saved = life.container.bookmark_repo.list_for_student(who)
    return [(b.notice_id, p.label, p.ends_at, bool(p.done_at)) for b in saved for p in b.picks]


def _days(life: _Life) -> list[tuple[str, str]]:
    return [(label, ends_at[5:10]) for _, label, ends_at, _ in _picks(life)]


def _while_sending(
    life: _Life, monkeypatch: pytest.MonkeyPatch, what: Callable[[], object]
) -> None:
    """알림 서버의 답을 기다리는 동안 학생이 화면에서 무엇을 한다."""
    real = life.sender.send

    def send(*sent):  # type: ignore[no-untyped-def]
        what()
        return real(*sent)

    monkeypatch.setattr(life.sender, "send", send)


def test_a_moved_paper_deadline_leaves_the_application_alone(life: _Life) -> None:
    _start(life, _both("2027-01-09T18:00", "2027-01-11T18:00", 1))
    life.read(_both("2027-01-09T18:00", "2027-01-12T18:00", 2))
    life.at("2026-12-28T11:00")
    assert _told(life, "2026-12-29") == []
    assert _days(life) == [("신청", "01-09")]


def test_when_both_move_each_follows_its_own_name(life: _Life) -> None:
    paper = "우편 접수 마감"  # 줄이면 `신청`과 같은 이름이 된다
    _start(life, _both("2027-01-09", "2027-01-15", 1, paper), labels=(paper,))
    life.read(_both("2027-01-11", "2027-01-18", 2, paper))
    life.at("2026-12-28T11:00")
    assert _told(life, "2026-12-29") == ["마감이 1.15에서 1.18로 바뀌었어요"]
    assert _days(life) == [(paper, "01-18")]


def test_a_paper_deadline_moved_onto_the_application_day_marks_only_itself(life: _Life) -> None:
    before = _both("2027-01-09T18:00", "2027-01-15T18:00", 1)
    _start(life, before, labels=("신청", "서류 제출"))
    life.read(_both("2027-01-09T18:00", "2027-01-09T18:00", 2))
    life.at("2026-12-28T11:00")
    moved = life.changes.moved()
    assert not moved.has("n1", "신청", "2027-01-09T18:00")
    assert moved.has("n1", "서류 제출", "2027-01-09T18:00")


PAPER = due("서류 제출", "2027-01-20", kind="document", quote="서류는 1월 20일까지")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # 이름이 달라졌다
        ((OLD.deadlines[0],), (_notice("2027-01-07T18:00", label="신청 마감").deadlines[0],)),
        ((OLD.deadlines[0],), (_notice("2027-01-07T18:00", label="신청(연장)").deadlines[0],)),
        # 유일한 신청이 우편 접수로 바뀌었다
        (
            (OLD.deadlines[0],),
            (
                due(
                    "우편 접수 마감",
                    "2027-01-07T18:00",
                    kind="document",
                    quote="신청 마감은 2027-01-07T18:00입니다",
                ),
            ),
        ),
        # 이름은 같은데 갈래가 다르다
        (
            (OLD.deadlines[0],),
            (
                due(
                    "신청",
                    "2027-01-07T18:00",
                    kind="document",
                    quote="신청 마감은 2027-01-07T18:00입니다",
                ),
            ),
        ),
        # 다른 마감이 함께 생기거나 사라졌다
        ((OLD.deadlines[0],), (_notice("2027-01-07T18:00").deadlines[0], PAPER)),
        ((OLD.deadlines[0], PAPER), (_notice("2027-01-07T18:00").deadlines[0],)),
        # 같은 이름이 둘이다
        (
            (OLD.deadlines[0], due("신청", "2027-02-20")),
            (_notice("2027-01-07T18:00").deadlines[0], due("신청", "2027-02-20")),
        ),
    ],
)
def test_anything_but_the_day_changed_means_we_do_not_know(old: tuple, new: tuple) -> None:
    text = _notice("2027-01-07T18:00", 2)
    before, now = replace(OLD, deadlines=old), replace(text, deadlines=new)
    read = Reading.of(before), Reading.of(now)
    assert changes_between(*read, now, NOTED, quote_appears_in_text) == []


def test_the_others_may_stay_or_move_too() -> None:
    new = _notice("2027-01-07T18:00", 2)
    old, new = (replace(n, deadlines=(*n.deadlines, PAPER)) for n in (OLD, new))
    assert len(_moved(new, old)) == 1


def test_a_deadline_erased_long_ago_does_not_follow_the_only_one_left(life: _Life) -> None:
    """신청만 등록했다. 공지에서 신청이 사라지고 서류만 남은 뒤에 서류가 바뀌었다."""
    first, *later = (
        _both("2027-01-09", day, n)
        for n, day in enumerate(("2027-01-15", "2027-01-15", "2027-01-18"), 1)
    )
    _start(life, first)
    for hour, notice in enumerate(later, 11):
        life.read(replace(notice, deadlines=notice.deadlines[1:]))
        life.at(f"2026-12-28T{hour}:00")
    assert _told(life, "2026-12-29") == []


@pytest.mark.parametrize(
    ("registered", "told", "left"),
    [
        (("2027-01-09",), [], ["01-09"]),
        (("2027-01-09", "2027-02-20"), ["마감이 2.20에서 2.25로 바뀌었어요"], ["01-09", "02-25"]),
    ],
)
def test_of_two_rounds_with_one_name_only_the_moved_one_follows(
    life: _Life, registered: tuple[str, ...], told: list[str], left: list[str]
) -> None:
    """이름이 같은 두 모집이다. 1차가 공지에서 빠진 뒤에 2차가 바뀌었다."""
    first, second = due("신청", "2027-01-09"), _notice("2027-02-20")
    life.read(replace(second, deadlines=(first, *second.deadlines)))
    picks = [{"label": "신청", "ends_at": day} for day in registered]
    bookmark(life.client, "n1", deadlines=picks)
    life.at("2026-12-28T10:00")
    life.read(_notice("2027-02-20", 2))
    life.at("2026-12-28T11:00")
    life.read(_notice("2027-02-25", 3))
    life.at("2026-12-28T12:00")
    assert _told(life, "2026-12-29") == told
    assert [day for _, day in _days(life)] == left


def test_a_change_we_did_not_notice_does_not_break_the_next_one(life: _Life) -> None:
    """읽는 코드가 바뀐 사이에 1.7이 된 것은 적지 않았다. 다음에 바뀌면 등록한 날부터 말한다."""
    _start(life, OLD)
    life.changes._edition = "new"
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.read(_notice("2027-01-05T18:00", 3))
    life.at("2026-12-28T12:00")
    assert _told(life, "2026-12-29") == ["마감이 1.9에서 1.5로 바뀌었어요"]


def test_a_change_we_did_not_notice_between_two_that_wait(life: _Life) -> None:
    """1.7로 바뀐 것을 알리기 전에, 적지 못한 1.6을 지나 1.5가 되었다. 마지막 날을 따른다."""
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.changes._edition = "new"
    life.read(_notice("2027-01-06T18:00", 3))
    life.at("2026-12-28T12:00")
    life.read(_notice("2027-01-05T18:00", 4))
    life.at("2026-12-28T13:00")
    assert _told(life, "2026-12-29") == ["마감이 1.9에서 1.5로 바뀌었어요"]


def test_what_was_only_read_differently_is_not_told_along(life: _Life) -> None:
    """서류는 원문이 그대로인데 다른 날로 다시 읽었다. 신청이 바뀌었다고 함께 알리지 않는다."""
    _start(life, _both("2027-01-09", "2027-01-15", 1), labels=("신청", "서류 제출"))
    life.read(_both("2027-01-09", "2027-01-13", 1))
    life.at("2026-12-28T11:00")
    moved = _both("2027-01-07", "2027-01-13", 2)
    life.read(moved)
    life.at("2026-12-28T12:00")
    assert _told(life, "2026-12-29") == ["마감이 1.9에서 1.7로 바뀌었어요"]


def test_a_save_removed_while_sending_stays_removed(life: _Life, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    _while_sending(life, monkeypatch, lambda: life.client.delete("/api/v1/bookmarks/n1"))
    assert len(_told(life, "2026-12-29")) == 1
    assert saved_ids(life.client) == set()


def test_a_step_finished_while_sending_stays_finished(life: _Life, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _start(life, _both("2027-01-09", "2027-01-15", 1), labels=("신청", "서류 제출"))
    life.read(_both("2027-01-07", "2027-01-15", 2))
    life.at("2026-12-28T11:00")
    done = {"key": "notice:n1", "step": "서류 제출", "done": True}
    _while_sending(life, monkeypatch, lambda: life.client.put("/api/v1/term/steps", json=done))
    assert len(_told(life, "2026-12-29")) == 1
    assert sorted(_picks(life)) == [
        ("n1", "서류 제출", "2027-01-15", True),
        ("n1", "신청", "2027-01-07", False),
    ]


@pytest.mark.parametrize("change", ["remove", "finish", "choose"])
def test_moving_touches_only_what_still_holds_the_old_day(life: _Life, change: str) -> None:
    """옮길 것을 고른 뒤에 학생이 지웠거나, 끝냈거나, 다른 날로 다시 골랐다."""
    _start(life, OLD)
    who = (me(life.client) or {})["id"]
    if change == "remove":
        life.client.delete("/api/v1/bookmarks/n1")
    elif change == "finish":
        done = {"key": "notice:n1", "step": "신청", "done": True}
        life.client.put("/api/v1/term/steps", json=done)
    else:
        register(life.client, _notice("2027-01-08T18:00"), "신청")
    before = _picks(life)
    moved = [MovedDeadline("신청", "2027-01-09T18:00", "2027-01-07T18:00")]
    life.container.bookmark_repo.move_deadlines(who, {"n1"}, moved, "n1", "2026-12-28")
    assert _picks(life) == before
    assert _rows(life) == 0


def test_a_broken_device_does_not_hold_back_the_registered_day(life: _Life) -> None:
    """한 기기가 끝내 실패해도, 원래 날로 돌아오면 앞의 알림을 받은 기기에 알린다."""
    life.client.put("/api/v1/push/subscription", json=device_body("b"))
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.sender.answers = {"b": PushResult.FAILED}
    for hour in range(9, 22):
        life.at(f"2026-12-29T{hour:02d}:30")
    assert _days(life) == [("신청", "01-07")]
    life.read(_notice("2027-01-09T18:00", 3))
    life.at("2026-12-29T21:45")
    life.sender.answers = {}
    life.sender.sent.clear()
    life.at("2026-12-30T09:10")
    told = {name: message.body for name, message in life.sender.sent}
    assert told["a"] == "마감이 1.7에서 1.9로 바뀌었어요"


def test_a_device_that_missed_two_changes_hears_them_as_one(life: _Life) -> None:
    life.client.put("/api/v1/push/subscription", json=device_body("b"))
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.sender.answers = {"b": PushResult.FAILED}
    life.at("2026-12-29T21:30")
    life.sender.answers = {}
    life.sender.sent.clear()
    life.read(_notice("2027-01-05T18:00", 3))
    life.at("2026-12-29T21:40")
    life.at("2026-12-30T09:10")
    assert sorted((name, message.body) for name, message in life.sender.sent) == [
        ("a", "마감이 1.7에서 1.5로 바뀌었어요"),
        ("b", "마감이 1.9에서 1.5로 바뀌었어요"),
    ]


@pytest.mark.parametrize("devices", [("a",), ("a", "b")])
def test_a_day_the_school_took_back_is_never_told(life: _Life, devices: tuple[str, ...]) -> None:
    """내일로 당겨졌다는 알림이 실패했고, 다시 보내기 전에 원래 날로 돌아왔다."""
    for name in devices:
        life.client.put("/api/v1/push/subscription", json=device_body(name))
    _start(life, OLD)
    life.read(_notice("2026-12-29T18:00", 2))
    life.sender.answers = {"a": PushResult.FAILED}
    life.sender.sent.clear()
    life.at("2026-12-28T15:00")
    life.sender.answers = {}
    life.read(_notice("2027-01-09T18:00", 3))
    life.sender.sent.clear()
    life.at("2026-12-28T15:05")
    life.at("2026-12-29T09:10")
    said = [(name, message.body) for name, message in life.sender.sent]
    assert said == [(n, "마감이 12.29에서 1.9로 바뀌었어요") for n in devices if n != "a"]
    assert _days(life) == [("신청", "01-09")]


def test_a_retry_says_only_the_day_the_notice_has_now(life: _Life) -> None:
    _start(life, OLD)
    life.read(_notice("2026-12-29T18:00", 2))
    life.sender.answer = PushResult.FAILED
    life.at("2026-12-28T15:00")
    life.sender.answer = PushResult.SENT
    life.sender.sent.clear()
    life.read(_notice("2027-01-05T18:00", 3))
    assert life.at("2026-12-28T15:05") == 1
    assert life.bodies == ["마감이 1.9에서 1.5로 바뀌었어요"]


def test_a_retry_waits_while_the_notice_is_unclear(life: _Life) -> None:
    """다시 보내려는데 그 이름의 마감이 공지에서 사라졌다. 옛 날도 새 날도 말하지 않는다."""
    _start(life, OLD)
    life.read(_notice("2026-12-29T18:00", 2))
    life.sender.answer = PushResult.FAILED
    life.at("2026-12-28T15:00")
    life.sender.answer = PushResult.SENT
    life.sender.sent.clear()
    life.read(_notice("2027-01-05T18:00", 3, label="접수"))
    assert life.at("2026-12-28T15:05") == life.at("2026-12-29T09:10") == 0


def _untold(life: _Life) -> None:
    """바뀐 마감을 기기가 받지 못해 남아 있다."""
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.sender.answer = PushResult.FAILED
    life.at("2026-12-29T09:10")
    life.sender.answer = PushResult.SENT
    life.sender.sent.clear()
    assert _rows(life) == 1


@pytest.mark.parametrize("gone", ["save", "deadline", "finish", "device", "account"])
def test_what_is_not_told_yet_goes_with_what_it_was_about(life: _Life, gone: str) -> None:
    _untold(life)
    if gone == "save":
        life.client.delete("/api/v1/bookmarks/n1")
    elif gone == "deadline":
        bookmark(life.client, "n1", deadlines=[], clear=True)
    elif gone == "finish":
        done = {"key": "notice:n1", "step": "신청", "done": True}
        life.client.put("/api/v1/term/steps", json=done)
    elif gone == "device":
        life.client.request("DELETE", "/api/v1/push/subscription", json=device_body())
    else:
        life.client.delete("/api/v1/me")
    assert _rows(life) == 0


def test_registering_again_starts_clean(life: _Life) -> None:
    """새 날로 다시 등록했다. 지우기 전에 못 들은 것을 알리지 않는다."""
    _untold(life)
    life.client.delete("/api/v1/bookmarks/n1")
    life.client.request("DELETE", "/api/v1/push/subscription", json=device_body())
    register(life.client, _notice("2027-01-07T18:00", 2), "신청")
    life.client.put("/api/v1/push/subscription", json=device_body())
    assert _told(life, "2026-12-29", "2026-12-30") == []


def test_a_device_pushed_out_by_newer_ones_leaves_nothing(life: _Life) -> None:
    _untold(life)
    for name in "bcdef":  # 한 사람이 다섯 대까지 켠다
        life.client.put("/api/v1/push/subscription", json=device_body(name))
    assert _rows(life) == 0


def test_a_guest_who_logs_in_still_hears_what_was_missed(life: _Life) -> None:
    _untold(life)
    people = life.container.student_repo
    people.save(student(id="member"))
    guest = people.get_by_id((me(life.client) or {})["id"])
    life.container.auth_service._merge_guest(people.get_by_id("member"), guest)
    assert _told(life, "2026-12-29") == []  # 다섯 분을 기다린다
    assert life.at("2026-12-29T09:20") == 1


def test_a_server_that_died_before_sending_sends_it_later(life: _Life, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _start(life, OLD)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")

    def die() -> None:
        raise SystemExit

    with monkeypatch.context() as dying:
        _while_sending(life, dying, die)
        with pytest.raises(SystemExit):
            life.at("2026-12-29T09:10")
    life.changes._tries.clear()
    assert life.at("2026-12-29T09:20") == 1
    assert life.bodies == ["마감이 1.9에서 1.7로 바뀌었어요"]
    assert life.at("2026-12-29T09:30") == 0


def test_whoever_has_no_device_yet_still_follows_the_new_day(life: _Life) -> None:
    """알림을 끈 동안 바뀐 날은 화면에서 보았다. 켠 뒤에 원래 날로 돌아오면 그것을 알린다."""
    _start(life, OLD)
    life.client.request("DELETE", "/api/v1/push/subscription", json=device_body())
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    life.at("2026-12-29T09:10")
    assert _days(life) == [("신청", "01-07")]


def _with_copy(ends_at: str, version: int) -> tuple[Notice, Notice]:
    one = _notice(ends_at, version)
    return one, replace(one, id="n2", source_board="dept-law")


def _save_both_copies(life: _Life) -> None:
    """손님 때 저장한 사본의 찜이 합친 계정에 따로 남아 있다."""
    repo = life.container.bookmark_repo
    [mine] = repo.list_for_student((me(life.client) or {})["id"])
    repo.save(replace(mine, notice_id="n2"))


def test_every_copy_of_a_save_follows_the_new_day(life: _Life) -> None:
    _start(life, *_with_copy("2027-01-18T18:00", 1))
    _save_both_copies(life)
    life.read(*_with_copy("2027-01-15T18:00", 2))
    life.at("2026-12-28T11:00")
    assert _told(life, "2026-12-29") == ["마감이 1.18에서 1.15로 바뀌었어요"]
    assert {(uid, day[5:10]) for uid, _, day, _ in _picks(life)} == {
        ("n1", "01-15"),
        ("n2", "01-15"),
    }
    life.read(*_with_copy("2027-01-10T18:00", 3))
    life.at("2026-12-29T15:00")
    assert _told(life, "2026-12-30") == ["마감이 1.15에서 1.10으로 바뀌었어요"]
    [item] = life.client.get("/api/v1/bookmarks").json()["items"]
    assert [d["ends_at"] for d in item["deadlines"]] == ["2027-01-10T18:00"]


def _save_as(life: _Life, who: str, notice_id: str, *picks: PickedDeadline) -> None:
    life.container.student_repo.save(student(id=who))
    empty = BookmarkItem(who, notice_id, "원문 확인", "", "", "2026-12-20T00:00:00+00:00")
    life.container.bookmark_repo.save(empty.with_picks(picks))


FINISHED = "2026-12-28T01:00:00+00:00"
WAS, IS = "2027-01-09T18:00", "2027-01-07T18:00"


@pytest.mark.parametrize("theirs", ["n1", "n2"])
def test_joining_accounts_keeps_a_finished_step_finished(life: _Life, theirs: str) -> None:
    """손님이 끝낸 옛 날의 신청과, 계정에 옮겨 적힌 새 날의 신청은 하나다."""
    _start(life, *_with_copy(WAS, 1))
    life.read(*_with_copy(IS, 2))
    life.at("2026-12-28T11:00")
    _save_as(life, "member", "n1", PickedDeadline("신청", IS))
    _save_as(life, "guest", theirs, PickedDeadline("신청", WAS, FINISHED))
    people = life.container.student_repo
    member = people.get_by_id("member")
    life.container.auth_service._merge_guest(member, people.get_by_id("guest"))
    [item] = life.container.schedule_service.list_bookmarks(member)
    assert [(d["ends_at"], d["done_at"]) for d in item["deadlines"]] == [(IS, FINISHED)]


def test_joining_never_guesses_that_two_names_are_one(life: _Life) -> None:
    """끝낸 것이 다시 남는 편이, 하지 않은 신청이 끝난 것으로 보이는 것보다 낫다."""
    _start(life, _notice("2027-02-20T18:00"))
    _save_as(life, "member", "n1", PickedDeadline("신청", "2027-02-20T18:00"))
    _save_as(life, "guest", "n1", PickedDeadline("신청", WAS, FINISHED))
    people = life.container.student_repo
    life.container.auth_service._merge_guest(people.get_by_id("member"), people.get_by_id("guest"))
    assert ("n1", "신청", "2027-02-20T18:00", False) in _picks(life, "member")


def test_the_number_stays_when_the_registered_day_is_moved(life: _Life) -> None:
    """바뀐 날로 옮겨 적어도 번호는 그대로다. 번호가 붙은 것만으로는 바뀐 것이 아니다."""

    def numbers() -> list[str]:
        [saved] = life.container.bookmark_repo.list_for_student(who)
        return [p.deadline_id for p in saved.picks]

    life.read(OLD)
    register(life.client, OLD, "신청")
    who = life.client.get("/api/v1/me").json()["student"]["id"]
    first = numbers()
    with life.container.db.connection() as conn:
        conn.execute("UPDATE notices SET deadline_ids_json='{}'")
        conn.execute("UPDATE notices SET deadlines_json=json_remove(deadlines_json, '$[0].id')")
    life.at("2026-12-28T14:00")
    assert life.container.notice_repo.number_deadlines() == 1
    life.at("2026-12-28T15:00")
    assert not life.client.get("/api/v1/notices/n1").json()["is_edited"]
    life.read(_notice(IS, 2))
    life.at("2026-12-28T16:00")
    assert _told(life, "2026-12-29") == ["마감이 1.9에서 1.7로 바뀌었어요"]
    assert numbers() == first != [""]
    assert _picks(life, who) == [("n1", "신청", IS, False)]


def test_switched_off_it_only_marks_the_change(life: _Life) -> None:
    service = life.container.deadline_changes
    service._tells = False
    _start(life, OLD)
    life.read(_notice(IS, 2))
    life.at("2026-12-28T11:00")
    assert _told(life, "2026-12-29", "2026-12-30") == []
    assert life.client.get("/api/v1/notices/n1").json()["is_edited"]
    service._tells = True  # 켜는 날 묵은 것이 쏟아지지 않는다
    assert _told(life, "2026-12-31") == []


def test_finishing_the_first_round_does_not_finish_the_second(life: _Life) -> None:
    life.read(_notice("2027-02-20T18:00", label="2차 신청"))
    _save_as(life, "member", "n1", PickedDeadline("2차 신청", "2027-02-20T18:00"))
    _save_as(life, "guest", "n1", PickedDeadline("1차 신청", WAS, FINISHED))
    people = life.container.student_repo
    life.container.auth_service._merge_guest(people.get_by_id("member"), people.get_by_id("guest"))
    assert [(label, done) for _, label, _, done in _picks(life, "member")] == [
        ("1차 신청", True),
        ("2차 신청", False),
    ]


def test_joining_keeps_days_that_no_change_connects(life: _Life) -> None:
    """마감이 여럿인 공지에서 이름이 같은 두 날이다. 옮겨졌다는 기록이 없다."""
    _start(life, _both(WAS, "2027-01-20", 1))
    _save_as(life, "member", "n1", PickedDeadline("신청", "2027-02-20T18:00"))
    _save_as(life, "guest", "n1", PickedDeadline("신청", WAS, FINISHED))
    people = life.container.student_repo
    life.container.auth_service._merge_guest(people.get_by_id("member"), people.get_by_id("guest"))
    assert sorted(_picks(life, "member")) == [
        ("n1", "신청", WAS, True),
        ("n1", "신청", "2027-02-20T18:00", False),
    ]


def test_a_change_not_told_yet_is_still_told_after_joining(life: _Life) -> None:
    """두 계정 모두 옛 날로 적혀 있다. 합치면서 새 날로 옮기면 알릴 것이 사라진다."""
    _start(life, OLD)
    life.read(_notice(IS, 2))
    life.at("2026-12-28T11:00")
    mine = life.container.student_repo.get_by_id((me(life.client) or {})["id"])
    _save_as(life, "guest", "n1", PickedDeadline("신청", WAS))
    guest = life.container.student_repo.get_by_id("guest")
    life.container.auth_service._merge_guest(mine, guest)
    assert _told(life, "2026-12-29") == ["마감이 1.9에서 1.7로 바뀌었어요"]


def test_the_mark_stays_until_the_last_second_of_the_day(life: _Life) -> None:
    """날만 적힌 마감은 23시 59분 59초에 끝난다. 바뀐 지 30일이 지났어도 그렇다."""
    _start(life, _notice("2027-03-20"))
    life.read(_notice("2027-03-10", 2))
    life.at("2026-12-28T11:00")
    life.at("2027-03-10T23:59:30")
    assert life.changes.moved().has("n1", "신청", "2027-03-10")
    life.at("2027-03-11T00:00:00")
    assert not life.changes.moved().has("n1", "신청", "2027-03-10")


def test_a_deadline_that_only_got_a_fuller_name_is_the_same_one(life: _Life) -> None:
    paper = due("서류 제출", "2027-01-20", kind="document", quote="서류는 1월 20일까지")
    moved = due("서류 제출", "2027-01-25", kind="document", quote="서류는 1월 25일까지")
    before = [due("신청", "2027-01-09"), paper]
    after = [due("공과대·경영대 2~4학년 신청(학과 사무실 방문)", "2027-01-09"), moved]
    olds, news = ({(d.label, d.kind.value): d.ends_at for d in one} for one in (before, after))
    assert _by_new_names(olds, news).keys() == news.keys()
    twice = {**news, ("다른 신청", "apply"): "2027-01-09"}
    assert _by_new_names(olds, twice) == olds  # 어느 것인지 모르면 잇지 않는다


@pytest.mark.parametrize(
    ("more", "is_whole"),
    [
        ({"attachment_states": {"a": "read", "b": "pictures"}}, True),
        ({"attachment_states": {"a": "read", "b": "skipped"}}, False),  # 셋을 넘어 열지 않았다
        ({"attachment_states": {"a": "partly"}}, False),
        ({}, False),  # 앞 판의 자료에는 상태가 없다
        ({"attachment_states": {"a": "read"}, "reader": READER_EDITION - 1}, False),
    ],
)
def test_only_a_whole_reading_counts_as_what_was_written(life: _Life, more, is_whole) -> None:
    file = NoticeAttachment("a", "a.txt", "txt", "https://www.kw.ac.kr/a", "https://www.kw.ac.kr/")
    notice = _notice("2027-01-09", attachments=(file,))
    kept = {"attachment_texts": [["a.txt", "글"]], "full_attachments_complete": True}
    life.container.notice_repo.save_cached_analysis(
        notice.content_hash, "llm", {**kept, "reader": READER_EDITION, **more}
    )
    found = life.container.deadline_changes._files_of(notice)
    assert found == ("글" if is_whole else None)


def _pause(life: _Life, paused: bool) -> None:
    life.container.pauses.press(Switch.ALERTS, paused, "시험")


def _registered_day(life: _Life) -> str:
    [mine] = life.client.get("/api/v1/bookmarks").json()["items"]
    return mine["deadlines"][0]["ends_at"]


def test_the_day_moves_while_alerts_are_stopped_and_only_the_last_is_told(life: _Life) -> None:
    _start(life, OLD)
    _pause(life, True)
    life.read(_notice("2027-01-07T18:00", 2))
    life.at("2026-12-28T11:00")
    assert _told(life, "2026-12-29") == [] and _registered_day(life) == "2027-01-07T18:00"
    life.read(_notice("2027-01-05T18:00", 3))
    life.at("2026-12-29T11:00")
    assert _told(life, "2026-12-30") == [] and _registered_day(life) == "2027-01-05T18:00"
    _pause(life, False)
    assert _told(life, "2026-12-31", "2027-01-01") == ["마감이 1.9에서 1.5로 바뀌었어요"]


def test_a_day_that_passed_while_alerts_were_stopped_is_not_told(life: _Life) -> None:
    _start(life, OLD)
    _pause(life, True)
    life.read(_notice("2026-12-30T18:00", 2))
    life.at("2026-12-28T11:00")
    assert _told(life, "2026-12-29", "2026-12-30") == []
    _pause(life, False)
    assert _told(life, "2026-12-31", "2027-01-01") == []
