"""마감의 번호. 다시 읽어 이름과 때가 달라져도 등록은 제 날을 따라가고, 남의 날로 가지 않는다."""

from __future__ import annotations

import json
import random
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import renumber
from app.adapters.db import repositories
from app.adapters.db.repositories import SqliteNoticeRepository
from app.adapters.db.transfer import export_rows, import_rows
from app.domain.deadline_compare import Why, compare
from app.domain.deadline_ledger import Ledger, carry_ids
from app.domain.notice import DeadlineSpec, Notice
from app.domain.student import PickedDeadline
from tests.support.mixed import mixed_reading
from tests.support.notices import due, read_notice, store
from tests.support.people import join, register
from tests.support.push import FakeSender, device_body, remind_at
from tests.support.term import mark, view

pytestmark = pytest.mark.today("2026-12-28")

NOW = datetime(2026, 12, 28, 15)
DONE = "2026-12-25T00:00:00+00:00"
END, LATER = "2027-01-20T18:00", "2027-01-25T18:00"


class _Read:
    """공지 하나를 여러 번 읽는다. 읽을 때마다 번호를 물려준다."""

    def __init__(self, *first: DeadlineSpec) -> None:
        self.ledger = Ledger()
        self.days: tuple[DeadlineSpec, ...] = ()
        self.again(*first)

    def again(self, *days: DeadlineSpec, same_text: bool = True) -> _Read:
        self.days, self.ledger = carry_ids(self.ledger, days, same_text=same_text)
        return self

    def notice(self) -> Notice:
        return replace(read_notice("n", "모집 안내", *self.days), ledger=self.ledger)

    def pick(self, label: str, ends_at: str, done_at: str = "") -> PickedDeadline:
        found = self.notice().numbered(PickedDeadline(label, ends_at, done_at))
        assert found.deadline_id
        return found

    def shows(self, *picks: PickedDeadline) -> list[tuple[str, str]]:
        found = self.notice().deadlines_of(picks, NOW)
        return [(d.label, d.ends_at) for _, d in found if d]

    @property
    def fates(self) -> set[str]:
        return {how for _, _, how in self.ledger.links}


# ── 하나씩 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("same_text", [True, False])
def test_the_number_follows_a_new_name_and_a_new_day(same_text: bool) -> None:
    read = _Read(due("신청", END), due("발표", "2027-02-01", kind="result"))
    pick = read.pick("신청", END)
    read.again(due("참가 신청 마감", END), same_text=same_text)
    assert read.shows(pick) == [("참가 신청 마감", END)]
    read.again(due("참가 신청 마감", LATER), same_text=same_text)
    assert read.shows(pick) == [("참가 신청 마감", LATER)]
    assert "moved" in read.fates


@pytest.mark.parametrize("others", [(), (due("작품 제출", LATER, kind="document"),)])
def test_a_correction_of_name_and_kind_keeps_the_number(others: Sequence[DeadlineSpec]) -> None:
    """원문은 그대로인데 운영자의 고침이 `신청`을 `서류 보완`으로 바꿨다가, 고침을 지웠다."""
    read = _Read(due("신청", END), *others)
    left, done = read.pick("신청", END), read.pick("신청", END, DONE)
    for name, kind in (("서류 보완", "apply"), ("서류 보완", "document"), ("신청", "apply")):
        read.again(due(name, END, kind=kind), *others)
        assert read.shows(left) == read.shows(done) == [(name, END)]
        [(kept, _)] = read.notice().deadlines_of([done], NOW)
        assert kept.done_at == DONE
    assert len(read.ledger.known) == 1 + len(others)


def test_the_same_name_wins_over_the_same_hour() -> None:
    """`서류 보완`의 날을 `신청`의 날로 읽었던 것이다. 학생이 고른 일은 `신청`이다.

    때를 따라가면 진짜 신청 마감을 모르고, 신청을 끝냈다고 적은 것이 서류를 끝낸 것이 된다.
    """
    read = _Read(due("신청", END))
    pick = read.pick("신청", END)
    read.again(due("서류 보완", END, kind="document"), due("신청", LATER))
    assert read.shows(pick) == [("신청", LATER)]


def test_papers_that_vanished_do_not_become_the_application_of_the_same_hour() -> None:
    """같은 때에 끝나는 신청과 서류가 따로 있었다. 끝낸 서류가 신청을 끝낸 것으로 만들지 않는다."""
    read = _Read(due("신청", END), due("서류 제출", END, kind="document"))
    apply, papers = read.pick("신청", END), read.pick("서류 제출", END, DONE)
    read.again(due("신청", END))
    assert read.shows(apply, papers) == [("신청", END), ("서류 제출", END)]
    read.again(due("참가 신청", END))
    assert read.shows(apply, papers) == [("참가 신청", END), ("서류 제출", END)]


def test_the_second_round_does_not_inherit_the_first() -> None:
    """1차 글을 2차로 고쳐 썼다. 번호를 물려주면 1차를 끝낸 학생이 2차도 끝낸 것이 된다.

    검토는 `누구의 날`이 다를 때만 거부하자고 했다. 차수가 양쪽에 적혀 있으면 이것도 거부한다.
    """
    read = _Read(due("1차 신청", END))
    done = read.pick("1차 신청", END, DONE)
    read.again(due("2차 신청", LATER), same_text=False)
    assert read.shows(done) == [("1차 신청", END)]
    second = read.pick("2차 신청", LATER)
    assert second.deadline_id != done.deadline_id
    # 한쪽에만 적혔으면 같은 마감일 수 있다
    read = _Read(due("1차 신청", END))
    pick = read.pick("1차 신청", END)
    assert read.again(due("신청", END)).shows(pick) == [("신청", END)]


COLLEGES = "공과대학, 경영대학"
BOTH = due("2~4학년(공과·경영) 신청", END, quote=COLLEGES)
ONE = due("2~4학년(공과) 신청", END, quote="공과대학")
TWO = due("2~4학년(경영) 신청", LATER, quote="경영대학")


def test_a_split_day_is_not_guessed() -> None:
    read = _Read(BOTH)
    pick = read.pick(BOTH.label, END)
    read.again(ONE, TWO)
    assert "split" in read.fates
    [lost] = [k for k in read.ledger.known if k.lost]
    assert set(lost.became) == {d.id for d in read.days}
    assert read.shows(pick) == [(BOTH.label, END)]
    assert read.again(BOTH).shows(pick) == [(BOTH.label, END)]
    assert read.days[0].id == lost.id


def test_two_days_joined_into_one_are_followed() -> None:
    other = replace(TWO, ends_at=END)
    read = _Read(ONE, other)
    mine, theirs = read.pick(ONE.label, END), read.pick(other.label, END)
    read.again(BOTH)
    assert "merged" in read.fates
    assert read.shows(mine) == read.shows(theirs) == [(BOTH.label, END)]
    # 하나만 끝냈으면 합쳐져도 하지 않은 일이 끝난 것이 되지 않는다
    done = replace(mine, done_at=DONE)
    assert sorted(read.shows(done, theirs)) == sorted([(BOTH.label, END), (other.label, END)])


def test_a_deadline_missed_once_gets_its_number_back() -> None:
    papers = due("서류 제출", LATER, kind="document")
    read = _Read(due("신청", END), papers)
    pick, was = read.pick("신청", END), [d.id for d in read.days]
    read.again(papers)
    assert read.shows(pick) == [("신청", END)]
    assert "kept" in read.fates and "gone" not in read.fates
    read.again(papers, due("신청", END))
    assert sorted(d.id for d in read.days) == sorted(was)


def test_the_last_known_day_stays_not_the_first() -> None:
    """옮겨 간 뒤에 한 번 빠졌으면, 고를 때의 날이 아니라 마지막에 읽힌 날이 남는다."""
    papers = due("서류 제출", "2027-02-10", kind="document")
    read = _Read(due("신청", END), papers)
    pick = read.pick("신청", END)
    read.again(due("신청", LATER), papers).again(papers)
    assert read.shows(pick) == [("신청", LATER)]


def test_a_day_that_could_not_be_read_does_not_erase_the_known_one() -> None:
    read = _Read(due("신청", END))
    pick = read.pick("신청", END)
    assert read.again(due("신청", "2027-02-30")).shows(pick) == [("신청", END)]


def test_other_people_never_get_the_number() -> None:
    """이름도 때도 같은데 이번에는 다른 단과대학의 날이다. 이름만 보던 때에는 알 수 없었다."""
    mine = due("2~4학년 신청", END, quote="공과대학")
    other = due("2~4학년 신청", LATER, quote="경영대학")
    read = _Read(mine, other)
    pick = read.pick("2~4학년 신청", END)
    read.again(replace(mine, ends_at=LATER), replace(other, ends_at=END))
    assert read.shows(pick) == [("2~4학년 신청", LATER)]


# ── 마구 섞어도 늘 참이어야 하는 것 ──────────────────────────────────────


@pytest.mark.parametrize("seed", range(40))
def test_no_chain_of_readings_breaks_the_numbers(seed: int) -> None:
    rng = random.Random(seed)
    for _ in range(12):
        days = mixed_reading(rng)
        read = _Read(*(d.spec for d in days))
        mine = rng.sample(days, 3)
        picks = [read.pick(m.spec.label, m.spec.ends_at, rng.choice(["", DONE])) for m in mine]
        shown = [(m.spec.label, m.spec.ends_at) for m in mine]
        for _ in range(6):
            now = mixed_reading(rng)
            if rng.random() < 0.3:
                # 하나를 빠뜨렸다. 갈린 날이 하나만 남으면 갈렸는지 알 길이 없어 함께 뺀다
                grade = rng.choice(now).grades
                same = [d for d in now if d.grades == grade]
                gone = same if len(same) < 3 else same[:1]
                now = [d for d in now if d not in gone]
            read.again(*(d.spec for d in now), same_text=rng.random() < 0.5)
            found = read.notice().deadlines_of(picks, NOW)
            assert [p for p, _ in found] == picks  # 등록도 끝낸 표시도 그대로다
            seen: dict[tuple[str, str], str] = {}
            for i, (one, (pick, at)) in enumerate(zip(mine, found, strict=True)):
                assert at is not None, pick
                was, shown[i] = shown[i], (at.label, at.ends_at)
                if at.id and was != shown[i]:  # 이름과 때가 그대로면 달라졌는지 알 길이 없다
                    truth = next(d for d in now if d.spec.label == at.label and d.spec == at)
                    assert one.colleges <= truth.colleges and one.grades == truth.grades
                    # 끝낸 것과 끝내지 않은 것이 한 날이 되지 않는다
                    assert seen.setdefault((at.label, at.ends_at), pick.done_at) == pick.done_at
            # 같은 것을 다시 읽으면 차례가 달라도 번호가 그대로다
            ids = {(d.label, d.ends_at, d.who): d.id for d in read.days}
            again = [d.spec for d in now]
            rng.shuffle(again)
            read.again(*again)
            assert {(d.label, d.ends_at, d.who): d.id for d in read.days} == ids
            assert len(set(ids.values())) == len(ids)


# ── 저장한 뒤 ────────────────────────────────────────────────────────


@pytest.fixture
def settings() -> dict[str, str]:
    return {"FOLLOW_DEADLINE_IDS": "true"}


@pytest.fixture
def client(term_client: TestClient) -> TestClient:
    return term_client


FIRST = due("신청", END)
PAPERS = due("작품 제출", LATER, kind="document")


def _contest(*days: DeadlineSpec, text: str = "a", **more: Any) -> Notice:
    return read_notice("c1", "캠퍼스 사진 공모전", *days, content_hash=text, **more)


def _reread(client: TestClient, *days: DeadlineSpec, **more: Any) -> None:
    repo = client.app.state.container.notice_repo  # type: ignore[attr-defined]
    repo.upsert_many([_contest(*days, **more)], may_erase=True)


def _saved(client: TestClient) -> list[tuple[str, str, bool]]:
    [item] = client.get("/api/v1/bookmarks").json()["items"]
    return [(d["label"], d["ends_at"], bool(d["done_at"])) for d in item["deadlines"]]


def _rows(client: TestClient, sql: str) -> list[dict[str, Any]]:
    with client.app.state.container.db.connection() as conn:  # type: ignore[attr-defined]
        return [dict(r) for r in conn.execute(sql).fetchall()]


def _change(client: TestClient, sql: str) -> None:
    with client.app.state.container.db.connection() as conn:  # type: ignore[attr-defined]
        conn.execute(sql)


def _registered(client: TestClient, *days: DeadlineSpec) -> None:
    join(client)
    store(client, notice := _contest(*days))
    register(client, notice, *(d.label for d in days))


def test_registering_keeps_the_number_and_the_old_columns(client: TestClient) -> None:
    """앞 판의 코드가 읽는 칸은 그대로다. 번호는 새 칸에만 있다."""
    _registered(client, FIRST, PAPERS)
    _reread(client, due("참가 신청", END), PAPERS)
    assert _saved(client)[0] == ("참가 신청", END, False)
    [row] = _rows(client, "SELECT * FROM bookmarks")
    assert (row["selected_deadline_label"], row["selected_ends_at"]) == ("신청", END)
    assert json.loads(row["more_json"]) == [["작품 제출", LATER]]
    ids = json.loads(row["pick_ids_json"])
    assert len(ids) == 2 and all(i.startswith("c1:") for i in ids.values())


def test_a_finished_mark_stays_on_its_deadline_through_readings(client: TestClient) -> None:
    """둘째 마감의 끝낸 표시는 `term_steps`에 이름과 때로 적혀 있다. 이름이 바뀌어도 이어진다."""
    _registered(client, FIRST, PAPERS)
    assert mark(client, "notice:c1", "작품 제출").status_code == 200
    _reread(client, FIRST, due("최종 작품 제출", LATER, kind="document"))
    assert _saved(client) == [("신청", END, False), ("최종 작품 제출", LATER, True)]
    _reread(client, FIRST)
    assert _saved(client) == [("신청", END, False), ("최종 작품 제출", LATER, True)]


def test_the_old_version_can_come_and_go(client: TestClient) -> None:
    """앞 판으로 되돌린 사이에 다시 읽고 등록을 바꿨다. 앞 판은 번호를 모르고 지운다."""
    _registered(client, FIRST, PAPERS)
    old = json.dumps([{"label": "참가 신청", "kind": "apply", "ends_at": END}])
    with client.app.state.container.db.connection() as conn:  # type: ignore[attr-defined]
        conn.execute("UPDATE notices SET deadlines_json=? WHERE id='c1'", (old,))
        conn.execute("UPDATE bookmarks SET selected_deadline_label='참가 신청', more_json='[]'")
    assert _saved(client) == [("참가 신청", END, False)]
    container = client.app.state.container  # type: ignore[attr-defined]
    assert container.notice_repo.number_deadlines() == 1
    assert container.schedule_service.number_saved() == (1, 0)
    assert container.schedule_service.number_saved() == (0, 0)
    _reread(client, due("사진 공모 접수", END))
    assert _saved(client) == [("사진 공모 접수", END, False)]


def test_only_a_match_that_looks_the_same_is_numbered(client: TestClient) -> None:
    """번호가 생기기 전의 등록이다. 짐작으로 이어진 것은 번호로 굳히지 않는다."""
    _registered(client, FIRST)
    _change(client, "UPDATE bookmarks SET pick_ids_json='{}', selected_deadline_label='옛 이름'")
    container = client.app.state.container  # type: ignore[attr-defined]
    assert container.schedule_service.number_saved() == (1, 0)  # 때가 같다
    _change(
        client,
        "UPDATE bookmarks SET pick_ids_json='{}', selected_deadline_label='면담 예약', "
        "selected_ends_at='2027-01-02T10:00'",
    )
    before = _saved(client)
    assert container.schedule_service.number_saved() == (0, 1)
    assert _saved(client) == before


def test_a_notice_made_again_does_not_lend_an_old_number(client: TestClient) -> None:
    """광고로 가렸다가 지운 글이 새로 생겼다. 남은 등록이 다른 마감을 가리키지 않는다."""
    _registered(client, FIRST, PAPERS)
    _reread(client, analysis_source="spam")
    [row] = _rows(client, "SELECT deadlines_json, deadline_ids_json FROM notices")
    assert row["deadlines_json"] == "[]" and json.loads(row["deadline_ids_json"]) == {}
    client.app.state.container.notice_repo.forget("c1")  # type: ignore[attr-defined]
    _reread(client, due("설명회 신청", "2027-01-05T18:00"), FIRST, PAPERS)
    assert _saved(client) == [("신청", END, False), ("작품 제출", LATER, False)]


def test_moving_to_another_server_brings_the_numbers(client: TestClient, db: Any) -> None:
    _registered(client, FIRST, PAPERS)
    _reread(client, FIRST)
    here = client.app.state.container  # type: ignore[attr-defined]
    import_rows(db, export_rows(here.db))
    there, mine = (r.get_by_id("c1") for r in (SqliteNoticeRepository(db), here.notice_repo))
    assert [d.id for d in there.deadlines] == [d.id for d in mine.deadlines] != [""]
    assert there.ledger == mine.ledger


def test_hiding_phone_numbers_keeps_the_numbers(client: TestClient) -> None:
    _registered(client, FIRST, PAPERS)
    before = _rows(client, "SELECT deadlines_json, deadline_ids_json FROM notices")
    repo = client.app.state.container.notice_repo  # type: ignore[attr-defined]
    repo.sanitize_stored_notices()
    assert _rows(client, "SELECT deadlines_json, deadline_ids_json FROM notices") == before
    for column in ("deadlines_json", "deadline_ids_json"):
        _change(client, f"UPDATE notices SET {column}=replace({column}, '신청', '010-1234-5678')")
    repo.sanitize_stored_notices()
    [row] = _rows(client, "SELECT deadlines_json, deadline_ids_json FROM notices")
    assert "1234" not in row["deadlines_json"] + row["deadline_ids_json"]
    assert [d.id for d in repo.get_by_id("c1").deadlines] == [
        d["id"] for d in json.loads(before[0]["deadlines_json"])
    ]


def test_the_reading_before_is_kept_with_what_became_of_it(client: TestClient) -> None:
    """틀리게 물려줬을 때 되짚을 것이 남는다. 그대로인 다시 읽기는 그것을 덮지 않는다."""
    _registered(client, FIRST, PAPERS)
    new = due("참가 신청", END)
    for _ in range(2):
        _reread(client, new, PAPERS, text="b")
        [row] = _rows(client, "SELECT deadline_ids_json AS j FROM notices")
        kept = json.loads(row["j"])
        assert [d["label"] for d in kept["last"]] == ["신청", "작품 제출"]
        assert sorted(how for *_, how in kept["links"]) == ["renamed", "same"]
        assert kept["text"] == "b"


def test_a_copy_on_another_board_keeps_the_first_notice_number(client: TestClient) -> None:
    """고른 글이 아닌 사본이 앞에 서면 이름과 때로 찾는다. 사본끼리 번호를 맞추지 않는다."""
    _registered(client, FIRST)
    [row] = _rows(client, "SELECT pick_ids_json AS j FROM bookmarks")
    copy = replace(_contest(due("접수", LATER), due("신청", END)), id="z9")
    container = client.app.state.container  # type: ignore[attr-defined]
    container.notice_repo.upsert_many([copy])
    [saved] = container.bookmark_repo.list_for_student(
        _rows(client, "SELECT id FROM students")[0]["id"]
    )
    shown = container.notice_repo.get_by_id("z9").registered_deadlines(saved, NOW)
    assert [(d.label, d.ends_at) for d, _ in shown] == [("신청", END)]
    assert json.loads(row["j"]) == {
        json.dumps(["신청", END], ensure_ascii=False): next(iter(json.loads(row["j"]).values()))
    }


def test_the_calendar_keeps_its_own_ids(client: TestClient) -> None:
    """구독한 달력의 UID는 공지와 날이다. 번호로 바꾸면 같은 일정이 둘이 된다."""
    _registered(client, FIRST)
    before = client.get("/api/v1/calendar.ics").text
    assert "UID:c1-20270120@bimadi.kr" in before
    _reread(client, due("참가 신청", END))
    after = client.get("/api/v1/calendar.ics").text
    assert before.count("UID:c1-") == after.count("UID:c1-20270120@bimadi.kr") == 1


def test_undoing_with_the_name_seen_before_the_reading(client: TestClient) -> None:
    """다시 읽히기 전에 열어 둔 화면이나 되돌리기는 옛 이름을 보낸다. 똑같은 옛 이름이면 안다."""
    _registered(client, FIRST, PAPERS)
    _reread(client, due("사진 공모 접수", "2027-01-22T18:00"), PAPERS)
    gone = client.delete("/api/v1/bookmarks/c1").json()["bookmark"]["deadlines"]
    assert [d["label"] for d in gone] == ["신청", "작품 제출"]
    sent = {"notice_id": "c1", "deadlines": gone}
    assert client.post("/api/v1/bookmarks", json=sent).status_code == 200
    _reread(client, due("사진 공모 접수", "2027-01-22T18:00"), PAPERS)
    assert {x[0] for x in _saved(client)} <= {"신청", "사진 공모 접수", "작품 제출"}
    assert len(_saved(client)) == 2


def test_a_kept_deadline_is_told_once_on_its_last_known_day(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    """보낸 기록은 공지와 끝나는 날로 남는다. 번호가 생겨도 두 번 가지 않고, 빠져도 간다."""
    _registered(client, FIRST, due("작품 제출", "2027-02-10", kind="document"))
    client.put("/api/v1/push/subscription", json=device_body())
    sender.sent.clear()
    papers = due("작품 제출", "2027-02-10", kind="document")
    _reread(client, due("신청", LATER), papers)
    _reread(client, papers)
    told = {}
    for day in range(16, 27):
        for days in ((papers,), (due("참가 신청", LATER), papers), (papers,)):
            _reread(client, *days)
            told[day] = told.get(day, 0) + remind_at(client, monkeypatch, f"2027-01-{day}T09:30")
    assert {day for day, n in told.items() if n} == {22, 24}
    assert sum(told.values()) == 2


def test_tasks_and_cards_agree(client: TestClient) -> None:
    """목록의 카드와 할 일이 같은 날을 보인다. 카드는 장부를 줄여서 읽는다."""
    _registered(client, FIRST, PAPERS)
    for days in ((due("참가 신청", LATER), PAPERS), (PAPERS,)):
        _reread(client, *days)
        [card] = [n for n in client.get("/api/v1/notices").json()["items"] if n["id"] == "c1"]
        first = min(_saved(client), key=lambda x: x[1])
        assert card["primary_deadline"]["ends_at"] == first[1]
        [task] = [t for t in view(client)["now"] if t["key"] == "notice:c1"]
        assert len(task["steps"]) == 2


def test_a_deadline_now_read_as_an_event_stays_a_task(client: TestClient) -> None:
    """다시 읽어 갈래만 행사가 되었다. 신청 마감으로 등록한 날이 할 일에서 빠지지 않는다."""
    _registered(client, FIRST, PAPERS)
    _reread(client, replace(FIRST, kind=due("", "", kind="event").kind), PAPERS)
    [task] = [t for t in view(client)["now"] if t["key"] == "notice:c1"]
    assert len(task["steps"]) == 2
    [row] = _rows(client, "SELECT deadlines_json AS j FROM notices")
    assert [d["kind"] for d in json.loads(row["j"])] == ["event", "document"]


def test_numbers_do_not_leave_the_server(client: TestClient) -> None:
    _registered(client, FIRST)
    [row] = _rows(client, "SELECT pick_ids_json AS j FROM bookmarks")
    [found] = json.loads(row["j"]).values()
    number = found.split(":")[1]
    for path in ("notices/c1", "bookmarks", "term", "notices", "calendar"):
        assert number not in client.get(f"/api/v1/{path}").text


def test_a_notice_whose_deadlines_were_erased_keeps_what_was_registered(client: TestClient) -> None:
    """다시 읽었더니 마감이 하나도 없다. 등록한 날은 말없이 빠지지 않는다."""
    _registered(client, FIRST, PAPERS)
    _reread(client)
    assert _saved(client) == [("신청", END, False), ("작품 제출", LATER, False)]
    assert [t["key"] for t in view(client)["now"] if t["is_mine"]] == ["notice:c1"]


class TestSwitchedOff:
    """꺼 둔 동안에는 번호를 적기만 한다. 화면과 알림은 이름과 때로 찾던 것과 똑같다."""

    @pytest.fixture
    def settings(self) -> dict[str, str]:
        return {}

    def test_numbers_are_written_but_not_followed(self, client: TestClient) -> None:
        _registered(client, FIRST, PAPERS)
        [row] = _rows(client, "SELECT pick_ids_json FROM bookmarks")
        assert len(json.loads(row["pick_ids_json"])) == 2
        _reread(client)
        assert _saved(client) == []
        repo = client.app.state.container.notice_repo  # type: ignore[attr-defined]
        assert {k.label for k in repo.get_by_id("c1").ledger.known if k.lost} == {
            "신청",
            "작품 제출",
        }

    def test_a_lost_deadline_is_not_told(
        self, client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _registered(client, FIRST, PAPERS)
        assert client.put("/api/v1/push/subscription", json=device_body()).status_code == 200
        _reread(client)
        sender.sent.clear()
        assert remind_at(client, monkeypatch, "2027-01-19T09:30") == 0
        client.app.state.container.notice_repo._follows_ids = True  # type: ignore[attr-defined]
        assert remind_at(client, monkeypatch, "2027-01-19T10:30") == 1


# ── 켜기 전에 날마다 견주기 ──────────────────────────────────────────────


class TestCompare:
    """꺼 둔 동안 하루 한 번 두 길을 견준다."""

    @pytest.fixture
    def settings(self) -> dict[str, str]:
        return {"ADMIN_TOKEN": "t" * 40}

    def _look(self, client: TestClient, moment: str) -> dict[str, Any]:
        """그날 아침에 견준 뒤 관리자가 보는 것."""
        service = client.app.state.container.deadline_compare  # type: ignore[attr-defined]
        service._now = lambda: datetime.fromisoformat(moment)
        service.step()
        answer = client.get("/api/v1/admin/deadline-ids", headers={"X-Admin-Token": "t" * 40})
        return answer.json()

    def test_nothing_differs_until_a_reading_changes(self, client: TestClient) -> None:
        _registered(client, FIRST, PAPERS)
        [day] = self._look(client, "2026-12-28T08:10")["days"]
        assert (day["registered"], day["different"], day["without_number"]) == (2, 0, 0)
        assert day["handed_down"] is None  # 첫날은 앞날이 없다
        _reread(client, due("참가 신청", END))
        [today, _] = self._look(client, "2026-12-29T08:10")["days"]
        assert (today["registered"], today["different"], today["unknown"]) == (2, 1, 0)
        assert today["reasons"] == [
            {"why": "사라진 마감을 남김", "count": 1, "notices": ["c1"]},
        ]
        assert today["handed_down"] == {"renamed": 1, "kept": 1}

    def test_it_looks_once_a_day_before_the_reminders(self, client: TestClient) -> None:
        _registered(client, FIRST)
        assert self._look(client, "2026-12-28T07:59")["days"] == []
        for moment in ("2026-12-28T08:00", "2026-12-28T20:00", "2026-12-29T08:00"):
            days = self._look(client, moment)["days"]
        assert [d["day"] for d in days] == ["2026-12-29", "2026-12-28"]
        assert [d["day"] for d in self._look(client, "2027-02-10T08:00")["days"]] == ["2027-02-10"]

    def test_a_reminder_that_would_change_is_counted(self, client: TestClient) -> None:
        """사라진 마감의 하루 전이다. 지금 길은 알리지 않고, 번호로 찾으면 알린다."""
        _registered(client, FIRST, PAPERS)
        _reread(client, PAPERS)
        [day] = self._look(client, "2027-01-19T08:10")["days"]
        assert (day["told"], day["told_differently"]) == (0, 1)

    def test_no_student_is_written_down(self, client: TestClient) -> None:
        _registered(client, FIRST, PAPERS)
        _reread(client, PAPERS)
        self._look(client, "2026-12-28T08:10")
        me = client.get("/api/v1/me").json()["student"]
        [row] = _rows(client, "SELECT body_json FROM ops_state WHERE name='deadline_compare'")
        assert me["id"] not in row["body_json"] and "student" not in row["body_json"]
        assert client.get("/api/v1/admin/deadline-ids").status_code == 401

    def test_switched_on_there_is_nothing_to_compare(self, client: TestClient) -> None:
        _registered(client, FIRST)
        client.app.state.container.deadline_compare._is_switched_on = True  # type: ignore[attr-defined]
        assert self._look(client, "2026-12-28T08:10") == {"is_switched_on": True, "days": []}


def test_every_reason_has_its_case() -> None:
    """까닭마다 그것이 나오는 다시 읽기가 있다. 짝을 잘못 지으면 `까닭 모름`이다."""
    colleges = ("공과대학, 경영대학", "자연과학대학, 정책법학대학")
    named = [
        due(f"2~4학년({c}) 신청", at, quote=c) for c, at in zip(colleges, (END, LATER), strict=True)
    ]
    plain = [
        due("2~4학년 신청", END, quote=colleges[0]),
        due("2~4학년  신청", LATER, quote=colleges[1]),
    ]
    cases = {
        Why.KEPT: ([FIRST, PAPERS], 1, []),
        Why.NOT_ANOTHER_DAY: (
            [FIRST, due("예비 신청", "2027-01-10")],
            1,
            [due("추가 모집", LATER)],
        ),
        Why.NOT_ANOTHER_NAME: ([FIRST, due("면담 예약", END)], 1, [FIRST, due("신청", LATER)]),
        Why.KNOWS_WHO: (plain, 0, named),
        Why.SAME_NAME: (
            [FIRST],
            0,
            [due("신청", "2027-01-15"), due("서류 보완", END, kind="document")],
        ),
    }
    for why, (was, at, now) in cases.items():
        read = _Read(*was)
        pick = read.pick(was[at].label, was[at].ends_at)
        read.again(*now, same_text=False)
        [one] = compare(read.notice(), [pick], NOW)
        assert one.why is why, (why, one)
    # 이름 끝만 달라지고 때가 밀렸다. 옛길은 그때 끝나는 다른 서류에 붙는다
    exempt = due("면제서류 제출", END, kind="document")
    read = _Read(exempt, due("졸업불가 확인서 제출", END, kind="document"))
    pick = read.pick("졸업불가 확인서 제출", END)
    read.again(exempt, due("졸업불가 확인서 제출 기간", LATER, kind="document"))
    [one] = compare(read.notice(), [pick], NOW)
    assert one.why is Why.SAME_NAME
    read = _Read(FIRST, PAPERS)
    pick = read.pick("신청", END)
    wrong = read.pick("작품 제출", LATER)
    [one] = compare(read.notice(), [replace(pick, deadline_id=wrong.deadline_id)], NOW)
    assert one.why is Why.UNKNOWN


def test_a_wrong_number_is_never_excused() -> None:
    """번호를 일부러 뒤섞는다. 남의 날을 가리키면 언제나 `까닭 모름`이다."""
    wrong = 0
    for seed in range(300):
        rng = random.Random(seed)
        was, now = mixed_reading(rng), mixed_reading(rng)
        read = _Read(*(d.spec for d in was))
        picks = [read.pick(d.spec.label, d.spec.ends_at) for d in was]
        numbers = [p.deadline_id for p in picks]
        rng.shuffle(numbers)
        read.again(*(d.spec for d in now), same_text=False)
        mixed = [replace(p, deadline_id=n) for p, n in zip(picks, numbers, strict=True)]
        for pick, mine, one in zip(picks, mixed, compare(read.notice(), mixed, NOW), strict=True):
            if pick.deadline_id != mine.deadline_id and one.why:
                wrong += 1
                assert one.why is Why.UNKNOWN, (seed, mine)
    assert wrong > 100


# ── 틀리게 물려준 번호를 다시 물려주기 ──────────────────────────────────────


def _renumber(client: TestClient, *more: str) -> int:
    return renumber.main(["c1", *more])


def _numbers(client: TestClient) -> dict[str, str]:
    repo = client.app.state.container.notice_repo  # type: ignore[attr-defined]
    return {d.label: d.id for d in repo.get_by_id("c1").deadlines}


def test_a_wrong_pair_is_undone_by_hand(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    """이름과 날이 함께 달라져 `본선`이 `예선`의 번호를 받았다고 하자. 그 공지만 바로잡는다."""
    _registered(client, FIRST, PAPERS)
    was = _numbers(client)
    first, second = due("예선", "2027-02-01"), due("본선", "2027-02-10")
    _reread(client, first, second, text="b")
    assert _renumber(client) == 0  # 보기만 하면 아무것도 바뀌지 않는다
    before = _numbers(client)
    assert before != was and "앞 판" in capsys.readouterr().out
    assert _renumber(client, "--pair", f"{was['신청']}=2") == 0
    assert _numbers(client) == before
    assert _renumber(client, "--pair", f"{was['신청']}=2", "--write") == 0
    assert _numbers(client)["본선"] == was["신청"]
    assert ("본선", "2027-02-10", False) in _saved(client)


def test_undoing_twice_and_unknown_numbers(client: TestClient) -> None:
    _registered(client, FIRST, PAPERS)
    was = _numbers(client)
    _reread(client, due("참가 신청", END), PAPERS)
    pair = ("--pair", f"{was['신청']}=0", "--write")
    assert _renumber(client, *pair) == 0
    once = _numbers(client)
    assert once["참가 신청"] != was["신청"] and once["작품 제출"] == was["작품 제출"]
    assert ("신청", END, False) in _saved(client)
    assert _renumber(client, "--pair", f"{was['신청']}=1", "--write") == 0
    assert _numbers(client)["참가 신청"] == was["신청"]
    assert _renumber(client, "--pair", "없는것=1") == 1
    assert _renumber(client, "--pair", f"{was['신청']}=9") == 1
    assert renumber.main(["없는공지"]) == 1


def test_who_registered_on_the_wrong_pair_goes_back_to_the_name(client: TestClient) -> None:
    """틀리게 물려준 뒤에 그 마감을 보고 고른 학생은, 바로잡아도 고른 마감에 남는다."""
    join(client)
    store(client, _contest(FIRST, PAPERS))
    was = _numbers(client)
    _reread(client, renamed := due("참가 신청", END), PAPERS)
    register(client, _contest(renamed, PAPERS), "참가 신청")
    assert _renumber(client, "--pair", f"{was['신청']}=0", "--write") == 0
    assert _saved(client) == [("참가 신청", END, False)]


# ── 번호를 뒤에서 붙이기 ──────────────────────────────────────────────


def _without_numbers(client: TestClient) -> None:
    _change(client, "UPDATE notices SET deadline_ids_json='{}'")
    _change(client, "UPDATE notices SET deadlines_json=json_remove(deadlines_json, '$[0].id')")
    _change(client, "UPDATE bookmarks SET pick_ids_json='{}'")


def test_numbers_are_put_on_little_by_little_without_a_new_edition(client: TestClient) -> None:
    """조금씩 붙이고 사이마다 쉰다. 보이는 것은 그대로라 목록을 다시 만들게 하지 않는다."""
    _registered(client, FIRST, PAPERS)
    store(client, *(read_notice(f"m{n}", f"모집 {n}", FIRST) for n in range(45)))
    _without_numbers(client)
    container = client.app.state.container  # type: ignore[attr-defined]
    service, rests, before = container.deadline_compare, [], container.notice_repo.revision()
    service._rest = rests.append
    service.number_missing()
    assert len(rests) == 3 and container.notice_repo.revision() == before
    assert container.notice_repo.number_deadlines() == 0
    [row] = _rows(client, "SELECT pick_ids_json FROM bookmarks")
    assert len(json.loads(row["pick_ids_json"])) == 2


def test_a_registration_changed_meanwhile_is_left_alone(client: TestClient) -> None:
    """번호를 잇는 사이에 학생이 등록을 바꿨다. 옛 등록의 번호로 덮지 않는다."""
    _registered(client, FIRST, PAPERS)
    repo = client.app.state.container.bookmark_repo  # type: ignore[attr-defined]
    [[was]] = repo.registered_by_student()
    register(client, _contest(FIRST, PAPERS), "작품 제출")
    [row] = _rows(client, "SELECT pick_ids_json AS ids FROM bookmarks")
    assert repo.keep_ids([(was, was)]) == 0
    assert _rows(client, "SELECT pick_ids_json AS ids FROM bookmarks") == [row]


def test_a_finished_second_deadline_gets_its_number_too(client: TestClient) -> None:
    """끝낸 것이 앞에 서도록 다시 줄 세운 찜이다. 적힌 차례와 달라도 번호를 잇는다."""
    _registered(client, FIRST, PAPERS)
    assert mark(client, "notice:c1", "작품 제출").status_code == 200
    _change(client, "UPDATE bookmarks SET pick_ids_json='{}'")
    end = f'[["작품 제출", "{LATER}"]]'
    _change(
        client,
        f"UPDATE bookmarks SET selected_deadline_label='신청', selected_ends_at='{END}', "
        f"applied_at='2026-12-20T00:00:00+00:00', more_json='{end}'",
    )
    service = client.app.state.container.schedule_service  # type: ignore[attr-defined]
    assert service.number_saved() == (1, 0)
    assert service.number_saved() == (0, 0)


def test_many_registrations_are_written_together(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """찜마다 따로 적으면 그만큼 디스크를 기다린다. 묶음 사이에 꺼지면 남은 것만 다음에 잇는다."""
    join(client)
    for n in range(5):
        notice = read_notice(f"m{n}", f"모집 {n}", FIRST)
        store(client, notice)
        register(client, notice, FIRST.label)
    before = _rows(client, "SELECT * FROM bookmarks ORDER BY notice_id")
    _change(client, "UPDATE bookmarks SET pick_ids_json='{}'")
    container = client.app.state.container  # type: ignore[attr-defined]
    monkeypatch.setattr(repositories, "KEEP_AT_ONCE", 2)
    connect, written = container.db.connection, []

    @contextmanager
    def dies_at_third_write() -> Iterator[sqlite3.Connection]:
        with connect() as conn:
            changes = conn.total_changes
            yield conn
            if conn.total_changes > changes:
                written.append(conn.total_changes - changes)
                if len(written) == 3:
                    raise RuntimeError("꺼짐")

    with monkeypatch.context() as m:
        m.setattr(container.db, "connection", dies_at_third_write)
        with pytest.raises(RuntimeError):
            container.schedule_service.number_saved()
    assert written == [2, 2, 1]
    assert container.schedule_service.number_saved() == (1, 0)
    assert _rows(client, "SELECT * FROM bookmarks ORDER BY notice_id") == before


@pytest.mark.parametrize("end", [None, "None", "상시", "2027-02-30"])
def test_a_deadline_without_a_day_does_not_stop_the_term(
    client: TestClient, end: str | None
) -> None:
    """끝나는 날을 읽지 못한 마감이 섞인 공지다. 등록한 것이 어느 쪽이든 할 일이 열린다."""
    _registered(client, FIRST, PAPERS)
    _change(
        client,
        "UPDATE notices SET deadlines_json=json_set(deadlines_json, '$[0].ends_at', "
        f"{'NULL' if end is None else repr(end)})",
    )
    assert PAPERS.label in json.dumps(view(client), ensure_ascii=False)
