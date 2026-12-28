"""찜한 공지의 네 칸, 주를 골라 보는 학식, 짧은 맞는 이유."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.connection import SqliteManager
from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.domain.campus import DailyCafeteriaMenu, MealCorner
from app.domain.meals import closed_line
from app.domain.notice import Notice
from app.domain.recommend import shared_interest
from app.services import cafeteria_service, campus_services
from app.services._sync_support import StreamFetchResult
from tests.support.notices import due, read_notice

SATURDAY = datetime(2026, 12, 26, 15, 0)
CLOSED = "2026년도 2학기 급식 종료"


@pytest.fixture
def app(app, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(campus_services, "_now_kst", lambda: SATURDAY)
    monkeypatch.setattr(cafeteria_service, "_now_kst", lambda: SATURDAY)
    return app


def _notice(uid: str, ends_at: str = "", posted: str = "2026-12-20", **more) -> Notice:
    days = (due("신청", ends_at),) if ends_at else ()
    return read_notice(uid, f"공지 {uid}", *days, posted=posted, board_label="장학", **more)


def _states(client: TestClient) -> dict[str, str]:
    return {i["notice_id"]: i["state"] for i in client.get("/api/v1/bookmarks").json()["items"]}


def test_saved_notices_never_disappear(client: TestClient) -> None:
    repo = client.app.state.container.notice_repo
    late = "2027-01-10T18:00"
    repo.upsert_many([_notice("open", late), _notice("none"), _notice("late", late)])
    client.post("/api/v1/auth/quick-start", json={})
    for uid in ("open", "none", "late"):
        client.post("/api/v1/bookmarks", json={"notice_id": uid})
    assert client.put("/api/v1/bookmarks/late/applied", json={"applied": True}).status_code == 200
    assert _states(client) == {"open": "open", "none": "undated", "late": "applied"}

    after = datetime(2027, 1, 20, 9, 0)
    campus_services._now_kst = lambda: after  # monkeypatch가 끝날 때 되돌린다
    assert _states(client) == {"open": "past", "none": "undated", "late": "applied"}
    client.put("/api/v1/bookmarks/late/applied", json={"applied": False})
    assert _states(client)["late"] == "past"


def test_a_deadline_read_later_moves_the_notice_out_of_undated(client: TestClient) -> None:
    repo = client.app.state.container.notice_repo
    repo.upsert_many([_notice("n")])
    client.post("/api/v1/auth/quick-start", json={})
    client.post("/api/v1/bookmarks", json={"notice_id": "n"})
    assert _states(client) == {"n": "undated"}
    repo.upsert_many([_notice("n", "2027-01-10T18:00")])
    [item] = client.get("/api/v1/bookmarks").json()["items"]
    assert (item["state"], item["is_registered"], item["selected_ends_at"]) == ("open", False, "")
    assert item["notice"]["primary_deadline"]["ends_at"] == "2027-01-10T18:00"


def test_applied_needs_a_saved_notice_and_survives_saving_again(client: TestClient) -> None:
    client.app.state.container.notice_repo.upsert_many([_notice("n", "2027-01-10T18:00")])
    client.post("/api/v1/auth/quick-start", json={})
    assert client.put("/api/v1/bookmarks/n/applied", json={"applied": True}).status_code == 404
    client.post("/api/v1/bookmarks", json={"notice_id": "n"})
    client.put("/api/v1/bookmarks/n/applied", json={"applied": True})
    client.post("/api/v1/bookmarks", json={"notice_id": "n", "deadline_label": "2차"})
    assert _states(client) == {"n": "applied"}
    client.cookies.clear()
    assert client.put("/api/v1/bookmarks/n/applied", json={"applied": True}).status_code == 401


def test_old_databases_get_the_new_column(tmp_path: Path) -> None:
    db = SqliteManager(tmp_path / "old.db")
    db.initialize()
    with db.connection() as conn:
        conn.execute("ALTER TABLE bookmarks DROP COLUMN applied_at")
        conn.execute(
            "INSERT INTO bookmarks (student_id, notice_id, created_at) VALUES ('s','n','c')"
        )
    SqliteManager(tmp_path / "old.db").initialize()
    with db.connection() as conn:
        assert conn.execute("SELECT applied_at FROM bookmarks").fetchone()[0] == ""


def _day(date: str, *items: str) -> DailyCafeteriaMenu:
    corner = MealCorner("함지마루 자율중식", "6,000원", "11:30 ~ 14:00", items)
    return DailyCafeteriaMenu(date, "", (corner,))


def test_weeks_keep_five_days_and_say_why_there_is_no_menu(client: TestClient) -> None:
    campus = client.app.state.container.campus_repo
    campus.replace_meals("2026-12-07", [_day("2026-12-08", "제육볶음", "미역국", "김치")])
    campus.replace_meals(
        "2026-12-14",
        [
            _day("2026-12-14", "비빔밥", "미역국"),
            _day("2026-12-15", CLOSED),
            _day("2026-12-16", CLOSED),
        ],
    )
    now = client.get("/api/v1/meals").json()  # 토요일이라 다음 주를 본다
    assert (now["week"], now["label"]) == ("2026-12-28", "2026년 12월 다섯째 주")
    assert (now["range"], now["notice"], now["prev"]) == ("12.28 ~ 1.1", CLOSED, "2026-12-14")
    assert [d["weekday"] for d in now["days"]] == list("월화수목금")
    assert all(d["corners"] == [] for d in now["days"]) and now["next"] == ""

    last = client.get("/api/v1/meals?week=2026-12-16").json()
    assert (last["week"], last["prev"], last["next"]) == ("2026-12-14", "2026-12-07", "2026-12-28")
    assert last["days"][0]["corners"][0]["items"] == ["비빔밥", "미역국"]
    assert last["days"][1]["corners"] == [] and last["notice"] == CLOSED
    assert client.get("/api/v1/meals?week=nonsense").json()["week"] == "2026-12-28"
    assert client.get("/api/v1/meals?week=2026-12-07").json()["notice"] == ""


def test_menus_are_fetched_twice_a_day_and_old_weeks_are_kept(client: TestClient) -> None:
    container = client.app.state.container
    catch_up = container.catch_up
    clock = [1_798_250_000.0]
    container.politeness._time_fn = lambda: clock[0]
    catch_up._now = lambda: clock[0]
    asked = []
    page = """<table class="tbl-list"><thead><tr><th>구분</th><th><span class="nowDay">월요일</span>
    <span class="nowDate">2026-12-14</span></th></tr></thead><tbody><tr><td><strong
    class="dietTitle">함지마루 자율중식</strong></td>
    <td><pre>비빔밥</pre></td></tr></tbody></table>"""

    def fetch(url: str) -> StreamFetchResult:
        asked.append(url)
        return StreamFetchResult(status="ok", content=page.encode(), content_type="text/html")

    catch_up._fetch = fetch
    container.campus_repo.replace_meals("2026-12-07", [_day("2026-12-07", "돈가스")])
    assert catch_up.look_at_meals() is True
    clock[0] += 3600
    assert catch_up.look_at_meals() is False and len(asked) == 1
    assert set(container.campus_repo.list_meal_weeks()) == {"2026-12-07", "2026-12-14"}


def test_the_reason_names_the_shared_interest() -> None:
    saved = [_notice("a", topics=("창업", "대학생", "경진대회"))]
    rarity = Counter({"창업": 3, "대학생": 90, "경진대회": 8})
    other = replace(_notice("b"), topics=("대학생", "경진대회", "창업"))
    assert shared_interest(other, saved, rarity) == "창업 관심"
    assert shared_interest(replace(other, topics=("대학생",)), saved, rarity) == ""


def _save(client: TestClient, student: str, notice_id: str, applied_at: str = "", end: str = ""):
    from app.domain.student import BookmarkItem

    repo = client.app.state.container.bookmark_repo
    return repo.save(BookmarkItem(student, notice_id, "신청", end, "", "2026-12-20", applied_at))


def test_signing_in_keeps_what_the_guest_marked_as_applied(client: TestClient) -> None:
    from app.domain.student import StudentProfile

    box = client.app.state.container
    box.notice_repo.upsert_many([_notice("both"), _notice("only")])
    guest, member = (StudentProfile(id=i, auth_mode="local") for i in ("stu-guest", "stu-member"))
    for profile in (guest, member):
        box.student_repo.save(profile)
    _save(client, member.id, "both")
    _save(client, guest.id, "both", "2026-12-21T01:00:00+00:00")
    _save(client, guest.id, "only", "2026-12-22T01:00:00+00:00")
    box.auth_service._merge_guest(member, guest)
    kept = {b.notice_id: b.applied_at[:10] for b in box.bookmark_repo.list_for_student(member.id)}
    assert kept == {"both": "2026-12-21", "only": "2026-12-22"}


def test_applied_changes_only_my_own_row_and_keeps_the_first_time(client: TestClient) -> None:
    from app.domain.student import StudentProfile

    box = client.app.state.container
    box.notice_repo.upsert_many([_notice("n")])
    for uid in ("stu-a", "stu-b"):
        box.student_repo.save(StudentProfile(id=uid, auth_mode="local"))
        _save(client, uid, "n")
    assert box.bookmark_repo.set_applied("stu-a", "n", "2026-12-21")
    box.bookmark_repo.set_applied("stu-a", "n", "2026-12-25")
    assert box.bookmark_repo.list_for_student("stu-a")[0].applied_at == "2026-12-21"
    assert box.bookmark_repo.list_for_student("stu-b")[0].applied_at == ""


def test_an_extended_or_late_deadline_is_the_same_everywhere(client: TestClient) -> None:
    """연장된 날은 따라가고, 찜만 한 공지에 나중에 읽힌 마감은 저절로 일정에 들어가지 않는다."""
    repo = client.app.state.container.notice_repo
    repo.upsert_many([_notice("moved", "2026-12-28"), _notice("late")])
    client.post("/api/v1/auth/quick-start", json={})
    picked = [{"label": "신청", "ends_at": "2026-12-28"}]
    client.post("/api/v1/bookmarks", json={"notice_id": "moved", "deadlines": picked})
    client.post("/api/v1/bookmarks", json={"notice_id": "late"})
    repo.upsert_many([_notice("moved", "2027-01-10"), _notice("late", "2027-01-15")])
    items = client.get("/api/v1/bookmarks").json()["items"]
    want = {"moved": "2027-01-10", "late": ""}
    assert {i["notice_id"]: i["selected_ends_at"] for i in items} == want
    saved = client.get("/api/v1/calendar").json()["saved_deadlines"]
    assert {d["notice_id"]: d["ends_at"] for d in saved} == {"moved": "2027-01-10"}
    changed = client.put("/api/v1/bookmarks/late/applied", json={"applied": True}).json()
    assert (changed["bookmark"]["state"], changed["bookmark"]["selected_ends_at"]) == (
        "applied",
        "2027-01-15",
    )


@pytest.mark.parametrize(
    ("items", "closed"),
    [
        (("2026년도 2학기 급식 종료",), True),
        (("2026년도", "2학기", "급식 종료"), True),
        (("★2026년 함지마루 ‘천원의 아침밥’ 운영은 종료되었습니다.★",), True),
        (("한글날 휴무",), True),
        (("토요일 운영 안함",), True),
        (("비빔밥", "재료 소진 시 조기 종료"), False),
        (("제육덮밥 (13:30 배식 종료)",), False),
        (("방학특선 돈가스",), False),
        (("비빔밥", "미역국", "김치"), False),
    ],
)
def test_menus_are_not_mistaken_for_closures(items: tuple[str, ...], closed: bool) -> None:
    corner = MealCorner("함지마루", "", "", items)
    assert bool(closed_line(corner)) is closed


def test_one_day_off_stays_on_that_day(client: TestClient) -> None:
    campus = client.app.state.container.campus_repo
    week = [_day(f"2026-12-{d}", "비빔밥") for d in range(21, 25)] + [
        _day("2026-12-25", "성탄절 휴무")
    ]
    campus.replace_meals("2026-12-21", week)
    last = client.get("/api/v1/meals?week=2026-12-21").json()
    assert last["notice"] == "" and last["days"][4]["note"] == "성탄절 휴무"
    assert client.get("/api/v1/meals").json()["notice"] == ""


def test_term_over_lasts_until_the_next_term_and_ignores_empty_weeks(client: TestClient) -> None:
    campus = client.app.state.container.campus_repo
    campus.replace_meals("2026-12-14", [_day("2026-12-18", CLOSED)])
    campus.replace_meals("2026-12-21", [])
    now = client.get("/api/v1/meals").json()
    assert (now["notice"], now["prev"]) == (CLOSED, "2026-12-14")
    assert client.get("/api/v1/meals?week=2027-02-22").json()["notice"] == CLOSED
    assert client.get("/api/v1/meals?week=2027-03-01").json()["notice"] == ""


def _two_meals(day: str, morning: str, lunch: str) -> DailyCafeteriaMenu:
    rows = (("함지마루 자율중식", "6,000원", "11:30 ~ 14:00", lunch),)
    if morning:
        rows += (("함지마루천원의 아침", "1,000원", "8:30 ~ 9:30", morning),)
    return DailyCafeteriaMenu(day, "", tuple(MealCorner(n, p, t, (x,)) for n, p, t, x in rows))


def test_each_meal_says_why_it_is_closed(client: TestClient) -> None:
    ended = "★2026년 함지마루 ‘천원의 아침밥’ 운영은 종료되었습니다.★"
    campus = client.app.state.container.campus_repo
    campus.replace_meals("2026-12-07", [_two_meals("2026-12-07", "계란죽", "비빔밥")])
    campus.replace_meals(
        "2026-12-14",
        [
            _two_meals("2026-12-14", ended, "비빔밥"),
            _two_meals("2026-12-15", "", "돈가스"),
            _two_meals("2026-12-16", "", CLOSED),
        ],
    )
    morning, lunch = "천원의 아침밥", "자율중식"
    last = client.get("/api/v1/meals?week=2026-12-14").json()
    assert last["rows"] == [
        {"name": morning, "price": "1,000원", "time": "8:30 ~ 9:30"},
        {"name": lunch, "price": "6,000원", "time": "11:30 ~ 14:00"},
    ]
    why = ended.strip("★.")
    assert last["days"][0]["closed"] == {morning: why}
    assert last["days"][0]["corners"][0]["name"] == lunch
    assert last["days"][1]["closed"] == {morning: why}  # 끝났다고 적힌 날 뒤로 이어진다
    assert last["days"][2]["closed"] == last["days"][4]["closed"] == {morning: why, lunch: CLOSED}
    now = client.get("/api/v1/meals").json()  # 표가 없는 방학에도 끼니 줄과 까닭이 남는다
    assert [r["name"] for r in now["rows"]] == [morning, lunch]
    assert all(d["closed"] == {morning: why, lunch: CLOSED} for d in now["days"])
    before = client.get("/api/v1/meals?week=2026-12-07").json()
    assert before["days"][0]["closed"] == before["days"][1]["closed"] == {}
    term = client.get("/api/v1/meals?week=2027-03-01").json()
    assert len(term["rows"]) == 2 and all(d["closed"] == {} for d in term["days"])


def test_going_back_does_not_skip_this_week(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(cafeteria_service, "_now_kst", lambda: datetime(2026, 12, 16, 9, 0))
    campus = client.app.state.container.campus_repo
    for monday in ("2026-12-07", "2026-12-21"):
        campus.replace_meals(monday, [_day(monday, "비빔밥")])
    assert client.get("/api/v1/meals").json()["week"] == "2026-12-14"
    assert client.get("/api/v1/meals?week=2026-12-21").json()["prev"] == "2026-12-14"


def test_the_background_step_asks_for_menus_twice_a_day_and_waits_its_turn(client) -> None:
    box = client.app.state.container
    catch_up, asked = box.catch_up, []
    clock = [datetime.fromisoformat("2026-12-16T06:00:00+09:00").timestamp()]
    box.politeness._time_fn = lambda: clock[0]
    catch_up._now = lambda: clock[0]
    catch_up.look_at_boards = lambda: []
    catch_up._sync.read_waiting = lambda **_: None
    catch_up._fetch = lambda url: (
        asked.append(clock[0])
        or StreamFetchResult(status="ok", content=b"", content_type="text/html")
    )
    catch_up.step()
    assert asked == []  # 7시 전
    clock[0] += 3600
    assert box.politeness.try_acquire_past("www", 30)
    catch_up.step()
    assert asked == []  # 방금 다른 일로 학교 서버에 물었다
    for _ in range(24 * 12):
        clock[0] += 300
        catch_up.step()
    assert len(asked) == 2


def test_past_search_is_paged_and_shows_a_cross_posted_notice_once(client: TestClient) -> None:
    from app.domain.series import PastNotice

    def past(uid: str, title: str, day: int, office: str = "교육지원팀") -> PastNotice:
        return PastNotice(
            id=uid,
            title=title,
            department=office,
            source_url=f"https://www.kw.ac.kr/{uid}",
            posted_at=f"2026-03-{day:02d}",
            series_key="",
        )

    rows = [past(f"p{i}", f"복학 안내 {i}번째", i + 1) for i in range(24)]
    rows += [
        past("same-1", "외국인 학생 복학 신청", 30),
        past("same-2", "외국인 학생 복학 신청", 30, "국제처"),
    ]
    repo = SqlitePastNoticeRepository(client.app.state.container.db)
    repo.add_all(("kw-notice", n) for n in rows)
    first = client.get("/api/v1/notices/past", params={"q": "복학"}).json()
    assert (first["total"], first["page"], first["pages"], len(first["items"])) == (25, 1, 2, 20)
    last = client.get("/api/v1/notices/past", params={"q": "복학", "page": 9}).json()
    assert (last["page"], len(last["items"])) == (2, 5)


def test_putting_a_notice_back_keeps_the_day_i_applied(client: TestClient) -> None:
    client.app.state.container.notice_repo.upsert_many([_notice("n")])
    client.post("/api/v1/auth/quick-start", json={})

    def apply_again(at: str) -> str:
        client.delete("/api/v1/bookmarks/n")
        client.post("/api/v1/bookmarks", json={"notice_id": "n"})
        body = {"applied": True, "at": at}
        return client.put("/api/v1/bookmarks/n/applied", json=body).json()["bookmark"]["applied_at"]

    assert apply_again("2026-12-20T01:00:00+00:00") == "2026-12-20T01:00:00+00:00"
    assert not apply_again("2999-01-01T00:00:00+00:00").startswith("2999")
    plain = client.put("/api/v1/bookmarks/n/applied", json={"applied": True})
    assert plain.status_code == 200
    bad = {"applied": True, "at": "어제"}
    assert client.put("/api/v1/bookmarks/n/applied", json=bad).status_code == 422


def test_copies_of_a_notice_are_saved_as_one(client: TestClient) -> None:
    """교수학습센터의 글과 학과가 옮긴 글을 따로 찜했던 학생에게도 한 장으로 보인다."""
    services = client.app.state.container
    title = "2026 학생 AI 활용사례 공모전"
    first = replace(_notice("center", posted="2026-12-10"), title=title)
    moved = replace(_notice("dept", "2027-01-10T18:00"), title=f"[교수학습센터] {title}")
    services.notice_repo.upsert_many([first])
    client.post("/api/v1/auth/quick-start", json={})
    client.post("/api/v1/bookmarks", json={"notice_id": "center"})
    services.notice_repo.upsert_many([moved])

    [card] = client.get("/api/v1/notices").json()["items"]
    assert (card["id"], card["bookmarked"]) == ("dept", True)
    client.post("/api/v1/bookmarks", json={"notice_id": "dept"})
    assert _states(client) == {"dept": "open"}

    client.put("/api/v1/bookmarks/dept/applied", json={"applied": True})
    assert _states(client) == {"dept": "applied"}
    client.delete("/api/v1/bookmarks/dept")
    assert _states(client) == {}


def test_copies_saved_before_are_shown_once_and_leave_together(client: TestClient) -> None:
    repo = client.app.state.container.notice_repo
    repo.upsert_many([_notice("a", "2027-01-10T18:00"), _notice("b", "2027-01-10T18:00")])
    client.post("/api/v1/auth/quick-start", json={})
    for uid in ("a", "b"):
        client.post("/api/v1/bookmarks", json={"notice_id": uid})
    assert len(_states(client)) == 2
    same = [
        replace(_notice(i, "2027-01-10T18:00"), title="국립세계문자박물관 기자단 모집")
        for i in ("a", "b")
    ]
    repo.upsert_many(same)
    client.put("/api/v1/bookmarks/b/applied", json={"applied": True})
    assert list(_states(client).values()) == ["applied"]
    assert len(client.get("/api/v1/calendar").json()["saved_deadlines"]) == 1
    client.delete("/api/v1/bookmarks/a")
    assert _states(client) == {}


def test_a_copy_written_differently_is_still_saved_and_keeps_the_first_day(client: TestClient):
    """같은 마감을 한쪽은 날짜만, 한쪽은 시각까지 적는다."""
    repo = client.app.state.container.notice_repo
    repo.upsert_many([_notice("a", "2027-01-10"), _notice("b", "2027-01-10T17:00")])
    client.post("/api/v1/auth/quick-start", json={})
    for uid, day in (("a", "2026-12-01T00:00:00+00:00"), ("b", "2026-12-10T00:00:00+00:00")):
        client.post("/api/v1/bookmarks", json={"notice_id": uid})
        client.put(f"/api/v1/bookmarks/{uid}/applied", json={"applied": True, "at": day})
    title = "국립세계문자박물관 기자단 모집"
    both = [_notice("a", "2027-01-10"), _notice("b", "2027-01-10T17:00")]
    repo.upsert_many([replace(n, title=title) for n in both])

    assert [n["bookmarked"] for n in client.get("/api/v1/notices").json()["items"]] == [True]
    for uid in ("a", "b"):
        client.put(f"/api/v1/bookmarks/{uid}/applied", json={"applied": True})
        [saved] = client.get("/api/v1/bookmarks").json()["items"]
        assert saved["applied_at"].startswith("2026-12-01")

    # 어느 사본에서 다시 찜해도 하나이고 신청한 날은 남는다
    client.post("/api/v1/bookmarks", json={"notice_id": "b"})
    [saved] = client.get("/api/v1/bookmarks").json()["items"]
    # 어느 사본이 앞에 서는지는 찜한 때(초)에 달려 있다
    assert {saved["notice_id"], *saved["copy_ids"]} == {"a", "b"}
    assert saved["applied_at"][:10] == "2026-12-01"
    assert client.get("/api/v1/notices/a").json()["bookmarked"] is True
