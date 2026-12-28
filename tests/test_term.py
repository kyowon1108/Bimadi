"""`내 일정`의 이번 학기 할 일. 어디까지 했는지, 지금 할 것이 무엇인지, 끝낸 때를 어디에 적는지."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.domain.notice import Notice
from app.domain.periods import Period
from app.domain.student import PickedDeadline
from app.domain.term import Term
from app.domain.term_task import TUITION_PAYMENT_NOTICE, Standing, TaskStep, TaskSteps
from app.services.past_service import PastNoticeService
from tests.support.notices import due as _due, read_notice as _notice, store as _stock
from tests.support.people import join as _join, register as _register, save as _save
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


@pytest.fixture
def client(term_client: TestClient) -> TestClient:
    return term_client


LEAVE = _notice(
    "53853",
    "2027학년도 1학기 휴학 일정 및 절차 안내 공고",
    _due("창업휴학 방문 신청", "2027-01-22", "2027-01-18"),
    _due("일반휴학(연기) 신청", "2027-02-26T23:59", "2027-02-10T00:00"),
    _due("군입휴학 인터넷 신청", "2027-03-22", "2026-12-22"),
)
TALK = _notice("t1", "수강신청 프로그램 해외 접속 차단 안내")


def _applied(client: TestClient, notice_id: str) -> str:
    items = client.get("/api/v1/bookmarks").json()["items"]
    return next(i["applied_at"] for i in items if i["notice_id"] == notice_id)


@pytest.mark.parametrize(
    ("day", "term", "title"),
    [
        (date(2026, 10, 31), "2026-2", "2026년 2학기"),
        (date(2026, 11, 1), "2027-1", "2027년 1학기"),
        (date(2027, 4, 30), "2027-1", "2027년 1학기"),
        (date(2027, 5, 1), "2027-2", "2027년 2학기"),
    ],
)
def test_a_term_starts_when_its_first_application_opens(day: date, term: str, title: str) -> None:
    found = Term.at(day)
    assert (found.id, found.title) == (term, title)
    assert found.starts_on <= day.isoformat() <= found.ends_on


def _step(title: str, *, days: tuple[str, str] | None = None, done: bool = False, over=False):
    period = Period(*days) if days else None
    return TaskStep(title, period=period, done_at="2026-12-21" if done else "", is_over=over)


NOW = "2027-02-05T10:00"


@pytest.mark.parametrize(
    ("steps", "current", "standing"),
    [
        # 준비는 했든 안 했든 기한이 열린 것이 지금 할 일이다
        ([_step("준비"), _step("신청", days=("2027-02-01", "2027-02-09"))], 1, Standing.NOW),
        ([_step("준비"), _step("신청", days=("2027-02-18", "2027-02-19"))], 0, Standing.WAITING),
        ([_step("신청", done=True), _step("심사"), _step("확인")], 1, Standing.WAITING),
        ([_step("신청", done=True), _step("확인", done=True)], -1, Standing.FINISHED),
        # 신청을 놓치면 심사와 결과도 기다릴 것이 없다
        ([_step("신청", over=True), _step("심사"), _step("확인")], 1, Standing.GONE),
        # 뒤 단계의 날이 지나면 날이 없는 준비 단계도 지난 것이다
        (
            [
                _step("준비"),
                _step("신청", over=True),
                _step("정정", days=("2027-03-02", "2027-03-08")),
            ],
            2,
            Standing.WAITING,
        ),
        # 먼저 열리는 뒤 단계(예비군)를 끝냈어도 앞 단계(등록)의 날이 남았으면 그것이 다음이다
        (
            [
                _step("복학", done=True),
                _step("등록", days=("2027-02-15", "2027-02-26")),
                _step("예비군", done=True),
            ],
            1,
            Standing.WAITING,
        ),
    ],
)
def test_the_step_to_do_now(steps: list[TaskStep], current: int, standing: Standing) -> None:
    found = TaskSteps(tuple(steps), NOW)
    assert (found.current(), found.standing()) == (current, standing)


def test_everyone_starts_with_paying_and_registering(client: TestClient) -> None:
    _stock(client, ENROLL)
    guest = _view(client)
    assert guest["term"]["title"] == "2027년 1학기"
    assert [t["title"] for t in guest["waiting"]] == ["등록금 납부", "수강신청"]
    assert guest["now"] == []  # 국가장학금은 공지도 예상도 없으면 할 말이 없다
    _stock(client, SCHOLARSHIP)
    assert [(t["title"], t["is_mine"]) for t in _view(client)["now"]] == [("국가장학금", False)]
    _join(client, grade=3)
    steps = [s["title"] for s in _task(_view(client), "enroll/apply:2027-1")["steps"]]
    assert "1학년 신청" not in steps and "2~4학년 신청" in steps
    client.put("/api/v1/me/profile", json={"enrollment": "leave"})
    assert [t["title"] for t in _view(client)["waiting"]] == ["복학"]


def test_a_saved_notice_brings_its_whole_procedure(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP, CONTEST)
    _join(client)
    _save(client, "53720")
    _save(client, "c1")
    national, contest = _view(client)["now"]
    assert (national["key"], _now_step(national)) == (NATIONAL, FIRST)
    assert [s["title"] for s in national["steps"]] == [
        FIRST,
        PAPERS,
    ]  # 심사와 결과는 할 일이 아니다
    assert (national["saved_ids"], contest["saved_ids"]) == (["53720"], ["c1"])
    assert national["steps"][0]["url"].startswith("https://www.kosaf.go.kr")
    assert (contest["key"], contest["title"]) == ("notice:c1", "캠퍼스 사진 공모전")
    assert [s["title"] for s in contest["steps"]] == ["신청"]


def test_finishing_a_step_moves_to_the_next_and_can_be_undone(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP)
    _join(client)
    _save(client, "53720")
    after = _task(_mark(client, NATIONAL, FIRST).json(), NATIONAL)
    assert _now_step(after) == PAPERS and after["steps"][0]["done_at"]
    assert (
        _applied(client, "53720") == after["steps"][0]["done_at"]
    )  # 찜의 `신청 완료`와 같은 사실이다
    assert client.app.state.container._term_steps.done(_who(client)) == {}  # type: ignore[attr-defined]

    finished = _mark(client, NATIONAL, PAPERS).json()
    assert finished["now"] == [] and [t["key"] for t in finished["finished"]] == [NATIONAL]

    back = _task(_mark(client, NATIONAL, PAPERS, done=False).json(), NATIONAL)
    assert _now_step(back) == PAPERS
    first = after["steps"][0]["done_at"]
    assert _mark(client, NATIONAL, FIRST, done=False).status_code == 200
    assert _applied(client, "53720") == ""
    again = _mark(client, NATIONAL, FIRST, at="2026-12-20T03:00:00+00:00").json()
    assert _task(again, NATIONAL)["steps"][0]["done_at"] == "2026-12-20T03:00:00+00:00" != first


def _who(client: TestClient) -> str:
    return client.get("/api/v1/me").json()["student"]["id"]


def test_what_was_done_on_the_saved_page_shows_here(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP, CONTEST)
    _join(client)
    for uid in ("53720", "c1"):
        _save(client, uid)
        assert client.put(f"/api/v1/bookmarks/{uid}/applied", json={"applied": True}).is_success
    view = _view(client)
    assert _now_step(_task(view, NATIONAL)) == PAPERS
    assert [t["key"] for t in view["finished"]] == ["notice:c1"]
    assert (view["done"], view["total"]) == (1, 4)
    assert _mark(client, "notice:c1", "신청", done=False).json()["done"] == 0
    assert _applied(client, "c1") == ""


def test_saving_the_notice_later_keeps_the_day_it_was_done(
    client: TestClient, clock: Clock
) -> None:
    clock.at = datetime(2027, 2, 18, 11)
    _stock(client, ENROLL)
    _join(client)
    key, step = "enroll/apply:2027-1", "2~4학년 신청"
    done_at = _task(_mark(client, key, step).json(), key)["steps"][0]["done_at"]
    assert done_at
    _save(client, "53891", deadline_label="2~4학년 신청", ends_at="2027-02-18T15:00")
    assert _applied(client, "53891") == done_at
    assert client.app.state.container._term_steps.done(_who(client)) == {}  # type: ignore[attr-defined]
    assert _task(_view(client), key)["steps"][0]["done_at"] == done_at


def test_a_saved_notice_without_a_deadline_is_not_a_task(client: TestClient) -> None:
    _stock(client, TALK)
    _join(client)
    before = _view(client)
    _save(client, "t1")
    client.put("/api/v1/bookmarks/t1/applied", json={"applied": True})
    assert _view(client) == before


@pytest.mark.parametrize(
    ("notice", "label", "ends_at", "key", "step"),
    [
        (LEAVE, "일반휴학(연기) 신청", "2027-02-26T23:59", "leave/leave:2027-1", "휴학 신청"),
        (LEAVE, "창업휴학 방문 신청", "2027-01-22", "notice:53853", "창업휴학 방문 신청"),
        (LEAVE, "군입휴학 인터넷 신청", "2027-03-22", "leave/army:2027-1", "군휴학 신청"),
        (ENROLL, "수강포기 신청", "2027-03-22T17:00", "notice:53891", "수강포기 신청"),
        (
            ENROLL,
            "추가 수강신청(이후 복학·미신청자)",
            "2027-02-26T15:00",
            "notice:53891",
            "추가 수강신청(이후 복학, 미신청자)",
        ),
    ],
)
def test_a_saved_deadline_lands_on_its_own_step(
    client: TestClient, notice: Notice, label: str, ends_at: str, key: str, step: str
) -> None:
    _stock(client, notice)
    _join(client)
    _save(client, notice.id, deadline_label=label, ends_at=ends_at)
    client.put(f"/api/v1/bookmarks/{notice.id}/applied", json={"applied": True})
    done = [
        (t["key"], s["title"])
        for group in ("now", "waiting", "finished")
        for t in _view(client)[group]
        for s in t["steps"]
        if s["done_at"]
    ]
    assert done == [(key, step)]


PAPERS_DUE = {"deadline_label": "서류제출 및 가구원 동의", "ends_at": "2027-01-14T18:00"}


def _done_at(client: TestClient) -> list[str]:
    return [s["done_at"] for s in _task(_view(client), NATIONAL)["steps"][:2]]


def test_choosing_another_deadline_keeps_each_step(client: TestClient) -> None:
    """다음 마감을 골랐는데 그것이 끝난 것이 되면 알림이 가지 않는다."""
    _stock(client, SCHOLARSHIP)
    _join(client)
    _save(client, "53720")
    first = "2026-12-20T03:00:00+00:00"
    _mark(client, NATIONAL, FIRST, at=first)
    _save(client, "53720", **PAPERS_DUE)
    assert _done_at(client) == [first, ""] and _applied(client, "53720") == first
    _mark(client, NATIONAL, PAPERS)
    second = _done_at(client)[1]
    assert _done_at(client) == [first, second] and second
    _save(client, "53720", deadline_label="1차 신청", ends_at="2027-01-07T18:00")
    assert _done_at(client) == [first, second] and _applied(client, "53720") == first


def test_each_registered_deadline_of_a_notice_is_its_own_step(client: TestClient) -> None:
    """가이드에 없는 공모전도 신청하고 나면 작품 제출이 할 일로 남는다."""
    _stock(client, CONTEST)
    _join(client)
    _register(client, CONTEST, "신청", "작품 제출")
    contest = _task(_view(client), "notice:c1")
    assert [s["title"] for s in contest["steps"]] == ["신청", "작품 제출"]
    left = _task(_mark(client, "notice:c1", "신청").json(), "notice:c1")
    assert (left["standing"], _now_step(left)) == ("now", "작품 제출")
    finished = _task(_mark(client, "notice:c1", "작품 제출").json(), "notice:c1")
    assert finished["standing"] == "finished"
    back = _task(_mark(client, "notice:c1", "작품 제출", done=False).json(), "notice:c1")
    assert (_now_step(back), bool(back["steps"][0]["done_at"])) == ("작품 제출", True)


def test_taking_the_notice_out_keeps_what_was_done(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP)
    _join(client)
    _save(client, "53720")
    _mark(client, NATIONAL, FIRST)
    _mark(client, NATIONAL, PAPERS)
    before = _done_at(client)
    removed = client.delete("/api/v1/bookmarks/53720").json()["bookmark"]
    assert removed["applied_at"] == before[0]
    _save(client, "53720")
    assert _done_at(client) == before and _applied(client, "53720") == before[0]
    assert _mark(client, NATIONAL, FIRST, done=False).is_success
    assert _done_at(client)[0] == ""


def test_joining_a_guest_puts_the_day_on_the_saved_notice(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP)
    container = client.app.state.container  # type: ignore[attr-defined]
    _join(client)
    member, _ = container.auth_service._enter("kakao-1", "", None)
    container.term.save(member, "53720", [PickedDeadline("1차 신청", "2027-01-07T18:00")])
    _mark(client, NATIONAL, FIRST)
    guest = container.student_repo.get_by_id(_who(client))
    joined, _ = container.auth_service._enter("kakao-1", "", guest)
    [saved] = container.schedule_service.list_bookmarks(joined)
    assert saved["applied_at"] and container._term_steps.done(joined.id) == {}


def test_getting_ready_is_not_finishing(client: TestClient, clock: Clock) -> None:
    _stock(client, LEAVE)
    _join(client)
    _save(client, "53853", deadline_label="일반휴학(연기) 신청", ends_at="2027-02-26T23:59")
    assert _mark(client, "leave/leave:2027-1", "도서 반납 및 연체료 납부").is_success
    clock.at = datetime(2027, 4, 1, 9)
    view = _view(client)
    assert (view["done"], view["finished"]) == (0, [])


def test_a_day_no_clock_can_hold_is_refused(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP)
    _join(client)
    _save(client, "53720")
    old = "0001-01-01T00:00:00+09:00"
    assert _mark(client, NATIONAL, FIRST, at=old).status_code == 422
    sent = {"applied": True, "at": old}
    assert client.put("/api/v1/bookmarks/53720/applied", json=sent).status_code == 422


def test_only_what_everyone_must_do_is_a_todo(client: TestClient) -> None:
    """대출은 몇 사람만 하고, 납부 확인과 수강정정은 하지 않아도 된다. 가이드에는 모두 있다."""
    _stock(client, ENROLL)
    _join(client)
    steps = {t["title"]: [s["title"] for s in t["steps"]] for t in _view(client)["waiting"]}
    assert steps == {
        "등록금 납부": ["등록금 납부"],
        "수강신청": ["2~4학년 신청"],
    }
    assert _mark(client, "tuition/pay:2027-1", "납부 확인").status_code == 404
    told = client.get("/api/v1/themes/tuition").json()["situations"]
    assert "납부 확인" in [s["title"] for t in told if t["id"] == "pay" for s in t["steps"]]


def test_a_missed_or_old_thing_is_not_listed(client: TestClient, clock: Clock) -> None:
    old = _notice(
        "old",
        "2026학년도 2학기 국가장학금 1차 신청 안내",
        _due("1차 신청", "2026-06-20T18:00"),
        posted="2026-05-20",
    )
    _stock(client, SCHOLARSHIP, old)
    _join(client)
    _save(client, "old")
    client.put("/api/v1/bookmarks/old/applied", json={"applied": True})
    assert all(t["key"] != NATIONAL for t in _view(client)["waiting"])
    clock.at = datetime(2027, 1, 15, 9)
    view = _view(client)  # 등록하지 않은 일은 지나면 묻지도 않는다
    assert NATIONAL not in {t["key"] for g in ("now", "waiting", "finished") for t in view[g]}


def test_the_next_terms_day_is_not_this_terms(client: TestClient, clock: Clock) -> None:
    """등록이 끝난 4월에 8월의 등록을 기다리는 것으로 보이지 않는다."""
    _join(client)
    clock.at = datetime(2027, 3, 20, 9)
    assert _view(client)["total"] == 0
    clock.at = datetime(2027, 5, 2, 9)
    later = _view(client)
    assert later["term"]["id"] == "2027-2"
    assert _task(later, "tuition/pay:2027-2")["next"]["starts_on"] == "2027-08-17"


def test_the_bell_points_to_what_can_be_told(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    coming = {
        "id": "w1",
        "name": "국가근로장학금 희망근로기관 신청",
        "kind": "usual",
        "department": "학생복지팀",
        "starts_on": "2027-02-02",
    }
    monkeypatch.setattr(PastNoticeService, "upcoming", lambda *_, **__: {"items": [coming]})
    work = _notice(
        "53740",
        "2027년도 1학기 국가근로장학금 학생 신청기간 안내",
        _due("신청", "2027-01-07T18:00"),
    )
    _stock(client, ENROLL, work)
    _join(client)
    _save(client, "53740")
    view = _mark(client, "earn/work:2027-1", "장학금 신청").json()
    assert _task(view, "earn/work:2027-1")["bell"] is None  # 신청한 사람에게는 저절로 알린다
    register = _task(view, "enroll/apply:2027-1")["bell"]
    assert (register["kind"], register["notice"]["id"]) == ("save", "53891")
    assert register["deadline"]["ends_at"] == "2027-02-18T15:00"
    assert _task(view, "tuition/pay:2027-1")["bell"] is None  # 학사일정뿐이라 알릴 길이 없다


def test_a_watched_notice_waits_with_the_others(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    coming = {
        "id": "w2",
        "name": "행복기숙사(빛솔재) 입사자 모집",
        "kind": "usual",
        "department": "학생복지팀",
        "starts_on": "2027-01-06",
    }
    monkeypatch.setattr(PastNoticeService, "upcoming", lambda *_, **__: {"items": [coming]})
    _join(client)
    container = client.app.state.container  # type: ignore[attr-defined]
    monkeypatch.setattr(container.openings, "ids_of", lambda _: ["w2"])
    first = _view(client)["waiting"][0]
    assert (first["key"], first["kind"], first["coming"]) == ("coming:w2", "coming", coming)


@pytest.mark.parametrize(
    ("key", "step"),
    [
        ("tuition/national:2026-2", FIRST),
        ("tuition/national:2027-1", "없는 단계"),
        ("없는/상황:2027-1", FIRST),
        ("notice:없는공지", "신청"),
        ("coming:w1", "신청"),
        ("이상한 열쇠", "신청"),
    ],
)
def test_only_this_terms_steps_can_be_marked(client: TestClient, key: str, step: str) -> None:
    assert _mark(client, NATIONAL, FIRST).status_code == 401
    _join(client)
    assert _mark(client, key, step).status_code == 404


def test_the_record_follows_the_person_and_leaves_with_them(client: TestClient) -> None:
    _stock(client, SCHOLARSHIP)
    _join(client)
    _mark(client, NATIONAL, PAPERS)
    container = client.app.state.container  # type: ignore[attr-defined]
    guest = container.student_repo.get_by_id(_who(client))
    member, _ = container.auth_service._enter("kakao-1", "", guest)
    assert (NATIONAL, PAPERS) in container._term_steps.done(member.id)
    assert container._term_steps.done(guest.id) == {}
    container.auth_service.delete_account(member)
    assert container._term_steps.done(member.id) == {}


def test_a_step_left_behind_keeps_the_task_open(client: TestClient, clock: Clock) -> None:
    """휴학을 신청했어도 도서를 반납하지 않으면 처리되지 않는다. 신청 기간이 지나면 함께 끝난다."""
    _stock(client, LEAVE)
    _join(client)
    _save(client, "53853", deadline_label="일반휴학(연기) 신청", ends_at="2027-02-26T23:59")
    clock.at = datetime(2027, 2, 12, 9)
    key = "leave/leave:2027-1"
    left = _task(_mark(client, key, "휴학 신청").json(), key)
    assert (left["standing"], _now_step(left)) == ("waiting", "도서 반납 및 연체료 납부")
    clock.at = datetime(2027, 3, 2, 9)
    assert _task(_view(client), key)["standing"] == "finished"


def test_an_undated_step_says_roughly_when(client: TestClient) -> None:
    work = _notice(
        "53740",
        "2027년도 1학기 국가근로장학금 학생 신청기간 안내",
        _due("신청", "2027-01-07T18:00"),
    )
    _stock(client, work)
    _join(client)
    _save(client, "53740")
    steps = {s["title"]: s["when_text"] for s in _task(_view(client), "earn/work:2027-1")["steps"]}
    assert steps["근로지 신청"] == "공고 예정"


def test_the_college_day_the_student_picked_is_the_day(client: TestClient) -> None:
    """학과를 모르는 손님이 2월 19일을 골라 찜했으면 18일을 보이지 않는다."""
    split = _notice(
        "53891",
        "2027학년도 1학기 수강신청 공고",
        _due("2~4학년(공과대학)", "2027-02-18T15:00", "2027-02-18T10:00"),
        _due("2~4학년(자연과학대학)", "2027-02-19T15:00", "2027-02-19T10:00"),
    )
    _stock(client, split)
    _join(client, department="")
    key = "enroll/apply:2027-1"
    assert len(_task(_view(client), key)["steps"][0]["when"]["parts"]) == 2
    _save(client, "53891", deadline_label="2~4학년(자연과학대학)", ends_at="2027-02-19T15:00")
    when = _task(_view(client), key)["steps"][0]["when"]
    assert (when["starts_at"], when["ends_at"], when["parts"]) == (
        "2027-02-19T10:00",
        "2027-02-19T15:00",
        [],
    )


def test_the_picked_day_does_not_turn_into_anothers_once_it_has_passed(
    client: TestClient, clock: Clock
) -> None:
    """18일을 골랐는데 그날이 지나면 19일(다른 단과대학)을 보이지 않는다."""
    split = _notice(
        "53891",
        "2027학년도 1학기 수강신청 공고",
        _due("2~4학년(공과대학)", "2027-02-18T15:00", "2027-02-18T10:00"),
        _due("2~4학년(자연과학대학)", "2027-02-19T15:00", "2027-02-19T10:00"),
    )
    _stock(client, split)
    _join(client, department="")
    _save(client, "53891", deadline_label="2~4학년(공과대학)", ends_at="2027-02-18T15:00")
    key = "enroll/apply:2027-1"
    clock.at = datetime(2027, 2, 18, 12)
    assert _task(_view(client), key)["standing"] == "now"
    _mark(client, key, "2~4학년 신청")
    clock.at = datetime(2027, 2, 18, 16)
    assert _task(_view(client), key)["standing"] == "finished"


def test_a_returning_student_can_finish(client: TestClient, clock: Clock) -> None:
    """예비군 신고는 병역을 마친 사람만 한다. 할 일에 두면 나머지는 끝나지 않는다."""
    _join(client, enrollment="leave")
    key = "leave/return:2027-1"
    steps = [s["title"] for s in _task(_view(client), key)["steps"]]
    assert "예비군 신고" not in steps
    for step in steps:
        assert _mark(client, key, step).is_success
    assert _task(_view(client), key)["standing"] == "finished"


def test_a_registered_notice_step_carries_its_external_apply_url(client: TestClient) -> None:
    with_form = _notice(
        "f1",
        "광운 창업 아이디어 경진대회 참가자 모집",
        _due("참가 신청", "2027-01-19T18:00"),
        apply_url="https://forms.gle/kwu-startup",
    )
    _stock(client, with_form, CONTEST)
    _join(client)
    _save(client, "f1")
    _save(client, "c1")
    view = _view(client)
    assert _task(view, "notice:f1")["steps"][0]["url"] == "https://forms.gle/kwu-startup"
    assert _task(view, "notice:c1")["steps"][0]["url"] == ""


def test_following_tuition_awaits_announcement_and_links_posted_notice(
    client: TestClient,
) -> None:
    key = "tuition/pay:2027-1"
    assert client.put("/api/v1/term/follow", json={"key": key, "follow": True}).status_code == 401
    _join(client)
    assert _task(_view(client), key)["notice"] is None
    assert _task(_view(client), key)["is_mine"] is False

    res = client.put("/api/v1/term/follow", json={"key": key, "follow": True})
    assert res.status_code == 200
    assert _task(res.json(), key)["is_mine"] is True

    container = client.app.state.container  # type: ignore[attr-defined]
    student = container.student_repo.get_by_id(_who(client))
    assert student is not None
    assert [b.name for b in container.term.awaiting(student)] == ["등록금 납부"]

    posted = _notice("53910", "2027학년도 1학기 재학생 등록금 납부 안내", posted="2027-02-03")
    _stock(client, posted)
    assert _task(_view(client), key)["notice"]["id"] == "53910"

    unfollowed = client.put("/api/v1/term/follow", json={"key": key, "follow": False}).json()
    assert _task(unfollowed, key)["is_mine"] is False
    assert _task(unfollowed, key)["is_followed"] is False
    assert list(container.term.awaiting(student)) == []
    bad = {"key": "없는/일:2027-1", "follow": True}
    assert client.put("/api/v1/term/follow", json=bad).status_code == 404


@pytest.mark.parametrize(
    ("title", "is_mine"),
    [  # 2024~2026년에 실제로 올라온 제목
        ("2026-1학기 재학생 등록금 납부 안내", True),
        ("2026-1학기 재학생 등록금 2차 납부 안내", True),
        ("2025학년도 2학기 재학생 등록금 2차 납부 안내", True),
        ("[안내] 2026학년도 1학기 재학생 등록금 납부 및 분할납부 안내", True),
        ("2025-2학기 재학생 등록금 분할 납부 안내~(8/21(목))", False),
        ("2026학년도 1학기 등록금 분할납부 공지입니다.", False),
        ("[학사] 2026학년도 2학기 등록금 납부 안내<정규학기 및 연구학기>", False),
        ("2026학년도 후기 대학원 신(편)입학 추가모집 합격자 발표 및 등록금 납부 안내", False),
        ("2026학년도 1학기 학부 외국인 신·편입학 합격자 등록금 추가 납부 안내", False),
        ("2027학년도 1학기 정시모집 최초합격자 등록금 납부 안내", False),
        ("2026년 2학기 통영시 대학생 등록금 전액 지원사업 안내", False),
        ("등록금심의위원회 결과 (인상률 2.72%)", False),
    ],
)
def test_only_the_tuition_notice_for_enrolled_students_counts(title: str, is_mine: bool) -> None:
    assert TUITION_PAYMENT_NOTICE.matches(title) is is_mine


def test_follow_only_allows_awaitable_guides_and_keeps_done_clean(
    client: TestClient,
) -> None:
    _join(client)
    container = client.app.state.container  # type: ignore[attr-defined]
    uid = _who(client)

    # 알림을 기다릴 수 없는 수강신청은 구독할 수 없다
    not_followable = client.put(
        "/api/v1/term/follow", json={"key": "enroll/apply:2027-1", "follow": True}
    )
    assert not_followable.status_code == 404

    # 등록금 납부를 구독해도 완료 기록(done)에 내부 표식(__follow__)이 섞이지 않는다
    key = "tuition/pay:2027-1"
    res = client.put("/api/v1/term/follow", json={"key": key, "follow": True})
    assert res.status_code == 200
    assert _task(res.json(), key)["is_followed"] is True
    assert container._term_steps.done(uid) == {}
    assert key in container._term_steps.followed_since(uid)


def test_tuition_follow_does_not_pick_installment_or_graduate_notices(
    client: TestClient,
) -> None:
    _join(client)
    key = "tuition/pay:2027-1"
    client.put("/api/v1/term/follow", json={"key": key, "follow": True})
    real = _notice("t-real", "2027학년도 1학기 재학생 등록금 납부 안내", posted="2027-02-01")
    installment = _notice(
        "t-inst", "2027학년도 1학기 등록금 분할납부 신청 안내", posted="2027-02-05"
    )
    grad = _notice(
        "t-grad",
        "2027학년도 전기 대학원 신(편)입학 정시모집 합격자 발표 및 입학금, 등록금 납부 안내",
        posted="2027-02-10",
    )
    _stock(client, real, installment, grad)
    tuition = _task(_view(client), key)
    assert tuition["notice"]["id"] == "t-real"
    assert tuition["is_followed"] is True


def test_term_view_does_not_call_get_detail_for_registered_notices(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    f1 = _notice(
        "f1",
        "대회 1 참가자 모집",
        _due("참가 신청", "2027-01-19T18:00"),
        apply_url="https://forms.gle/one",
    )
    f2 = _notice(
        "f2",
        "대회 2 참가자 모집",
        _due("참가 신청", "2027-01-20T18:00"),
    )
    _stock(client, f1, f2)
    _join(client)
    _save(client, "f1")
    _save(client, "f2")

    container = client.app.state.container  # type: ignore[attr-defined]
    calls: list[str] = []
    orig = container.term._feed.get_detail

    def spy(notice_id: str, profile: object) -> object:
        calls.append(notice_id)
        return orig(notice_id, profile)

    monkeypatch.setattr(container.term._feed, "get_detail", spy)
    view = _view(client)
    assert _task(view, "notice:f1")["steps"][0]["url"] == "https://forms.gle/one"
    assert _task(view, "notice:f2")["steps"][0]["url"] == ""
    assert calls == []
