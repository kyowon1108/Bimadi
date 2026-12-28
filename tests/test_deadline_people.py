"""공지를 다시 읽어 이름과 날이 달라져도, 등록한 마감은 남의 날이 되지 않는다."""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import datetime
from itertools import permutations
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.domain.notice import DeadlineSpec
from app.domain.student import PickedDeadline
from tests.support.mixed import mixed_reading
from tests.support.notices import due, read_notice, store
from tests.support.people import join, register, student
from tests.support.push import FakeSender, device_body, remind_at
from tests.support.term import Clock, view

pytestmark = pytest.mark.today("2026-12-28")

NOW = datetime(2026, 12, 28, 15)
TITLE = "2027학년도 1학기 수강신청 공고"
SOME = "인공지능융합대학, 공과대학, 인문사회과학대학, 경영대학"
REST = "전자정보공과대학, 자연과학대학, 정책법학대학, 참빛인재대학"
SOME_END, REST_END, FIRST_END = "2027-02-18T15:00", "2027-02-19T15:00", "2027-02-22T15:00"


def _enroll(some: str, rest: str, first: str) -> tuple[DeadlineSpec, ...]:
    return (
        due(some, SOME_END, "2027-02-18T10:00", quote=f"2. 18.(목) 10:00~15:00 | {SOME}"),
        due(rest, REST_END, "2027-02-19T10:00", quote=f"2. 19.(금) 10:00~15:00 | {REST}"),
        due(first, FIRST_END, "2027-02-22T10:00", quote="2. 22.(월) 10:00~15:00 | 1학년"),
        due("전체 재학생 수강 정정", "2027-03-08T17:00", "2027-03-02T10:00"),
        due("수강포기 신청", "2027-03-22T17:00", "2027-03-16T09:00"),
    )


# 공지 53891을 다시 읽을 때마다 실제로 붙은 이름
READINGS = (
    _enroll("2~4학년(인융·공과·인문사회·경영)", "2~4학년(전정·자연·정책법·참빛)", "1학년"),
    _enroll("2~4·건축5학년 신청", "2~4학년 신청", "1학년 수강신청"),
    _enroll(
        "2~4학년(인공지능융합·공과·인문사회과학·경영대) 수강신청",
        "2~4학년(전자정보공과·자연과학·정책법학·참빛인재대) 수강신청",
        "1학년(신입생·재학생·복학생) 수강신청",
    ),
    _enroll(
        "인공지능융합, 공과, 인문사회과학, 경영대 2~4학년(건축학과 5학년) 수강신청",
        "전자정보공과, 자연과학, 정책법학, 참빛인재대 2~4학년(건축학과 5학년) 수강신청",
        "1학년(신입생, 재학생, 복학생) 수강신청",
    ),
)
LATEST = READINGS[-1]


def _read_as(
    picks: list[PickedDeadline], days: tuple[DeadlineSpec, ...], title: str = TITLE
) -> list[tuple[str, str] | None]:
    found = read_notice("53891", title, *days).deadlines_of(picks, NOW)
    return [(d.label, d.ends_at) if d else None for _, d in found]


def test_a_day_of_unknown_people_is_not_moved_to_some_colleges() -> None:
    pick = PickedDeadline("2~4학년 수강신청", REST_END)
    assert _read_as([pick], LATEST) == [(pick.label, pick.ends_at)]


@pytest.mark.parametrize(("was", "now"), list(permutations(READINGS, 2)))
def test_real_readings_keep_the_day(
    was: tuple[DeadlineSpec, ...], now: tuple[DeadlineSpec, ...]
) -> None:
    """실제로 붙었던 이름끼리는 어떻게 바뀌어도 등록한 날이 그대로다."""
    picks = [PickedDeadline(d.label, d.ends_at) for d in was]
    assert [at and at[1] for at in _read_as(picks, now)] == [d.ends_at for d in was]


@pytest.mark.parametrize("now", [READINGS[0], READINGS[2], READINGS[3]])
def test_a_named_day_follows_its_colleges_to_a_new_date(now: tuple[DeadlineSpec, ...]) -> None:
    """이름에 단과대학이 있으면 두 날이 서로 바뀌어도 제 단과대학을 따라간다."""
    some, rest, *others = now
    swapped = (replace(some, ends_at=REST_END), replace(rest, ends_at=SOME_END), *others)
    for was in (READINGS[0], READINGS[2], READINGS[3]):
        picks = [PickedDeadline(d.label, d.ends_at) for d in was[:2]]
        assert [at and at[1] for at in _read_as(picks, swapped)] == [REST_END, SOME_END]


def test_the_same_name_for_other_colleges_is_not_the_same_day() -> None:
    """`2~4학년 신청`이 이번에는 다른 단과대학의 날에 붙었다."""
    some, rest, *others = READINGS[1]
    crossed = replace(some, label=rest.label), replace(rest, label=some.label), *others
    pick = PickedDeadline(rest.label, REST_END)
    assert _read_as([pick], crossed) == [(rest.label, REST_END)]


@pytest.mark.parametrize(
    ("label", "now"),
    [
        ("신청", "외국인 신청"),
        ("복학생 신청", "신청"),
        ("신청", "2~4학년 신청"),
        ("1학년 신청", "2~4학년 신청"),
        ("공과대학 신청", "경영대학 신청"),
        ("소프트웨어학부 신청", "신청"),
    ],
)
def test_a_day_for_some_people_is_not_a_day_for_all(label: str, now: str) -> None:
    pick = PickedDeadline(label, "2027-01-20T18:00")
    for end in ("2027-01-20T18:00", "2027-01-20", "2027-01-25T18:00"):
        assert _read_as([pick], (due(now, end),), "모집 안내") == [(label, pick.ends_at)]


def test_days_joined_into_one_are_one() -> None:
    """갈렸던 두 날이 모두를 위한 하루로 합쳐졌다."""
    joined = due(f"2~4학년({SOME})", SOME_END, quote=SOME)
    picks = [PickedDeadline("2~4학년(공과대학)", SOME_END)]
    assert _read_as(picks, (joined,)) == [(joined.label, SOME_END)]


@pytest.mark.parametrize("days", READINGS)
@pytest.mark.parametrize(
    ("department", "grade"), [("건축학과", 3), ("건축학과", 5), ("화학공학과", 3)]
)
def test_the_fifth_year_in_brackets_does_not_give_the_other_day(
    days: tuple[DeadlineSpec, ...], department: str, grade: int
) -> None:
    """원문은 건축학과 5학년도 제 단과대학의 날에 신청한다고 적었다. 두 날의 이름에 모두 적혀 있어도
    공과대학의 날은 하루다.
    """
    me = student(department=department, college="공과대학", grade=grade)
    notice = read_notice("53891", TITLE, *days, due("전체 학생 수강신청", "2027-02-23T15:00"))
    own = notice.primary_deadline_for(NOW, me)
    after = notice.primary_deadline_for(datetime(2027, 2, 18, 16), me)
    assert own and own.ends_at == SOME_END
    assert after and after.ends_at == "2027-02-23T15:00"


def test_a_day_only_for_the_fifth_year_is_theirs() -> None:
    """괄호가 아니라 이름으로 부른 날은 그 학년의 날이다."""
    days = (
        due("2~4학년 신청", SOME_END, quote="2~4학년"),
        due("건축학과 5학년 신청", REST_END, quote="건축학과 5학년"),
    )
    me = student(department="건축학과", college="공과대학", grade=5)
    own = read_notice("53891", TITLE, *days).primary_deadline_for(NOW, me)
    assert own and own.ends_at == REST_END


@pytest.mark.parametrize("now", [READINGS[0], READINGS[2], READINGS[3]])
def test_a_renamed_day_keeps_when_it_opens(now: tuple[DeadlineSpec, ...]) -> None:
    """이름만 자세해져 옮기지 않은 등록도, 같은 때에 끝나는 날의 여는 시각은 안다."""
    picks = [PickedDeadline(d.label, d.ends_at) for d in READINGS[1][:2]]
    found = read_notice("53891", TITLE, *now).deadlines_of(picks, NOW)
    assert [d and (d.label, d.starts_at, d.ends_at) for _, d in found] == [
        ("2~4·건축5학년 신청", "2027-02-18T10:00", SOME_END),
        ("2~4학년 신청", "2027-02-19T10:00", REST_END),
    ]


@pytest.mark.parametrize(
    ("label", "others"),
    [
        # 다른 사람들의 날이 우연히 같은 때에 끝난다
        ("1학년 신청", [("2~4학년 신청", "2027-02-10T10:00")]),
        ("신청", [("외국인 신청", "2027-02-10T10:00")]),
        ("공과대학 신청", [("경영대학 신청", "2027-02-10T10:00")]),
        # 여는 때가 서로 다르면 어느 것인지 모른다
        (
            "2~4학년 신청",
            [
                ("공과대 2~4학년 신청", "2027-02-10T10:00"),
                ("경영대 2~4학년 신청", "2027-02-18T10:00"),
            ],
        ),
    ],
)
def test_when_it_opens_is_not_borrowed_from_others(
    label: str, others: list[tuple[str, str]]
) -> None:
    days = [due(name, SOME_END, starts) for name, starts in others]
    found = read_notice("n", "모집 안내", *days).deadlines_of(
        [PickedDeadline(label, SOME_END)], NOW
    )
    assert [d and (d.label, d.starts_at) for _, d in found] == [(label, None)]


# ── 마구 섞어도 늘 참이어야 하는 것 ──────────────────────────────────────


@pytest.mark.parametrize("seed", range(40))
def test_no_shuffle_moves_a_pick_to_other_people(seed: int) -> None:
    rng = random.Random(seed)
    for _ in range(50):
        was, now = mixed_reading(rng), mixed_reading(rng)
        mine = rng.sample(was, rng.randint(1, 3))
        picks = [PickedDeadline(m.spec.label, m.spec.ends_at) for m in mine]
        found = _read_as(picks, tuple(d.spec for d in now))
        for one, pick, at in zip(mine, picks, found, strict=True):
            its_own = {
                (d.spec.label, d.spec.ends_at)
                for d in now
                if one.colleges <= d.colleges and one.grades == d.grades
            }
            # 사라지는 것은 다른 등록과 한 날로 합쳐졌을 때뿐이다
            assert at in its_own | {(pick.label, pick.ends_at)} or (
                at is None and its_own & set(found)
            ), (pick, at, now)


# ── 옮기지 않은 등록이 화면과 알림에서 어떻게 되나 ─────────────────────────


@pytest.fixture
def client(term_client: TestClient) -> TestClient:
    return term_client


def _turn_on(client: TestClient, sender: FakeSender) -> None:
    """알림을 켠다. 켰다는 알림은 지워 둔다."""
    assert client.put("/api/v1/push/subscription", json=device_body()).status_code == 200
    sender.sent.clear()


def _saved(client: TestClient, notice_id: str) -> list[dict[str, Any]]:
    items = client.get("/api/v1/bookmarks").json()["items"]
    return next(i for i in items if i["notice_id"] == notice_id)["deadlines"]


def _enrolled(client: TestClient, days: tuple[DeadlineSpec, ...], *names: str) -> None:
    notice = read_notice("53891", TITLE, *days)
    store(client, notice)
    register(client, notice, *names)


def test_a_day_left_as_it_was_stays_everywhere(client: TestClient, clock: Clock) -> None:
    join(client, department="전자공학과")
    _enrolled(client, (due("2~4학년 수강신청", REST_END),), "2~4학년 수강신청")
    store(client, read_notice("53891", TITLE, *LATEST))
    [mine] = _saved(client, "53891")
    assert (mine["label"], mine["ends_at"]) == ("2~4학년 수강신청", REST_END)
    assert (mine["state"], mine["done_at"]) == ("open", "")
    [on_calendar] = client.get("/api/v1/calendar").json()["saved_deadlines"]
    assert (on_calendar["label"], on_calendar["ends_at"]) == ("2~4학년 수강신청", REST_END)
    whens = [s["when"]["ends_at"] for t in view(client)["now"] for s in t["steps"] if s["when"]]
    waits = [t["next"]["ends_at"] for t in view(client)["waiting"] if t["next"]]
    assert REST_END in whens + waits
    file = client.get("/api/v1/calendar.ics").text
    assert "DTSTART:20270219T010000Z" in file and "DTEND:20270219T060000Z" in file


@pytest.mark.parametrize("end", [REST_END, "2027-02-20", "2027-02-20T00:00"])
def test_a_day_left_as_it_was_is_told_on_its_own_day(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch, end: str
) -> None:
    """지금 공지에 그날 끝나는 마감이 없어도 등록한 날의 사흘 전과 하루 전에 한 번씩 간다."""
    join(client, department="전자공학과")
    _turn_on(client, sender)
    _enrolled(client, (due("2~4학년 수강신청", end),), "2~4학년 수강신청")
    late = tuple(
        replace(d, ends_at=d.ends_at.replace("2027-02-19", "2027-02-25"), starts_at=None)
        for d in LATEST
    )
    store(client, read_notice("53891", TITLE, *late))
    last = 20 if end == "2027-02-20" else 19
    told = {
        day: remind_at(client, monkeypatch, f"2027-02-{day}T09:30") for day in range(14, last + 2)
    }
    assert told == {day: int(day in (last - 3, last - 1)) for day in told}


def test_a_renamed_enrollment_is_told_as_an_opening(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    """12월에 `2~4학년 신청`으로 등록했다. 이름이 자세해져도 `3일 뒤 신청`이다."""
    join(client, department="전자공학과")
    _turn_on(client, sender)
    _enrolled(client, READINGS[1], "2~4학년 신청")
    store(client, read_notice("53891", TITLE, *LATEST))
    [mine] = _saved(client, "53891")
    assert (mine["starts_at"], mine["ends_at"]) == ("2027-02-19T10:00", REST_END)
    for day in ("16", "18"):
        assert remind_at(client, monkeypatch, f"2027-02-{day}T09:30") == 1
    assert [m.title for _, m in sender.sent] == ["3일 뒤 신청", "내일 신청"]


def test_choosing_my_college_takes_the_place_of_the_unknown_day(client: TestClient) -> None:
    """창에는 옮기지 못한 등록이 체크되지 않은 채 제 단과대학의 날이 보인다. 고르면 하나다."""
    join(client, department="전자공학과")
    _enrolled(client, READINGS[1], "2~4학년 신청", "수강포기 신청")
    store(client, read_notice("53891", TITLE, *LATEST))
    kept = [{"label": d["label"], "ends_at": d["ends_at"]} for d in _saved(client, "53891")]
    chosen = {"label": LATEST[1].label, "ends_at": REST_END}
    sent = {"notice_id": "53891", "deadlines": [chosen, *kept]}
    assert client.post("/api/v1/bookmarks", json=sent).status_code == 200
    labels = [d["label"] for d in _saved(client, "53891")]
    assert labels == [LATEST[1].label, "수강포기 신청"]


# 공지 53720을 다시 읽을 때마다 실제로 붙은 이름
NATIONAL = (
    (
        due("신청", "2027-01-07T18:00", "2026-11-24T09:00"),
        due("서류·가구원 동의", "2027-01-14T18:00", "2026-11-24T09:00", "document"),
        due("복학(우선감면)", "2027-02-01"),
    ),
    (
        due("1차 신청", "2027-01-07T18:00", "2026-11-24T09:00"),
        due("서류제출 및 가구원 동의", "2027-01-14T18:00", "2026-11-24T09:00", "document"),
        due("우선감면 희망 복학생 복학 신청", "2027-02-01"),
        due("최신화", "2027-04-28"),
    ),
)


@pytest.mark.parametrize("was", NATIONAL)
@pytest.mark.parametrize("now", NATIONAL)
def test_the_national_scholarship_is_told_twice_however_it_is_read(
    client: TestClient,
    sender: FakeSender,
    monkeypatch: pytest.MonkeyPatch,
    was: tuple[DeadlineSpec, ...],
    now: tuple[DeadlineSpec, ...],
) -> None:
    """1월 7일 마감은 4일과 6일에 한 번씩이다. 그사이 공지를 다시 읽어도 또 가지 않는다."""
    title = "2027학년도 1학기 국가장학금 1차 신청 안내"
    join(client)
    _turn_on(client, sender)
    store(client, notice := read_notice("53720", title, *was))
    register(client, notice, was[0].label)
    told: dict[str, int] = {}
    for day in range(2, 9):
        for clock_at, days in (("09:10", now), ("12:00", was), ("18:30", now)):
            store(client, read_notice("53720", title, *days))
            moment = f"2027-01-{day:02}T{clock_at}"
            told[moment] = remind_at(client, monkeypatch, moment)
    assert [at for at, n in told.items() if n] == ["2027-01-04T09:10", "2027-01-06T09:10"]
    assert [m.title for _, m in sender.sent] == ["3일 뒤 마감", "내일 마감"]
