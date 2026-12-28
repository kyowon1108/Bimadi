"""찜과 일정 등록. 찜은 공지를 남겨 두는 것이고, 등록해야 일정과 할 일에 들어간다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.domain.eligibility import EligibilityCriteria
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice
from app.domain.student import BookmarkItem, PickedDeadline
from tests.support.notices import due as _due, read_notice as _notice, store as _stock
from tests.support.people import bookmark as _bookmark, join as _join, register as _register
from tests.support.push import FakeSender, device_body, remind_at
from tests.support.term import (
    CONTEST,
    ENROLL,
    FIRST,
    NATIONAL,
    PAPERS,
    SCHOLARSHIP,
    Clock,
    mark as _mark,
    now_step as _now_step,
    task as _task,
    view as _view,
)

ONE = {"label": "1차 신청", "ends_at": "2027-01-07T18:00"}
TWO = {"label": "서류제출 및 가구원 동의", "ends_at": "2027-01-14T18:00"}


@pytest.fixture
def client(term_client: TestClient) -> TestClient:
    return term_client


def _put(client: TestClient, notice_id: str, picks: list[dict[str, str]] | None) -> None:
    sent: dict[str, Any] = {"notice_id": notice_id}
    if picks is not None:
        sent |= {"deadlines": picks, "clear": not picks}
    assert client.post("/api/v1/bookmarks", json=sent).status_code == 200


def _item(client: TestClient, notice_id: str = "53720") -> dict[str, Any]:
    items = client.get("/api/v1/bookmarks").json()["items"]
    return next(i for i in items if i["notice_id"] == notice_id)


def _labels(client: TestClient, notice_id: str = "53720") -> list[str]:
    return [d["label"] for d in _item(client, notice_id)["deadlines"]]


def _keys(client: TestClient) -> list[str]:
    view = _view(client)
    return [t["key"] for g in ("now", "waiting", "finished") for t in view[g] if t["is_mine"]]


def _on_calendar(client: TestClient) -> list[str]:
    return [d["label"] for d in client.get("/api/v1/calendar").json()["saved_deadlines"]]


def test_saving_registers_nothing(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP)
    _join(client)
    _bookmark(client, "53720")
    item = _item(client)
    assert (item["is_registered"], item["deadlines"], item["selected_ends_at"]) == (False, [], "")
    assert item["state"] == "open"  # 아직 신청할 수 있는 공지다
    assert (_keys(client), _on_calendar(client)) == ([], [])
    assert "UID:53720" not in client.get("/api/v1/calendar.ics").text
    assert client.get("/api/v1/notices/53720").json()["bookmarked"] is True


def test_registering_one_or_all_and_changing_it(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP)
    _join(client)
    _bookmark(client, "53720")
    _put(client, "53720", [ONE])
    assert (_labels(client), _item(client)["is_registered"]) == ([FIRST], True)
    assert _keys(client) == [NATIONAL]
    _put(client, "53720", [TWO, ONE])
    assert _labels(client) == [FIRST, PAPERS] == _on_calendar(client)
    _put(client, "53720", [TWO])
    assert _labels(client) == [PAPERS]
    _put(client, "53720", None)  # 다른 화면에서 찜을 다시 눌렀다
    assert _labels(client) == [PAPERS]
    _put(client, "53720", [])
    assert _labels(client) == [] == _keys(client)
    assert client.get("/api/v1/notices/53720").json()["bookmarked"] is True


def test_a_finished_deadline_stays_when_the_rest_change(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP, CONTEST)
    _join(client)
    _put(client, "53720", [ONE, TWO])
    _mark(client, NATIONAL, FIRST)
    done_at = _item(client)["applied_at"]
    for picks in ([TWO], []):
        _put(client, "53720", picks)
        assert _labels(client)[0] == FIRST and _item(client)["applied_at"] == done_at
    assert _labels(client) == [FIRST]
    # 둘째로 등록한 마감을 끝냈어도 같다
    _put(client, "53720", [ONE, TWO])
    _mark(client, NATIONAL, PAPERS)
    _put(client, "53720", [])
    assert [bool(d["done_at"]) for d in _item(client)["deadlines"]] == [True, True]


def test_the_other_deadline_is_still_ahead_after_the_first_is_done(
    client: TestClient,
) -> None:
    """2~4학년 신청을 끝낸 뒤에 등록한 수강포기는 끝난 것이 아니다."""
    _stock(client, ENROLL)
    _join(client)
    _register(client, ENROLL, "2~4학년 신청", "수강포기 신청")
    _mark(client, "enroll/apply:2027-1", "2~4학년 신청")
    assert [(d["label"], d["state"]) for d in _item(client, "53891")["deadlines"]] == [
        ("2~4학년 신청", "applied"),
        ("수강포기 신청", "open"),
    ]
    left = _task(_view(client), "notice:53891")
    assert (_now_step(left), left["standing"]) == ("수강포기 신청", "waiting")


def test_taking_it_out_and_undoing_keeps_everything(client: TestClient) -> None:
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청", "작품 제출")
    _mark(client, "notice:c1", "신청")
    before = _item(client, "c1")
    gone = client.delete("/api/v1/bookmarks/c1").json()["bookmark"]
    assert client.get("/api/v1/bookmarks").json()["items"] == []
    _put(client, "c1", [{k: v for k, v in d.items() if v} for d in gone["deadlines"]])
    after = _item(client, "c1")
    assert (after["deadlines"], after["applied_at"]) == (before["deadlines"], before["applied_at"])


def test_two_deadlines_that_end_together_are_two(client: TestClient) -> None:
    end = "2027-01-20T18:00"
    both = _notice(
        "same", "교내 장학금 안내", _due("성적장학 신청", end), _due("프론티어 신청", end)
    )
    _stock(client, both)
    _join(client)
    _register(client, both, "성적장학 신청", "프론티어 신청")
    assert _labels(client, "same") == ["성적장학 신청", "프론티어 신청"]
    _register(client, both, "프론티어 신청")
    assert _labels(client, "same") == ["프론티어 신청"]


def test_deadlines_with_one_name_are_told_apart_by_day(client: TestClient) -> None:
    twice = _notice(
        "twice", "영상 공모전", _due("신청", "2027-01-20T18:00"), _due("신청", "2027-02-20T18:00")
    )
    _stock(client, twice)
    _join(client)
    _register(client, twice, "신청")
    steps = [s["title"] for s in _task(_view(client), "notice:twice")["steps"]]
    assert steps == ["신청 1.20", "신청 2.20"]
    left = _task(_mark(client, "notice:twice", "신청 1.20").json(), "notice:twice")
    assert _now_step(left) == "신청 2.20"
    # 둘째만 끝내고 첫째를 빼도 이름이 바뀌어 끝낸 표시가 풀리지 않는다
    _mark(client, "notice:twice", "신청 1.20", done=False)
    _mark(client, "notice:twice", "신청 2.20")
    _put(client, "twice", [])
    kept = _task(_view(client), "notice:twice")
    assert ([s["title"] for s in kept["steps"]], kept["standing"]) == (["신청 2.20"], "finished")


def test_asks_for_two_weeks_whether_it_was_done(client: TestClient, clock: Clock) -> None:
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청")
    clock.at = datetime(2027, 1, 20, 17)
    assert _task(_view(client), "notice:c1")["needs_answer"] is False
    for day in (datetime(2027, 1, 20, 19), datetime(2027, 2, 3, 23)):
        clock.at = day
        asked = _task(_view(client), "notice:c1")
        assert (asked["standing"], asked["needs_answer"]) == ("now", True)
        assert asked["steps"][asked["current"]]["ended_at"] == "2027-01-20T18:00"
    clock.at = datetime(2027, 2, 4, 1)
    assert _keys(client) == []


def test_answering_ends_the_question(client: TestClient, clock: Clock) -> None:
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청")
    clock.at = datetime(2027, 1, 21, 9)
    done = _task(_mark(client, "notice:c1", "신청").json(), "notice:c1")
    assert (done["standing"], done["needs_answer"]) == ("finished", False)
    assert _mark(client, "notice:c1", "신청", done=False).is_success
    _put(client, "c1", [])  # `신청 안 함`은 등록을 모두 푸는 것과 같다
    assert _keys(client) == [] and _item(client, "c1")["is_registered"] is False


def test_an_open_later_step_comes_before_the_question(client: TestClient, clock: Clock) -> None:
    _stock(client, SCHOLARSHIP)
    _join(client)
    _put(client, "53720", [ONE])
    clock.at = datetime(2027, 1, 8, 9)
    papers = _task(_view(client), NATIONAL)
    assert (_now_step(papers), papers["needs_answer"]) == (PAPERS, False)
    clock.at = datetime(2027, 1, 15, 9)
    asked = _task(_view(client), NATIONAL)
    assert (_now_step(asked), asked["needs_answer"]) == (FIRST, True)


def test_an_old_screen_that_says_applied_registers_what_it_showed(client: TestClient) -> None:
    """배포 전에 열어 둔 화면은 마감을 고르지 않고 찜한 뒤 `신청 완료`를 보낸다."""
    _stock(client, CONTEST)
    _join(client)
    client.post("/api/v1/bookmarks", json={"notice_id": "c1", "deadlines": []})
    assert [d["label"] for d in _item(client, "c1")["deadlines"]] == ["신청"]
    assert client.put("/api/v1/bookmarks/c1/applied", json={"applied": True}).status_code == 200
    item = _item(client, "c1")
    assert (item["state"], [d["label"] for d in item["deadlines"]]) == ("applied", ["신청"])
    assert _task(_view(client), "notice:c1")["standing"] == "finished"


def test_an_old_screen_marks_the_one_still_open(client: TestClient, clock: Clock) -> None:
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청", "작품 제출")
    clock.at = datetime(2027, 1, 22, 9)
    client.put("/api/v1/bookmarks/c1/applied", json={"applied": True})
    states = {d["label"]: bool(d["done_at"]) for d in _item(client, "c1")["deadlines"]}
    assert states == {"신청": False, "작품 제출": True}


def test_joining_fills_in_what_the_member_only_saved(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP)
    container = client.app.state.container  # type: ignore[attr-defined]
    member, _ = container.auth_service._enter("kakao-1", "", None)
    container.term.save(member, "53720")
    _join(client)
    _put(client, "53720", [ONE, TWO])
    guest = container.student_repo.get_by_id(client.get("/api/v1/me").json()["student"]["id"])
    joined, _ = container.auth_service._enter("kakao-1", "", guest)
    [saved] = container.schedule_service.list_bookmarks(joined)
    assert [d["label"] for d in saved["deadlines"]] == [FIRST, PAPERS]


def test_a_moved_deadline_follows_the_nearest_day_of_its_name(client: TestClient) -> None:
    def contest(*days: str) -> Any:
        found: list[DeadlineSpec] = [_due("신청", day) for day in days]
        return _notice("moved", "영상 공모전", *found)

    _stock(client, contest("2027-01-20T18:00", "2027-02-20T18:00"))
    _join(client)
    _put(client, "moved", [{"label": "신청", "ends_at": "2027-02-20T18:00"}])
    _stock(client, contest("2027-01-20T18:00", "2027-02-25T18:00"))
    assert [d["ends_at"] for d in _item(client, "moved")["deadlines"]] == ["2027-02-25T18:00"]


# --- 검토에서 찾은 경우들


def _picked(client: TestClient, notice_id: str) -> dict[str, bool]:
    return {d["label"]: bool(d["done_at"]) for d in _item(client, notice_id)["deadlines"]}


def _login(client: TestClient, member: Any) -> list[dict[str, Any]]:
    """지금 손님을 카카오 계정으로 옮기고 계정의 찜을 준다."""
    container = client.app.state.container  # type: ignore[attr-defined]
    guest = container.student_repo.get_by_id(client.get("/api/v1/me").json()["student"]["id"])
    joined, _ = container.auth_service._enter(member.kakao_id, "", guest)
    assert joined.id == member.id and container.bookmark_repo.list_for_student(guest.id) == []
    return container.schedule_service.list_bookmarks(joined)


@pytest.fixture
def member(client: TestClient) -> Any:
    _stock(client, SCHOLARSHIP, CONTEST)
    found, _ = client.app.state.container.auth_service._enter("kakao-1", "", None)  # type: ignore[attr-defined]
    return found


def test_joining_keeps_what_each_side_registered_and_finished(
    client: TestClient,
    member: Any,
) -> None:
    container = client.app.state.container  # type: ignore[attr-defined]
    container.term.save(member, "53720", [PickedDeadline(**ONE)])
    _join(client)
    _put(client, "53720", [TWO])
    _mark(client, NATIONAL, PAPERS)
    [saved] = _login(client, member)
    assert [(d["label"], bool(d["done_at"])) for d in saved["deadlines"]] == [
        (FIRST, False),
        (PAPERS, True),
    ]


def test_an_old_mark_without_a_deadline_does_not_finish_a_new_one(
    client: TestClient,
    member: Any,
) -> None:
    """마감을 모르던 때에 `신청 완료`만 적은 찜이 운영에 남아 있다."""
    container = client.app.state.container  # type: ignore[attr-defined]
    old = "2026-12-10T00:00:00+00:00"
    container.bookmark_repo.save(BookmarkItem(member.id, "c1", "원문 확인", "", "", old, old))
    assert container.schedule_service.list_bookmarks(member)[0]["state"] == "applied"
    _join(client)
    _register(client, CONTEST, "작품 제출")
    [saved] = _login(client, member)
    assert [(d["label"], d["done_at"]) for d in saved["deadlines"]] == [("작품 제출", "")]


def test_a_later_step_is_asked_even_after_the_first_was_done(
    client: TestClient,
    clock: Clock,
) -> None:
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청", "작품 제출")
    _mark(client, "notice:c1", "신청")
    clock.at = datetime(2027, 1, 26, 9)
    asked = _task(_view(client), "notice:c1")
    assert (asked["standing"], asked["needs_answer"], _now_step(asked)) == (
        "now",
        True,
        "작품 제출",
    )
    clock.at = datetime(2027, 2, 9, 9)
    assert _task(_view(client), "notice:c1")["standing"] == "finished"


SPLIT = _notice(
    "53891",
    "2027학년도 1학기 수강신청 공고",
    _due("2~4학년(공과대학)", "2027-02-18T15:00", "2027-02-18T10:00"),
    _due("2~4학년(자연과학대학)", "2027-02-19T15:00", "2027-02-19T10:00"),
)
ENROLLING = "enroll/apply:2027-1"


def test_finishing_marks_the_college_day_that_was_open(client: TestClient, clock: Clock) -> None:
    _stock(client, SPLIT)
    _join(client, department="")
    _register(client, SPLIT, *(d.label for d in SPLIT.deadlines))
    clock.at = datetime(2027, 2, 19, 12)
    _mark(client, ENROLLING, "2~4학년 신청")
    assert _picked(client, "53891") == {"2~4학년(공과대학)": False, "2~4학년(자연과학대학)": True}
    _put(client, "53891", [])
    assert _picked(client, "53891") == {"2~4학년(자연과학대학)": True}


@pytest.fixture
def phone(client: TestClient, sender: FakeSender) -> Callable[[], None]:
    """알림을 켜고, 오래전에 찜한 것으로 본다. 찜한 다음에 부른다."""

    def turn_on() -> None:
        client.put("/api/v1/push/subscription", json=device_body())
        with client.app.state.container.db.connection() as conn:  # type: ignore[attr-defined]
            conn.execute("UPDATE bookmarks SET created_at='2026-12-20T00:00:00+00:00'")
        sender.sent.clear()

    return turn_on


def test_the_other_college_day_is_not_told_once_the_step_is_done(
    client: TestClient,
    clock: Clock,
    phone: Callable[[], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stock(client, SPLIT)
    _join(client, department="")
    _register(client, SPLIT, *(d.label for d in SPLIT.deadlines))
    clock.at = datetime(2027, 2, 18, 12)
    _mark(client, ENROLLING, "2~4학년 신청")
    phone()
    assert remind_at(client, monkeypatch, "2027-02-18T13:00") == 0


def test_two_deadlines_on_one_day_are_one_line(
    client: TestClient,
    phone: Callable[[], None],
    sender: FakeSender,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    end = "2027-01-20T18:00"
    both = _notice(
        "same", "교내 장학금 안내", _due("성적장학 신청", end), _due("프론티어 신청", end)
    )
    _stock(client, both)
    _join(client)
    _register(client, both, "성적장학 신청", "프론티어 신청")
    phone()
    assert remind_at(client, monkeypatch, "2027-01-19T09:30") == 1
    assert sender.sent[-1][1].title == "내일 마감"


MAIN = replace(CONTEST, id="c1")
COPY = replace(
    CONTEST, id="dept-c1", source_board="dept-chem", source_url="https://chem.kw.ac.kr/1"
)


def test_what_was_finished_on_a_copy_moves_with_it(client: TestClient) -> None:
    _stock(client, MAIN, COPY)
    _join(client)
    _register(client, COPY, "신청", "작품 제출")
    _mark(client, "notice:dept-c1", "작품 제출")
    _put(client, "c1", [{"label": "신청", "ends_at": "2027-01-20T18:00"}])
    [item] = client.get("/api/v1/bookmarks").json()["items"]
    assert (item["notice_id"], _picked(client, "c1")) == ("c1", {"신청": False, "작품 제출": True})


def test_a_record_names_the_other_boards_it_covers(client: TestClient) -> None:
    """학과 게시판에서 같은 공지를 열어도 화면이 이 찜을 알아보고 `수정`으로 연다."""
    _stock(client, MAIN, COPY, SCHOLARSHIP)
    _join(client)
    _register(client, MAIN, "신청")
    _bookmark(client, SCHOLARSHIP.id)
    items = client.get("/api/v1/bookmarks").json()["items"]
    copies = {i["notice_id"]: i["copy_ids"] for i in items}
    assert copies == {"c1": ["dept-c1"], SCHOLARSHIP.id: []}


def test_a_step_is_named_without_middle_dots(client: TestClient) -> None:
    army = _notice(
        "army", "현역병 모집", _due("동반입대·연고지", "2027-01-20"), _due("일반", "2027-01-21")
    )
    _stock(client, army)
    _join(client)
    _register(client, army, "동반입대·연고지", "일반")
    steps = [s["title"] for s in _task(_view(client), "notice:army")["steps"]]
    assert steps == ["동반입대, 연고지", "일반"]
    # 배포 전에 받아 둔 화면은 점이 든 이름으로 보낸다
    done = _task(_mark(client, "notice:army", "동반입대·연고지").json(), "notice:army")
    assert _now_step(done) == "일반"


def test_saving_a_poorer_copy_keeps_every_deadline(client: TestClient) -> None:
    _stock(client, MAIN, replace(COPY, deadlines=CONTEST.deadlines[:1]))
    _join(client)
    _register(client, MAIN, "신청", "작품 제출")
    _put(client, "dept-c1", None)
    [item] = client.get("/api/v1/bookmarks").json()["items"]
    assert [d["label"] for d in item["deadlines"]] == ["신청", "작품 제출"]


def test_an_old_screen_can_finish_a_copy_that_has_no_deadline(client: TestClient) -> None:
    _stock(client, MAIN, replace(COPY, deadlines=()))
    _join(client)
    _put(client, "dept-c1", None)
    assert client.put("/api/v1/bookmarks/c1/applied", json={"applied": True}).status_code == 200
    [item] = client.get("/api/v1/bookmarks").json()["items"]
    assert (item["state"], item["is_registered"]) == ("applied", True)


def _changed(client: TestClient, before: Notice, *after: DeadlineSpec, done: str = "") -> list[Any]:
    """모두 등록한 뒤 공지의 마감이 바뀌었을 때 보이는 것."""
    _stock(client, before)
    _join(client)
    _register(client, before, *(d.label for d in before.deadlines))
    if done:
        _mark(client, f"notice:{before.id}", done)
    client.app.state.container.notice_repo.upsert_many(  # type: ignore[attr-defined]
        [replace(before, deadlines=after)], may_erase=True
    )
    return [
        (d["label"], d["ends_at"], bool(d["done_at"]))
        for d in _item(client, before.id)["deadlines"]
    ]


def test_a_finished_deadline_that_vanished_does_not_finish_another(client: TestClient) -> None:
    left = CONTEST.deadlines[1]
    assert _changed(client, CONTEST, left, done="신청") == [
        ("신청", "2027-01-20T18:00", True),
        ("작품 제출", "2027-01-25T18:00", False),
    ]


def test_an_extended_deadline_follows_its_own_name(client: TestClient) -> None:
    mail = _due("우편 접수 마감", "2027-01-15T18:00")
    before = _notice("ext", "서류 접수 안내", _due("온라인 신청 마감", "2027-01-10T18:00"), mail)
    later = _due("온라인 신청 마감", "2027-01-25T18:00")
    assert [x[:2] for x in _changed(client, before, later, mail)] == [
        ("우편 접수 마감", "2027-01-15T18:00"),
        ("온라인 신청 마감", "2027-01-25T18:00"),
    ]


def test_a_renamed_one_of_two_that_end_together_stays(client: TestClient) -> None:
    end = "2027-01-20T18:00"
    first = _due("성적장학 신청", end)
    before = _notice("same", "교내 장학금", first, _due("프론티어 신청", end))
    names = [x[0] for x in _changed(client, before, first, _due("프론티어 장학 신청", end))]
    assert sorted(names) == ["성적장학 신청", "프론티어 장학 신청"]


def test_a_notice_whose_deadlines_were_erased_is_only_saved(client: TestClient) -> None:
    assert _changed(client, CONTEST) == []
    item = _item(client, "c1")
    assert (item["is_registered"], item["selected_ends_at"], _keys(client)) == (False, "", [])


@pytest.mark.parametrize("ends_at", ["2027-02-30", "2027-13-01T10:00"])
def test_a_day_that_does_not_exist_is_refused(client: TestClient, ends_at: str) -> None:
    _stock(client, CONTEST)
    _join(client)
    sent = {"notice_id": "c1", "deadlines": [{"label": "신청", "ends_at": ends_at}]}
    assert client.post("/api/v1/bookmarks", json=sent).status_code == 422


def test_the_second_mark_leaves_with_the_notice(client: TestClient) -> None:
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청", "작품 제출")
    _mark(client, "notice:c1", "작품 제출")
    _put(client, "c1", [])
    item = _item(client, "c1")
    assert (item["state"], [d["label"] for d in item["deadlines"]]) == ("applied", ["작품 제출"])
    client.put("/api/v1/bookmarks/c1/applied", json={"applied": False})
    assert _picked(client, "c1") == {"작품 제출": False}
    _mark(client, "notice:c1", "작품 제출")
    client.delete("/api/v1/bookmarks/c1")
    _register(client, CONTEST, "신청", "작품 제출")
    assert _picked(client, "c1") == {"신청": False, "작품 제출": False}


def test_the_question_goes_on_when_the_term_changes(client: TestClient, clock: Clock) -> None:
    late = _notice(
        "late",
        "봄 영상 공모전",
        _due("신청", "2027-04-25T18:00"),
        _due("작품 제출", "2027-04-28T18:00", kind="document"),
        posted="2027-04-01",
    )
    clock.at = datetime(2027, 4, 20, 9)
    _stock(client, late)
    _join(client)
    _register(client, late, "신청", "작품 제출")
    _mark(client, "notice:late", "작품 제출")
    clock.at = datetime(2027, 5, 1, 9)
    asked = _task(_view(client), "notice:late")
    assert (asked["needs_answer"], _now_step(asked)) == (True, "신청")
    assert _picked(client, "late") == {"신청": False, "작품 제출": True}
    assert _mark(client, "notice:late", "신청").status_code == 200


def test_an_old_screen_does_not_take_off_what_was_registered(client: TestClient) -> None:
    """배포 전 화면은 찜만 해도 빈 목록을 보낸다. 다른 기기에서 등록한 것을 지우면 안 된다."""
    _stock(client, SCHOLARSHIP)
    _join(client)
    _put(client, "53720", [ONE, TWO])
    client.post("/api/v1/bookmarks", json={"notice_id": "53720", "deadlines": []})
    assert _labels(client) == [FIRST, PAPERS]


def test_giving_up_takes_off_only_that_task(client: TestClient) -> None:
    """수강신청을 하지 않았다고 해서 같은 공지의 수강포기까지 풀지 않는다."""
    _stock(client, ENROLL)
    _join(client)
    _register(client, ENROLL, "2~4학년 신청", "수강포기 신청")
    assert client.put("/api/v1/term/give-up", json={"key": ENROLLING}).status_code == 200
    assert _labels(client, "53891") == ["수강포기 신청"]
    assert client.put("/api/v1/term/give-up", json={"key": "notice:53891"}).status_code == 200
    assert _labels(client, "53891") == [] and _item(client, "53891")["is_registered"] is False
    assert client.put("/api/v1/term/give-up", json={"key": "notice:53891"}).status_code == 404


def test_same_name_same_day_steps_can_each_be_finished(client: TestClient) -> None:
    talk = _notice(
        "talk", "특강 안내", _due("신청", "2027-01-20T12:00"), _due("신청", "2027-01-20T18:00")
    )
    _stock(client, talk)
    _join(client)
    _register(client, talk, "신청")
    steps = [s["title"] for s in _task(_view(client), "notice:talk")["steps"]]
    assert len(set(steps)) == 2
    for step in steps:
        _mark(client, "notice:talk", step)
    assert _task(_view(client), "notice:talk")["standing"] == "finished"


def test_a_full_recruitment_is_not_asked_about(client: TestClient) -> None:
    early = replace(CONTEST, eligibility=EligibilityCriteria(ended_quote="선착순 조기 마감"))
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청")
    _stock(client, early)
    assert _keys(client) == []


def test_an_event_is_not_a_task(client: TestClient) -> None:
    day = DeadlineSpec("시상식", DeadlineKind.EVENT, "2027-01-28T10:00")
    _stock(client, replace(CONTEST, deadlines=(*CONTEST.deadlines, day)))
    _join(client)
    _put(client, "c1", [{"label": "시상식", "ends_at": "2027-01-28T10:00"}])
    assert _keys(client) == []


def test_a_day_without_a_clock_comes_after_the_hours_of_that_day(client: TestClient) -> None:
    mixed = _notice(
        "mix",
        "두 가지 접수",
        _due("당일 서류", "2027-01-20"),
        _due("오전 신청", "2027-01-20T12:00"),
    )
    _stock(client, mixed)
    _join(client)
    _register(client, mixed, "당일 서류", "오전 신청")
    assert _labels(client, "mix") == ["오전 신청", "당일 서류"]
    assert _item(client, "mix")["selected_deadline_label"] == "오전 신청"


def test_saving_answers_with_what_is_stored(client: TestClient) -> None:
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청")
    _mark(client, "notice:c1", "신청")
    picks = [{"label": d.label, "ends_at": d.ends_at} for d in CONTEST.deadlines]
    sent = {"notice_id": "c1", "deadlines": picks}
    told = client.post("/api/v1/bookmarks", json=sent).json()["bookmark"]
    shown = _item(client, "c1")
    assert told == {k: v for k, v in shown.items() if k != "notice"} and told["applied_at"]


def test_each_page_opens_the_database_a_few_times(client: TestClient) -> None:
    """찜이 늘어도 DB를 여는 횟수는 그대로다."""
    many = [_notice(f"m{i}", f"공모전 {i}", _due("신청", "2027-01-20T18:00")) for i in range(12)]
    _stock(client, *many)
    _join(client)
    db = client.app.state.container.db  # type: ignore[attr-defined]
    opened: list[int] = []

    def count(path: str) -> int:
        opened.clear()
        db._observe = lambda *_: opened.append(1)
        assert client.get(path).status_code == 200
        db._observe = None
        return len(opened)

    _register(client, many[0], "신청")
    _view(client)  # 처음 한 번은 공지 목록을 읽어 둔다
    few = {path: count(path) for path in ("/api/v1/bookmarks", "/api/v1/term")}
    for notice in many[1:]:
        _register(client, notice, "신청")
    assert {path: count(path) for path in few} == few


# --- 두 번째 검토에서 찾은 경우들


def test_saving_tells_what_was_stored_before(client: TestClient) -> None:
    """일정 수정을 되돌릴 때 쓴다. 화면에는 바뀐 날이 보여도 적혀 있던 날을 준다."""
    _stock(client, CONTEST)
    _join(client)
    pick = {"label": "신청", "ends_at": "2027-01-20T18:00"}
    sent = {"notice_id": CONTEST.id, "deadlines": [pick]}
    assert client.post("/api/v1/bookmarks", json=sent).json()["before"] is None
    early = replace(CONTEST.deadlines[0], ends_at="2027-01-18T18:00")
    _stock(client, replace(CONTEST, deadlines=(early, *CONTEST.deadlines[1:])))
    assert _item(client, CONTEST.id)["deadlines"][0]["ends_at"] == "2027-01-18T18:00"
    empty = {"notice_id": CONTEST.id, "deadlines": [], "clear": True}
    before = client.post("/api/v1/bookmarks", json=empty).json()["before"]
    assert [(d["label"], d["ends_at"]) for d in before["deadlines"]] == [tuple(pick.values())]


def test_undoing_works_after_two_accounts_saved_two_copies(client: TestClient, member: Any) -> None:
    """합친 계정에 사본의 찜이 두 줄 남아 있어도, 취소하고 푼 것이 되살아나지 않는다."""
    container = client.app.state.container  # type: ignore[attr-defined]
    _stock(client, MAIN, COPY)
    pick = PickedDeadline("신청", "2027-01-20T18:00")
    container.term.save(member, "c1", [pick])
    _join(client)
    _register(client, COPY, "신청")
    _login(client, member)
    term = container.term
    assert term.mark(member, "notice:c1", "신청", done=True)
    assert term.mark(member, "notice:c1", "신청", done=False)
    [saved] = container.schedule_service.list_bookmarks(member)
    assert [d["done_at"] for d in saved["deadlines"]] == [""]
    assert term.give_up(member, "notice:c1")
    [saved] = container.schedule_service.list_bookmarks(member)
    assert (saved["is_registered"], saved["deadlines"]) == (False, [])


def _saved(*picks: PickedDeadline) -> BookmarkItem:
    empty = BookmarkItem("s", "n", "원문 확인", "", "", "2026-12-01T00:00:00+00:00")
    return empty.with_picks(picks)


DONE = "2026-12-25T00:00:00+00:00"


@pytest.mark.parametrize(
    ("left", "picks", "expected"),
    [
        # 끝낸 서류가 공지에서 사라져도, 같은 때에 끝나는 신청을 한 것으로 치지 않는다
        (
            [_due("신청", "2027-01-10T18:00")],
            [("서류 제출", "2027-01-10T18:00", DONE), ("신청", "2027-01-10T18:00", "")],
            [("서류 제출", True), ("신청", False)],
        ),
        # 고르지 않은 신청이 남아도 마찬가지다
        (
            [_due("신청", "2027-01-10T18:00")],
            [("서류 제출", "2027-01-10T18:00", DONE)],
            [("서류 제출", True)],
        ),
        # 지난 1차가 사라졌다고 고르지 않은 2차에 등록하지 않는다
        (
            [_due("2차 신청", "2027-01-15T18:00")],
            [("1차 신청", "2026-12-20", "")],
            [("1차 신청", False)],
        ),
        # 이름이 조금 바뀌고 늦춰진 것은 같은 마감이다
        (
            [_due("신청 마감", "2027-01-15T18:00")],
            [("신청", "2027-01-10", DONE)],
            [("신청 마감", True)],
        ),
    ],
)
def test_a_vanished_deadline_does_not_take_another_place(
    left: list[DeadlineSpec], picks: list[tuple[str, str, str]], expected: list[tuple[str, bool]]
) -> None:
    notice = _notice("n", "모집 안내", *left)
    found = notice.registered_deadlines(
        _saved(*(PickedDeadline(*p) for p in picks)), datetime(2026, 12, 28, 10)
    )
    assert sorted((d.label, bool(at)) for d, at in found) == sorted(expected)


def test_a_mark_left_by_the_old_version_does_not_come_back(client: TestClient) -> None:
    """이전 판으로 되돌린 사이에 신청을 물리면, 그 판은 나머지 마감의 표시를 몰라 남겨 둔다."""
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청", "작품 제출")
    for step in ("신청", "작품 제출"):
        _mark(client, "notice:c1", step)
    with client.app.state.container.db.connection() as conn:  # type: ignore[attr-defined]
        conn.execute("UPDATE bookmarks SET applied_at=''")
    assert _picked(client, "c1") == {"신청": False, "작품 제출": False}


def test_a_step_done_in_the_guide_is_not_reminded_for_a_bare_bookmark(
    client: TestClient, phone: Callable[[], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    _stock(client, SCHOLARSHIP)
    _join(client)
    _mark(client, NATIONAL, FIRST)
    _bookmark(client, SCHOLARSHIP.id)
    phone()
    assert remind_at(client, monkeypatch, "2027-01-06T09:30") == 0


def test_the_second_deadline_is_reminded_after_the_first_is_done(
    client: TestClient, phone: Callable[[], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청", "작품 제출")
    _mark(client, "notice:c1", "신청")
    phone()
    client.app.state.container.reminders.follow_ups = None  # type: ignore[attr-defined]
    assert remind_at(client, monkeypatch, "2027-01-24T09:30") == 1


def test_midnight_and_evening_deadlines_are_both_reminded(
    client: TestClient,
    phone: Callable[[], None],
    sender: FakeSender,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    two = _notice(
        "two",
        "교육 신청",
        _due("오전 신청", "2027-01-20T00:00"),
        _due("오후 신청", "2027-01-20T18:00"),
    )
    _stock(client, two)
    _join(client)
    _register(client, two, "오전 신청", "오후 신청")
    phone()
    assert remind_at(client, monkeypatch, "2027-01-18T09:30") == 1
    assert remind_at(client, monkeypatch, "2027-01-19T09:30") == 1


def test_giving_up_needs_the_right_term(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP)
    _join(client)
    _register(client, SCHOLARSHIP, FIRST)
    sent = client.put("/api/v1/term/give-up", json={"key": "tuition/national:2026-2"})
    assert sent.status_code == 404 and _item(client, SCHOLARSHIP.id)["is_registered"]


def test_what_the_server_gave_can_be_sent_back(client: TestClient) -> None:
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청")
    removed = client.delete("/api/v1/bookmarks/c1").json()["bookmark"]
    _put(client, "c1", removed["deadlines"])
    assert _picked(client, "c1") == {"신청": False}


def test_the_card_shows_the_deadline_that_is_left(client: TestClient) -> None:
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청", "작품 제출")
    _mark(client, "notice:c1", "신청")
    item = _item(client, "c1")
    assert item["selected_ends_at"] == item["notice"]["primary_deadline"]["ends_at"]


def test_each_deadline_of_a_notice_ends_on_its_own(client: TestClient) -> None:
    """현역병 모집의 육군, 해군, 공군은 차례가 아니다. 공군만 신청한 학생이 공군만 끝낸다."""
    army = _notice(
        "army",
        "2027년 1월 현역병 모집",
        _due("육군 동반입대·연고지", "2027-01-05T14:00"),
        _due("해군", "2027-01-05T14:00"),
        _due("공군", "2027-01-06T14:00"),
    )
    _stock(client, army)
    _join(client)
    _register(client, army, "육군 동반입대·연고지", "해군", "공군")
    after = _task(_mark(client, "notice:army", "공군").json(), "notice:army")
    assert {s["title"]: bool(s["done_at"]) for s in after["steps"]} == {
        "육군 동반입대, 연고지": False,
        "해군": False,
        "공군": True,
    }
    # 하지 않은 것도 하나씩 푼다. 화면이 받은 쉼표 이름으로 보내도 같은 마감이다
    sent = {"key": "notice:army", "step": "육군 동반입대, 연고지"}
    left = _task(client.put("/api/v1/term/give-up", json=sent).json(), "notice:army")
    assert [s["title"] for s in left["steps"]] == ["해군", "공군"]


def test_names_with_commas_come_back_to_their_own_deadline(client: TestClient) -> None:
    """화면에는 가운뎃점을 쉼표로 바꿔 보낸다. 같은 때에 끝나는 셋이 하나로 합쳐지면 안 된다."""
    names = ("동반입대·연고지", "직계가족·복무부대", "기술행정병·특기병")
    end = "2027-01-05T14:00"
    army = _notice("army", "현역병 모집", *(_due(n, end) for n in names))
    _stock(client, army)
    _join(client)
    shown = [d["label"] for d in client.get("/api/v1/notices/army").json()["deadlines"]]
    _put(client, "army", [{"label": label, "ends_at": end} for label in shown])
    assert set(_picked(client, "army")) == set(names)


def _moved_to(picks, deadlines, today="2026-12-28T12:00") -> list[tuple[str, str] | None]:
    """등록한 마감마다 지금 공지의 어느 것으로 읽히는가."""
    notice = _notice("moved", "수강신청 안내", *deadlines)
    found = notice.deadlines_of(picks, datetime.fromisoformat(today))
    return [(d.label, d.ends_at) if d else None for _, d in found]


def test_two_deadlines_never_land_on_the_same_one() -> None:
    done = PickedDeadline("1차 신청", "2026-12-25", done_at="2026-12-24T01:00:00+00:00")
    left = PickedDeadline("2차 신청", "2026-12-30")
    now = [_due("1차 신청", "2027-01-05"), _due("추가 모집", "2027-01-10")]
    assert _moved_to([done, left], now) == [("1차 신청", "2027-01-05"), ("추가 모집", "2027-01-10")]


def test_the_nearest_pair_is_matched_first() -> None:
    """앞의 마감이 빠지고 뒤의 마감에 시각만 붙었다. 끝낸 앞의 것이 뒤의 자리를 빼앗지 않는다."""
    done = PickedDeadline("신청", "2026-12-30", done_at="2026-12-28T01:00:00+00:00")
    left = PickedDeadline("신청", "2027-01-05")
    assert _moved_to([done, left], [_due("신청", "2027-01-05T18:00")]) == [
        None,
        ("신청", "2027-01-05T18:00"),
    ]


@pytest.mark.parametrize("day", ["2026-12-30", "2026-12-27"])
@pytest.mark.parametrize(
    ("was", "label"),
    [
        ("전공, 교양 신청", "전공·교양 신청"),
        ("서류 제출", "서류 제출(연장)"),
        ("1차 신청", "1차 신청 연장"),
    ],
)
def test_a_name_written_a_little_differently_is_the_same(day: str, was: str, label: str) -> None:
    now = [_due("설명회 신청", "2026-12-29"), _due(label, "2027-01-05")]
    assert _moved_to([PickedDeadline(was, day)], now) == [(label, "2027-01-05")]


def test_long_names_cut_short_are_not_the_same() -> None:
    done = PickedDeadline(
        "공과대학 소프트웨어학부 재학생 수강신청", "2026-12-20", done_at="2026-12-19T01:00:00+00:00"
    )
    other = _due("인문사회융합대학 국어국문학과 재학생 수강신청", "2027-01-10")
    assert _moved_to([done], [other]) == [None]


def test_an_event_on_the_same_day_is_not_the_deadline() -> None:
    talk = _due("설명회", "2026-12-30T14:00", kind="event")
    now = [talk, _due("1차 신청(연장)", "2027-01-05")]
    assert _moved_to([PickedDeadline("1차 신청", "2026-12-30")], now) == [
        ("1차 신청(연장)", "2027-01-05")
    ]


def test_giving_up_one_step_knows_both_names(client: TestClient) -> None:
    """화면은 가이드의 단계 이름이나 쉼표로 바꾼 이름을 보낸다."""
    dotted = _notice(
        "dotted", "수강 안내", _due("전공·교양 신청", "2027-01-20"), _due("교직 신청", "2027-01-21")
    )
    _stock(client, SCHOLARSHIP, dotted)
    _join(client)
    _register(client, SCHOLARSHIP, FIRST)
    _register(client, dotted, "전공·교양 신청", "교직 신청")
    key = next(t["key"] for t in _view(client)["now"] if t["key"].startswith("tuition/national"))
    step = _task(_view(client), key)["steps"][0]["title"]
    for body in ({"key": key, "step": step}, {"key": "notice:dotted", "step": "전공·교양 신청"}):
        assert client.put("/api/v1/term/give-up", json=body).status_code == 200
    assert _labels(client, SCHOLARSHIP.id) == []
    assert _labels(client, "dotted") == ["교직 신청"]


def test_undoing_an_old_mark_does_not_register_a_new_deadline(client: TestClient) -> None:
    """마감이 없을 때 신청했다고만 적은 찜이다. 그 뒤 마감이 생겼어도 되돌리면 찜으로 남는다."""
    _stock(client, CONTEST)
    _join(client)
    _bookmark(client, "c1")
    sent = {"applied": True, "at": "2026-12-20T01:00:00+00:00"}
    assert client.put("/api/v1/bookmarks/c1/applied", json=sent).status_code == 200
    item = _item(client, "c1")
    assert item["applied_at"] and not item["is_registered"]
