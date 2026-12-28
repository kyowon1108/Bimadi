"""신청한 뒤에 남은 단계. 서류 마감과 다음 공지를 알리고, 지난 해에 언제 올라왔는지 보인다."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.push.web_push import PushResult
from app.domain.card_doubts import Doubt
from app.domain.notice import Notice
from app.domain.opening import Opened, Watch
from app.domain.series import PastNotice, series_key
from app.domain.student import StudentProfile
from app.seed.guide import journeys
from app.services.pauses import Switch
from tests.support.notices import due as _due, read_notice as _notice, store as _stock
from tests.support.people import bookmark, join as _join, me, register, save as _save
from tests.support.push import KST, FakeSender, device_body as _body
from tests.support.term import (
    ENROLL,
    SCHOLARSHIP,
    Clock,
    mark as _mark,
    now_step as _now_step,
    task as _task,
    view as _view,
)

WORK = "earn/work:2027-1"
APPLY = _notice(
    "53740",
    "2027년도 1학기 국가근로장학금(사업) 학생 신청기간 안내",
    _due("신청", "2027-01-07T18:00", "2026-11-24T09:00"),
    _due("서류 제출, 가구원 동의", "2027-01-14T18:00", "2026-11-24T09:00", "document"),
)
PLACE = _notice(
    "p1",
    "2027년도 1학기 국가근로장학사업 신청자 대상 희망근로기관(근로지) 신청 안내",
    _due("희망근로기관 신청", "2027-02-10T18:00", "2027-02-04T09:00"),
    posted="2027-02-04",
)
RESULT = _notice(
    "r1", "2027학년도 1학기 국가근로장학금(사업) 장학생 선발 확정 안내", posted="2027-02-24"
)
CAMPUS_JOB = _notice(
    "r2", "2027학년도 교비근로장학(교내아르바이트)사업 장학생 선발 확정 안내", posted="2027-02-24"
)


@pytest.fixture
def client(term_client: TestClient) -> TestClient:
    return term_client


@pytest.fixture
def sender(client: TestClient) -> FakeSender:
    found = FakeSender()
    container = client.app.state.container  # type: ignore[attr-defined]
    container.reminders._sender = container.openings._sender = found
    _stock(client, APPLY, SCHOLARSHIP)
    _join(client)
    client.put("/api/v1/push/subscription", json=_body())
    found.sent.clear()
    return found


def _me(client: TestClient) -> StudentProfile:
    found = client.app.state.container.student_repo.get_by_id(me(client)["id"])  # type: ignore[attr-defined,index]
    assert found is not None
    return found


def _done(client: TestClient, step: str) -> None:
    """끝낸 날을 정해 적는다. 시험이 도는 날에 따라 달라지지 않는다."""
    sent = {"key": WORK, "step": step, "done": True, "at": "2026-12-28T01:00:00Z"}
    assert client.put("/api/v1/term/steps", json=sent).status_code == 200


def _apply(client: TestClient) -> None:
    _save(client, "53740", deadline_label="신청", ends_at="2027-01-07T18:00")
    _done(client, "장학금 신청")


def _look(client: TestClient, clock: Clock, at: datetime) -> int:
    """그때가 되어 새 공지와 마감을 살핀다."""
    clock.at = at
    container = client.app.state.container  # type: ignore[attr-defined]
    for service in (container.reminders, container.openings, container.follow_ups):
        service._now = lambda: at.replace(tzinfo=KST)
    container.reminders._looked_at = 0.0
    return container.reminders.step() + container.follow_ups.step()


def test_the_papers_are_told_after_applying(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    """신청했다고 적은 찜에는 마감 알림이 없다. 서류 마감까지 함께 끊기면 안 된다."""
    _apply(client)
    assert _look(client, clock, datetime(2027, 1, 6, 10)) == 0  # 신청은 이미 했다
    assert _look(client, clock, datetime(2027, 1, 11, 10)) == 1
    assert _look(client, clock, datetime(2027, 1, 11, 11)) == 0
    message = sender.sent[-1][1]
    assert message.title == "3일 뒤 마감"
    assert message.body == "국가근로장학금 서류제출 및 가구원 동의\n1월 14일 18:00까지"
    _done(client, "서류제출 및 가구원 동의")
    assert _look(client, clock, datetime(2027, 1, 13, 10)) == 0


def test_the_next_notice_is_told_without_asking(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _apply(client)
    _done(client, "서류제출 및 가구원 동의")
    waiting = _task(_view(client), WORK)
    assert (waiting["standing"], _now_step(waiting)) == ("waiting", "근로지 신청")
    assert waiting["steps"][2]["waits"]
    assert _look(client, clock, datetime(2027, 2, 4, 10)) == 0

    _stock(client, PLACE)
    assert _look(client, clock, datetime(2027, 2, 4, 11)) == 1
    assert _look(client, clock, datetime(2027, 2, 4, 12)) == 0
    assert sender.sent[-1][1].url == "/notice/?id=p1"
    opened = _task(_view(client), WORK)
    assert (opened["standing"], opened["notice"]["id"]) == ("now", "p1")

    _done(client, "근로지 신청")
    _stock(client, CAMPUS_JOB)  # 이름이 비슷한 다른 사업
    assert _look(client, clock, datetime(2027, 2, 24, 10)) == 0
    _stock(client, RESULT)
    assert _look(client, clock, datetime(2027, 2, 24, 11)) == 1
    result = _task(_view(client), WORK)
    assert (result["standing"], _now_step(result)) == ("now", "선발 결과 확인")
    assert result["steps"][3]["news"]["id"] == "r1" and result["notice"]["id"] == "r1"
    finished = _task(_mark(client, WORK, "선발 결과 확인").json(), WORK)
    assert finished["standing"] == "finished"


def _saved_long_ago(client: TestClient) -> None:
    """찜한 때는 실제 시계로 적힌다. 시험이 도는 날에 따라 달라지지 않게 한다."""
    with client.app.state.container.db.connection() as conn:  # type: ignore[attr-defined]
        conn.execute("UPDATE bookmarks SET created_at='2026-12-28T01:00:00+00:00'")


def test_registering_is_enough_to_hear_the_next_notice(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    """신청했다고 적지 않아도 다음 공지는 알린다. 고르지 않은 서류 마감은 알리지 않는다."""
    _save(client, "53740", deadline_label="신청", ends_at="2027-01-07T18:00")
    _saved_long_ago(client)
    assert _look(client, clock, datetime(2027, 1, 13, 10)) == 0  # 서류는 등록하지 않았다
    _stock(client, PLACE)
    assert _look(client, clock, datetime(2027, 2, 4, 11)) == 1
    assert _look(client, clock, datetime(2027, 2, 4, 12)) == 0
    assert sender.sent[-1][1].url == "/notice/?id=p1"
    opened = _task(_view(client), WORK)
    assert (opened["standing"], _now_step(opened)) == ("now", "근로지 신청")


@pytest.mark.parametrize("picks", [None, []], ids=["only saved", "taken off the schedule"])
def test_those_who_only_saved_it_are_not_told(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
    picks: list[object] | None,
) -> None:
    if picks is not None:
        _save(client, "53740", deadline_label="신청", ends_at="2027-01-07T18:00")
    sent = {"notice_id": "53740", "deadlines": picks, "clear": picks == []}
    assert client.post("/api/v1/bookmarks", json=sent).status_code == 200
    _saved_long_ago(client)
    _stock(client, PLACE)
    assert _look(client, clock, datetime(2027, 2, 4, 11)) == 0
    assert sender.sent == []


def test_a_notice_older_than_the_application_is_not_news(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _apply(client)
    _stock(client, _notice("p0", PLACE.title, posted="2026-11-20"))
    assert _look(client, clock, datetime(2026, 12, 28, 16)) == 0


def test_shows_when_it_came_in_the_same_season_before(client: TestClient) -> None:
    def past(day: str, title: str) -> tuple[str, PastNotice]:
        url = f"https://www.kw.ac.kr/{day}"
        return "kw-notice", PastNotice(day, title, "학생복지팀", url, day, series_key(title))

    place = "국가근로장학금(사업) 신청자 대상 희망근로기관(근로지) 신청 안내"
    client.app.state.container.catch_up._past.add_all(  # type: ignore[attr-defined]
        [
            past("2026-02-04", f"2026학년도 1학기 {place}"),
            past("2026-02-06", f"2026학년도 1학기 {place}(수정)"),
            past("2025-08-13", f"2025학년도 2학기 {place}"),
            past("2025-02-05", f"2025학년도 1학기 {place}"),
            past("2026-02-24", "2026학년도 1학기 국가근로장학금(사업) 장학생 선발 확정 안내"),
            past("2026-03-24", "2026학년도 교비근로장학(교내아르바이트)사업 선발 확정 안내"),
        ]
    )
    _stock(client, APPLY)
    _join(client)
    _save(client, "53740", deadline_label="신청", ends_at="2027-01-07T18:00")
    steps = _task(_view(client), WORK)["steps"]
    assert [(p["term"], p["posted_at"]) for p in steps[2]["past"]] == [
        ("2026년 1학기", "2026-02-04"),
        ("2025년 1학기", "2025-02-05"),
    ]
    assert [p["posted_at"] for p in steps[3]["past"]] == ["2026-02-24"]


def test_a_registration_made_after_the_look_is_told_the_same_day(
    client: TestClient, clock: Clock, sender: FakeSender
) -> None:
    _save(client, "53720")
    _stock(client, PLACE)
    assert _look(client, clock, datetime(2027, 2, 4, 10)) == 0
    _save(client, "53740", deadline_label="신청", ends_at="2027-01-07T18:00")
    _saved_long_ago(client)
    assert _look(client, clock, datetime(2027, 2, 4, 11)) == 1


def _both_done(client: TestClient) -> None:
    _apply(client)
    _done(client, "서류제출 및 가구원 동의")


@pytest.mark.parametrize(
    "other",
    [
        # 지난 학기의 결과, 다른 사업, 남의 학과가 올린 글
        replace(
            RESULT, id="x1", title=RESULT.title.replace("2027학년도 1학기", "2026학년도 2학기")
        ),
        replace(PLACE, id="x2", title=PLACE.title.replace("국가근로장학사업", "교비근로장학사업")),
        replace(
            PLACE, id="x3", source_board="dept-music", department="경영학부", college="경영대학"
        ),
    ],
    ids=["another term", "another program", "another department"],
)
def test_does_not_take_another_notice_for_mine(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
    other: Notice,
) -> None:
    _both_done(client)
    _stock(client, other)
    assert _look(client, clock, datetime(2027, 2, 24, 11)) == 0
    assert _now_step(_task(_view(client), WORK)) == "근로지 신청"
    assert _task(_view(client), WORK)["standing"] == "waiting"


def test_a_one_day_window_is_told_before_it_opens(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _both_done(client)
    day = _due("희망근로기관 신청", "2027-02-10T18:00", "2027-02-10T09:00")
    _stock(client, replace(PLACE, deadlines=(day,)))
    _look(client, clock, datetime(2027, 2, 4, 11))
    assert _look(client, clock, datetime(2027, 2, 9, 11)) == 1
    assert sender.sent[-1][1].title == "내일 신청"


@pytest.mark.parametrize("mine", ["2~4학년 신청", "1학년 신청"])
def test_the_other_grades_day_is_not_told_once_mine_is_done(
    client: TestClient, clock: Clock, sender: FakeSender, mine: str
) -> None:
    """학년을 고르지 않았어도 제 날에 신청을 마쳤으면 다른 학년의 날은 남의 날이다."""
    key, other = "enroll/apply:2027-1", {"2~4학년 신청", "1학년 신청"} - {mine}
    client.app.state.container.student_repo.save(replace(_me(client), grade=0))  # type: ignore[attr-defined]
    _stock(client, ENROLL)
    _look(client, clock, datetime(2027, 2, 15, 8))
    assert other <= {s["title"] for s in _task(_view(client), key)["steps"]}
    sent = {"key": key, "step": mine, "done": True, "at": "2027-02-15T00:00:00Z"}
    assert client.put("/api/v1/term/steps", json=sent).status_code == 200
    for day in range(15, 23):
        _look(client, clock, datetime(2027, 2, day, 10))
    assert sender.sent == []
    assert not other & {s["title"] for s in _task(_view(client), key)["steps"]}
    # 되돌리면 어느 학년인지 다시 모른다
    assert client.put("/api/v1/term/steps", json=sent | {"done": False}).status_code == 200


@pytest.mark.parametrize(("grade", "told"), [(0, []), (1, [21])])
def test_the_other_grades_day_is_not_told_to_those_who_only_saved_it(
    client: TestClient, clock: Clock, sender: FakeSender, grade: int, told: list[int]
) -> None:
    """등록하지 않고 찜만 한 채 신청을 마쳤다. 1학년이라고 밝힌 학생에게는 1학년의 날을 알린다."""
    client.app.state.container.student_repo.save(replace(_me(client), grade=grade))  # type: ignore[attr-defined]
    _stock(client, ENROLL)
    bookmark(client, ENROLL.id)
    clock.at = datetime(2027, 2, 15, 8)
    sent = {"key": "enroll/apply:2027-1", "step": "2~4학년 신청", "done": True}
    assert client.put("/api/v1/term/steps", json=sent).status_code == 200
    days = [d for d in range(15, 23) if _look(client, clock, datetime(2027, 2, d, 9, 30))]
    assert days == told


def test_other_days_of_the_notice_are_still_told(
    client: TestClient, clock: Clock, sender: FakeSender
) -> None:
    """같은 공지에 등록해 둔 수강정정은 신청을 마쳐도 알린다."""
    client.app.state.container.student_repo.save(replace(_me(client), grade=0))  # type: ignore[attr-defined]
    _stock(client, ENROLL)
    register(client, ENROLL, "2~4학년 신청", "전체 재학생 수강정정")
    sent = {"key": "enroll/apply:2027-1", "step": "2~4학년 신청", "done": True}
    clock.at = datetime(2027, 2, 18, 11)
    assert client.put("/api/v1/term/steps", json=sent).status_code == 200
    told = [d for d in range(18, 29) if _look(client, clock, datetime(2027, 2, d, 10))]
    assert told == []
    assert _look(client, clock, datetime(2027, 3, 5, 10)) == 1
    assert _look(client, clock, datetime(2027, 3, 7, 10)) == 1


def test_finished_papers_are_not_told_even_if_registered(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    both = [
        {"label": "신청", "ends_at": "2027-01-07T18:00"},
        {"label": "서류 제출, 가구원 동의", "ends_at": "2027-01-14T18:00"},
    ]
    sent = {"notice_id": "53740", "deadlines": both}
    assert client.post("/api/v1/bookmarks", json=sent).status_code == 200
    _done(client, "장학금 신청")
    assert _look(client, clock, datetime(2027, 1, 11, 10)) == 1
    _done(client, "서류제출 및 가구원 동의")
    assert _look(client, clock, datetime(2027, 1, 13, 10)) == 0


def test_the_result_closes_a_recruitment_without_dates(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _both_done(client)
    _stock(client, replace(PLACE, deadlines=()), RESULT)
    clock.at = datetime(2027, 2, 24, 11)
    assert _now_step(_task(_view(client), WORK)) == "선발 결과 확인"


def test_nothing_more_is_told_once_the_notice_is_removed(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _both_done(client)
    client.delete("/api/v1/bookmarks/53740")
    _stock(client, PLACE)
    assert _look(client, clock, datetime(2027, 2, 4, 11)) == 0


def test_two_senders_at_once_send_one(client: TestClient, sender: FakeSender) -> None:
    openings = client.app.state.container.openings  # type: ignore[attr-defined]
    opened = Opened("p1", PLACE.title, "2027-02-04")
    student = client.get("/api/v1/me").json()["student"]["id"]
    openings._devices.not_yet_sent = lambda _endpoint, due: list(due)  # 둘 다 아직이라고 본다
    try:
        assert openings.tell(student, opened) and openings.tell(student, opened)
    finally:
        del openings._devices.not_yet_sent
    assert len(sender.sent) == 1


def test_a_device_that_failed_is_tried_again(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _both_done(client)
    _stock(client, PLACE)
    sender.answer = PushResult.FAILED
    assert _look(client, clock, datetime(2027, 2, 4, 11)) == 0
    sender.answer = PushResult.SENT
    assert _look(client, clock, datetime(2027, 2, 4, 11, 5)) == 0  # 30분은 쉰다
    assert _look(client, clock, datetime(2027, 2, 4, 11, 45)) == 1


TRANSFER = "major/transfer:2027-1"
MOVED = _notice("m1", "2027학년도 1학기 전과전형 합격자 발표", posted="2027-02-03")
BACK = _notice("b1", "2027학년도 1학기 재입학 합격자 안내", posted="2027-01-25")


@pytest.mark.parametrize(
    ("name", "step", "waits", "result", "day"),
    [
        ("major/transfer", "전과 신청", "심사 결과 확인", MOVED, datetime(2027, 2, 3, 11)),
        ("leave/readmit", "재입학 신청", "합격자 확인", BACK, datetime(2027, 1, 25, 11)),
    ],
)
def test_an_application_made_before_bimadi_can_be_followed(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
    name: str,
    step: str,
    waits: str,
    result: Notice,
    day: datetime,
) -> None:
    """신청 공지가 이미 내려가 찜할 것이 없어도 가이드에서 적으면 결과를 알린다."""
    key = f"{name}:2027-1"
    sent = {"key": key, "step": step, "done": True, "at": "2026-12-28T01:00:00Z"}
    task = _task(client.put("/api/v1/term/steps", json=sent).json(), key)
    assert (task["standing"], _now_step(task)) == ("waiting", waits)
    _stock(client, result)
    assert _look(client, clock, day) == 1
    assert _task(_view(client), key)["notice"]["id"] == result.id

    undone = client.put("/api/v1/term/steps", json={**sent, "done": False, "at": None}).json()
    listed = [t["key"] for group in ("now", "waiting", "finished") for t in undone[group]]
    assert key not in listed


def test_a_guest_keeps_what_was_followed_after_logging_in(client: TestClient) -> None:
    _join(client)
    _mark(client, TRANSFER, "전과 신청")
    container = client.app.state.container  # type: ignore[attr-defined]
    guest = container.student_repo.get_by_id(client.get("/api/v1/me").json()["student"]["id"])
    member, _ = container.auth_service._enter("kakao-9", "", guest)
    assert container._term_steps.followed(member.id) == [TRANSFER]


def test_the_guide_offers_it_only_where_a_result_follows() -> None:
    offered = {j.key: j.applies_with() for j in journeys()._all if j.applies_with()}
    assert offered == {
        "earn/work": "장학금 신청",
        "major/transfer": "전과 신청",
        "leave/readmit": "재입학 신청",
    }


def _offered(client: TestClient, clock: Clock, theme: str, tab: str) -> dict | None:
    guide = client.app.state.container.guide  # type: ignore[attr-defined]
    return next(s["apply"] for s in guide.situations(theme, None, clock.at) if s["id"] == tab)


def test_the_guide_offers_the_next_notice_only_while_it_is_awaited(
    client: TestClient,
    clock: Clock,
) -> None:
    _stock(client, APPLY)
    assert _offered(client, clock, "earn", "work") is None  # 아직 신청할 수 있다
    clock.at = datetime(2027, 1, 20, 9)
    place = {"key": "earn/work", "step": "장학금 신청", "told": "근로지 공고"}
    assert _offered(client, clock, "earn", "work") == place
    assert _offered(client, clock, "major", "transfer") == {
        "key": "major/transfer",
        "step": "전과 신청",
        "told": "합격자 발표",
    }
    clock.at = datetime(2027, 2, 24, 11)
    _stock(client, PLACE)
    told = _offered(client, clock, "earn", "work")
    assert told is not None and told["told"] == "선발 결과"
    _stock(client, RESULT)
    assert _offered(client, clock, "earn", "work") is None


def _keys(view: dict) -> list[str]:
    return [t["key"] for group in ("now", "waiting", "finished") for t in view[group]]


def _set_applied(client: TestClient, applied: bool) -> None:
    sent = {"applied": applied}
    assert client.put("/api/v1/bookmarks/53740/applied", json=sent).status_code == 200


def test_taking_back_the_application_stops_everything_after_it(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _done(client, "장학금 신청")
    _done(client, "서류제출 및 가구원 동의")
    sent = {"key": WORK, "step": "장학금 신청", "done": False}
    assert WORK not in _keys(client.put("/api/v1/term/steps", json=sent).json())
    _stock(client, PLACE)
    assert _look(client, clock, datetime(2027, 2, 4, 11)) == 0


def test_taking_it_back_on_the_notice_does_the_same(
    client: TestClient,
    sender: FakeSender,
) -> None:
    _done(client, "장학금 신청")
    _save(client, "53740", deadline_label="신청", ends_at="2027-01-07T18:00")
    _set_applied(client, False)
    client.delete("/api/v1/bookmarks/53740")
    assert WORK not in _keys(_view(client))


def test_taking_back_a_later_step_keeps_the_application(
    client: TestClient,
    sender: FakeSender,
) -> None:
    _done(client, "장학금 신청")
    _save(client, "53740", deadline_label="신청", ends_at="2027-01-07T18:00")
    _done(client, "서류제출 및 가구원 동의")
    sent = {"key": WORK, "step": "서류제출 및 가구원 동의", "done": False}
    client.put("/api/v1/term/steps", json=sent)
    client.delete("/api/v1/bookmarks/53740")
    left = _task(_view(client), WORK)
    assert _now_step(left) == "서류제출 및 가구원 동의"


def test_the_usual_tasks_still_follow_my_enrollment(client: TestClient) -> None:
    """휴학 중에 끝낸 복학 신청이 재학으로 바뀐 뒤에 등록금, 수강신청과 겹치지 않는다."""
    _join(client, enrollment="leave")
    _mark(client, "leave/return:2027-1", "복학 신청")
    _join(client, enrollment="enrolled")
    assert "leave/return:2027-1" not in _keys(_view(client))


def _evening(client: TestClient, clock: Clock, at: datetime) -> list[str]:
    """그때의 서버가 하는 그대로 돌고, 가지 않은 알림을 본다."""
    clock.at = at
    upkeep = client.app.state.container.upkeep  # type: ignore[attr-defined]
    upkeep._now = lambda: at.replace(tzinfo=KST)
    upkeep.step()
    return [d.id for d in upkeep.checks(at.replace(tzinfo=KST)) if d.kind == "silent"]


def _night(client: TestClient, clock: Clock, month: int, day: int) -> list[str]:
    """저녁에 기다리던 알림이 밤에도 그대로인지 본다."""
    _evening(client, clock, datetime(2027, month, day, 20, 5))
    return _evening(client, clock, datetime(2027, month, day, 22, 5))


def test_a_day_when_no_device_was_told_is_found(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _apply(client)
    sender.answer = PushResult.FAILED
    _look(client, clock, datetime(2027, 1, 11, 10))
    before = len(sender.sent)
    assert _night(client, clock, 1, 11) == ["silent/53740/3"]
    assert len(sender.sent) == before  # 세기만 하고 보내지 않는다
    [found] = client.app.state.container.upkeep._load()["silent"]  # type: ignore[attr-defined]
    assert found["why"] == "발송 0건"


def test_an_alert_that_went_out_is_not_silent(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _apply(client)
    client.put("/api/v1/push/subscription", json=_body("b"))
    sender.answers["b"] = PushResult.FAILED  # 한 대에라도 갔으면 알림은 돈다
    _look(client, clock, datetime(2027, 1, 11, 10))
    assert _night(client, clock, 1, 11) == []
    assert _night(client, clock, 1, 12) == []  # 보낼 것이 없던 날


def test_who_came_after_the_last_round_was_not_missed(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    """마감 알림은 21시까지만 간다. 그 뒤에 등록하거나 알림을 켠 사람에게는 보낼 차례가 없었다."""
    container = client.app.state.container  # type: ignore[attr-defined]
    with container.db.connection() as conn:
        conn.execute("DELETE FROM push_subscriptions")
    _evening(client, clock, datetime(2027, 1, 4, 20, 5))
    clock.at = datetime(2027, 1, 4, 21, 30)
    _save(client, "53740", deadline_label="신청", ends_at="2027-01-07T18:00")
    with container.db.connection() as conn:
        # 찜은 전에 해 두었고 오늘 밤에 일정에 등록했다. 등록한 때는 어디에도 남지 않는다
        conn.execute("UPDATE bookmarks SET created_at='2026-12-20T00:00:00+00:00'")
    client.put("/api/v1/push/subscription", json=_body())
    night = datetime(2027, 1, 4, 22, 5)
    clock.at = night
    waiting = container.upkeep._alerts.waiting(night.replace(tzinfo=KST))
    assert waiting == ["silent/53740/3"]  # 지금만 보면 못 받은 사람이다
    assert _evening(client, clock, night) == []
    assert _night(client, clock, 1, 6) == ["silent/53740/1"]  # 이틀 뒤에는 저녁부터 기다렸다


def test_a_night_without_the_evening_look_is_not_counted(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    """서버가 저녁에 꺼져 있었으면 누가 기다렸는지 모른다."""
    _apply(client)
    for minute in (40, 55):
        _evening(client, clock, datetime(2027, 1, 11, 20, minute))
    assert _evening(client, clock, datetime(2027, 1, 11, 22, 5)) == []


def test_a_next_notice_nobody_heard_of_is_found(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _apply(client)
    _done(client, "서류제출 및 가구원 동의")
    _evening(client, clock, datetime(2027, 2, 4, 20, 5))
    _stock(client, PLACE)  # 저녁에 본 뒤에 올라왔다. 내일 아침에 보낸다
    assert _evening(client, clock, datetime(2027, 2, 4, 22, 5)) == []
    assert _night(client, clock, 2, 5) == ["silent/p1/-1"]
    _look(client, clock, datetime(2027, 2, 6, 10))
    assert _evening(client, clock, datetime(2027, 2, 6, 11)) == []  # 늦게라도 갔다


def test_an_awaited_notice_is_counted_before_the_wait_is_given_up(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    """48번 실패하면 기다림이 지워져 다시는 셀 수 없다."""
    container = client.app.state.container  # type: ignore[attr-defined]
    with container.db.connection() as conn:
        student = conn.execute("SELECT student_id FROM push_subscriptions").fetchone()[0]
    past = "2026학년도 겨울 해외봉사단 모집"
    watch = Watch(student, "old", series_key(past), "2026-12-20T09:00", "2027-01-05", past)
    container.openings._watches.add(watch)
    _stock(client, _notice("trip", "2027학년도 겨울 해외봉사단 모집", posted="2027-01-05"))
    sender.answer = PushResult.FAILED
    at = datetime(2027, 1, 5, 10)
    container.openings._now = lambda: at.replace(tzinfo=KST)
    container.openings.step()
    assert _night(client, clock, 1, 5) == ["silent/trip/-1"]


def test_a_deadline_alert_that_was_missed_stays_missed(client: TestClient) -> None:
    alerts = client.app.state.container.upkeep._alerts  # type: ignore[attr-defined]
    assert alerts.is_silent(Doubt("silent/p1/1", "silent", "", "", "2027-02-04"))


def _press(client: TestClient, paused: bool, at: datetime) -> None:
    pauses = client.app.state.container.pauses  # type: ignore[attr-defined]
    pauses._now = lambda: at.replace(tzinfo=KST)
    pauses.press(Switch.ALERTS, paused, "시험")


@pytest.mark.parametrize(("resumed", "told"), [(5, 1), (11, 0)], ids=["open", "ended"])
def test_the_next_notice_that_came_while_alerts_were_stopped(
    client: TestClient, clock: Clock, sender: FakeSender, resumed: int, told: int
) -> None:
    """다시 켰을 때 아직 신청할 수 있으면 한 번 알리고, 끝났으면 알리지 않는다."""
    _both_done(client)
    _press(client, True, datetime(2027, 2, 4, 9))
    _stock(client, PLACE)  # 2월 10일 18시까지
    assert _look(client, clock, datetime(2027, 2, 4, 11)) == 0
    _press(client, False, datetime(2027, 2, resumed, 9))
    container = client.app.state.container  # type: ignore[attr-defined]
    container.openings._now = container.follow_ups._now = lambda: datetime(
        2027, 2, resumed, 10, tzinfo=KST
    )
    clock.at = datetime(2027, 2, resumed, 10)
    assert container.follow_ups.step() == told
    assert container.follow_ups.step() == 0 and len(sender.sent) == told


def test_the_real_switch_keeps_a_stopped_night_from_being_a_missed_one(
    client: TestClient,
    clock: Clock,
    sender: FakeSender,
) -> None:
    _apply(client)
    pauses = client.app.state.container.pauses  # type: ignore[attr-defined]
    pauses._now = lambda: clock.at.replace(tzinfo=KST)
    clock.at = datetime(2027, 1, 11, 8)
    pauses.press(Switch.ALERTS, True, "시험")
    assert _look(client, clock, datetime(2027, 1, 11, 10)) == 0
    assert _night(client, clock, 1, 11) == []
    clock.at = datetime(2027, 1, 13, 8)
    pauses.press(Switch.ALERTS, False, "시험")
    assert _night(client, clock, 1, 13) == ["silent/53740/1"]  # 켜 둔 날에 안 간 것은 센다
