"""배포하지 않고 공지 하나를 바로잡는다: 다시 읽기, 고침 넣기와 지우기."""

from __future__ import annotations

import copy
import itertools
import json
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.adapters.ai import llm_analyzers
from app.adapters.ai.fix_folder import MOST_AT_ONCE, MOST_BYTES
from app.adapters.ai.ready_readings import reading_key
from app.adapters.crawler.board_parsers import RawNoticeListItem
from app.adapters.crawler.politeness_gate import DEFAULT_DAILY_CAPS, FIX_FILES_A_DAY
from app.adapters.db.collection_repository import SqliteCollectionLog
from app.container import AppContainer
from app.domain.notice import Notice
from app.services import notice_fixes, sync_service
from app.services._sync_support import StreamFetchResult
from tests.support.people import visit
from tests.support.push import FakeSender, device_body, remind_at

pytestmark = pytest.mark.today("2026-12-28")

API = "/api/v1/admin"
HOST = "https://biz.kw.ac.kr"
VIEW = f"{HOST}/community/notice.php?BoardMode=view&UID="
NINE = datetime(2026, 12, 28, 0, tzinfo=UTC).timestamp()  # 한국 시각 아침 9시
BODY = "신청기간: 2027. 1. 4. ~ 1. 15. 서류 보완: 2027. 1. 20.까지 평점 3.0 이상인 재학생"
RIGHT, WRONG = ("2027-01-15", "신청기간: 2027. 1. 4. ~ 1. 15."), ("2027-01-20", "2027. 1. 20.까지")


def _answer(day: str, quote: str) -> dict[str, Any]:
    rule = {"text": "평점 3.0 이상 재학생", "quote": "평점 3.0 이상인 재학생", "source": "body"}
    rule |= {"role": "must", "about": "other", "values": [], "when": "unsure", "program": ""}
    end = {"label": "신청", "kind": "apply", "starts_at": "", "ends_at": day, "time_zone": ""}
    end |= {"is_dept_priority": False, "source": "body", "evidence_quote": quote}
    empty = ("benefit_text", "eligibility_summary", "ended_quote")
    return {
        "is_spam": False,
        "poster_number": 0,
        "topics": ["장학금"],
        "purpose": "money",
        "summary": f"{day}까지 받습니다",
        "apply_method": "신청서 제출",
        "programs": [],
        "conditions": [rule],
        "duties": [],
        "deadlines": [end],
        **dict.fromkeys(empty, ""),
    }


class Desk:
    """학교, AI, 시계를 흉내 낸 서버와 그 관리자."""

    def __init__(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        self.client = client
        self.app: AppContainer = client.app.state.container  # type: ignore[attr-defined]
        self.pages: dict[str, str] = {}
        self.asked = Counter[str]()
        self.says = WRONG
        self.now = NINE
        self.connect(self.app, monkeypatch)

    def connect(self, app: AppContainer, monkeypatch: pytest.MonkeyPatch) -> None:
        self.app, sync = app, app.sync_service
        app.politeness._time_fn, app.politeness._sleep_fn = lambda: self.now, self._wait
        app.fixes._now = lambda: datetime.fromtimestamp(self.now, UTC)
        monkeypatch.setattr(sync_service.time, "time", lambda: self.now)
        monkeypatch.setattr(sync, "_now_utc", lambda: datetime.fromtimestamp(self.now, UTC))
        monkeypatch.setattr(sync, "_due_for_another_look", lambda now: [])
        monkeypatch.setattr(sync_service, "stream_validated_url", self._school)
        monkeypatch.setattr(llm_analyzers, "AI_SECOND_LOOK", False)
        create = SimpleNamespace(create=self._ai)
        app.analyzer._claude._client = SimpleNamespace(beta=SimpleNamespace(messages=create))

    def _wait(self, seconds: float) -> None:
        self.now += seconds

    def _school(self, *, url: str, politeness, asset: bool = False, **_: object):
        server = self.app.sync_service._guard.server_group(HOST)
        ok, why = politeness.try_acquire(server, asset=asset)
        if not ok:
            return StreamFetchResult("politeness", reason=why)
        self.asked["학교"] += 1
        content = self.pages.get(url, "첨부의 글").encode()
        return StreamFetchResult("ok", reason="ok", content=content, content_type="text/html")

    def _ai(self, **_: object) -> SimpleNamespace:
        self.asked["AI"] += 1
        told = json.dumps(_answer(*self.says), ensure_ascii=False)
        block = SimpleNamespace(type="text", text=told)
        return SimpleNamespace(stop_reason="end_turn", content=[block])

    def post(
        self, uid: str, body: str = BODY, *, title: str = "장학생 모집", files: int = 0
    ) -> None:
        links = "".join(f'<a href="{HOST}/file/{uid}{n}.txt">요강{n}.txt</a>' for n in range(files))
        page = f'<div class="view_con"><p>{body}</p></div><div class="view_file">{links}</div>'
        self.pages[VIEW + uid] = page
        today = date(2026, 12, 28).isoformat()
        item = RawNoticeListItem(
            uid, "dept-biz", "경영학부", "경영학부", "", title, VIEW + uid, today, today
        )
        self.app.sync_service.save_listed([item], fresh=True)

    def turn(self, times: int = 2) -> Counter[str]:
        before = self.asked.copy()
        for _ in range(times):
            self.now += 61
            self.app.sync_service.read_waiting(since="2020-01-01")
        return self.asked - before

    def notice(self, uid: str = "n1") -> Notice:
        found = self.app.notice_repo.get_by_id(uid)
        assert found is not None
        return found

    def ends(self, uid: str = "n1") -> list[str]:
        return [d.ends_at for d in self.notice(uid).deadlines]

    def row(self, uid: str = "n1", says: tuple[str, str] = RIGHT, **more: Any) -> dict[str, Any]:
        n = self.notice(uid)
        row = {"key": reading_key(n.title, n.posted_at), "answer": _answer(*says)}
        row |= {"mark": self.app.sync_service.stored_mark(n)}
        return row | {"days": 1, "rules": 1, "duties": 0, "pays": False, "why": "읽기 오류"} | more

    def put(self, *rows: dict[str, Any], name: str = "one", confirm: bool = False) -> dict:
        reply = self.client.put(f"{API}/fixes/{name}", json=rows, params={"confirm": int(confirm)})
        assert reply.status_code == 200, reply.text
        return reply.json()

    def see(self, uid: str = "n1") -> dict[str, Any]:
        return self.client.get(f"{API}/notices/{uid}").json()

    @property
    def fixes(self) -> dict[str, tuple[str, str]]:
        items = self.client.get(f"{API}/fixes").json()["items"]
        return {i["notice_id"] or i["name"]: (i["state"], i["why"]) for i in items}


@pytest.fixture
def settings() -> dict[str, str]:
    return {"ADMIN_TOKEN": "owner", "ANTHROPIC_API_KEY": "x"}


@pytest.fixture
def browser() -> dict[str, Any]:
    return {"headers": {"X-Admin-Token": "owner"}}


@pytest.fixture
def desk(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Desk:
    made = Desk(client, monkeypatch)
    made.post("n1")
    assert made.turn() == {"학교": 1, "AI": 1}
    assert made.ends() == ["2027-01-20"]
    return made


@pytest.fixture(params=[True, False], ids=["몰아 읽는 기간", "그 뒤"])
def any_day(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if not request.param:
        monkeypatch.setattr(llm_analyzers, "AI_BACKFILL_UNTIL", date(2026, 12, 1))


# ── 고침 ────────────────────────────────────────────────────────────────


def test_a_fix_goes_in_without_asking_anyone_and_comes_out(desk: Desk, any_day: None) -> None:
    assert desk.put(desk.row()) == {
        "used": 1,
        "waiting": 0,
        "rejected": [],
        "needs_confirm": None,
        "renamed": [],
    }
    assert desk.ends() == ["2027-01-15"]  # 다음 바퀴를 기다리지 않는다
    assert desk.fixes == {"n1": ("used", "읽기 오류")}
    seen = desk.see()
    assert (seen["read_by"], seen["can_reread"], seen["reread"]) == ("fix", False, None)
    fix = seen["fix"]
    assert (fix["name"], fix["state"], fix["why"], fix["count"]) == ("one", "used", "읽기 오류", 1)
    assert seen["values"]["deadlines"][0]["ends_at"] == "2027-01-15"
    assert seen["before"]["deadlines"][0]["ends_at"] == "2027-01-20"
    # 넣은 것을 되풀이하지 않는다
    revision = desk.app.notice_repo.revision()
    assert desk.turn(6) == {} and desk.app.notice_repo.revision() == revision

    assert desk.client.delete(f"{API}/fixes/one?all=1").json() == {"ok": True}
    seen = desk.see()
    assert seen["values"]["deadlines"][0]["ends_at"] == "2027-01-20"
    assert (seen["read_by"], seen["fix"], seen["before"]) == ("ai", None, None)
    assert seen["can_reread"] and desk.turn(4) == {}
    assert desk.client.delete(f"{API}/fixes/one?all=1").status_code == 404


def test_a_fix_waits_while_another_notice_is_being_read(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(notice_fixes, "WAIT_S", 0.01)
    with desk.app.sync_service._sync_lock:
        desk.put(desk.row())
        assert desk.fixes == {"n1": ("waiting", "읽기 오류")}
    assert desk.turn(1) == {} and desk.ends() == ["2027-01-15"]
    with desk.app.sync_service._sync_lock:
        desk.client.delete(f"{API}/fixes/one?all=1")
        seen = desk.see()
        assert (seen["reread"], seen["fix"]) == ("queued", None)  # 아직 되돌아가지 않았다
    assert desk.turn(1) == {} and desk.ends() == ["2027-01-20"]
    assert desk.see()["reread"] is None


def test_a_fix_survives_a_restart(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    desk.put(desk.row())
    desk.turn(1)
    desk.connect(AppContainer(desk.app.config), monkeypatch)
    assert desk.turn(6) == {} and desk.ends() == ["2027-01-15"]


def test_a_fix_is_not_used_after_the_school_edits_the_page(desk: Desk) -> None:
    """학교가 마감을 늘렸다. 고침은 저절로 물러나고 새 원문을 읽는다."""
    desk.put(desk.row())
    desk.turn(1)
    desk.says = ("2027-01-22", "~ 1. 22.")
    desk.post("n1", BODY.replace("1. 15.", "1. 22."), title="[연장] 장학생 모집")
    assert desk.turn() == {"학교": 1, "AI": 1}
    assert desk.ends() == ["2027-01-22"]
    seen = desk.see()
    assert (seen["read_by"], seen["before"]) == ("ai", None)


@pytest.mark.parametrize("goes_first", [True, False], ids=["넣은 뒤 바뀜", "바뀐 뒤 넣음"])
def test_an_old_fix_says_it_is_stale(desk: Desk, goes_first: bool) -> None:
    """제목은 그대로이고 본문만 바뀌었다."""
    row = desk.row()
    if goes_first:
        desk.put(row)
        desk.turn(1)
    desk.pages[VIEW + "n1"] = desk.pages[VIEW + "n1"].replace("1. 15.", "1. 22.")
    desk.says = ("2027-01-22", "~ 1. 22.")
    desk.app.notice_repo.reread_pages(["n1"])
    assert desk.turn() == {"학교": 1, "AI": 1}
    if not goes_first:
        found = desk.put(row)
        assert found["used"] == 0 and "원문이 바뀌어" in found["rejected"][0]["why"]
    assert desk.turn(4) == {} and desk.ends() == ["2027-01-22"]
    assert desk.see()["fix"]["state"] == "stale"
    [doubt] = [i for i in desk.client.get(f"{API}/notices").json()["items"] if i["id"] == "n1"]
    assert "원문이 바뀌어 이 고침을 쓰지 않습니다" in doubt["reasons"][0]
    # 낡은 고침을 지워도 지금 값은 그대로다
    desk.client.delete(f"{API}/fixes/one?all=1")
    assert desk.turn(2) == {} and desk.ends() == ["2027-01-22"]


def test_a_value_not_in_the_page_is_refused_and_the_old_one_stays(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    made_up = desk.row(says=("2027-02-28", "2027. 2. 28.까지"))
    why = "원문에서 찾지 못한 값이 있습니다: 1개"
    found = desk.put(made_up)
    assert (found["used"], found["rejected"]) == (0, [{"key": made_up["key"], "why": why}])
    assert desk.turn(4) == {} and desk.ends() == ["2027-01-20"]
    assert desk.fixes == {"n1": ("rejected", why)}
    desk.connect(AppContainer(desk.app.config), monkeypatch)
    assert desk.turn(4) == {} and desk.ends() == ["2027-01-20"]


def _spoiled(row: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {**row, "answer": {**row["answer"], **changes}}


def test_the_counts_written_in_the_row_are_not_trusted(desk: Desk) -> None:
    """통과할 수를 0으로 적어 있던 마감을 지우지 못한다. 하나라도 떨어지면 그 줄을 쓰지 않는다."""
    made_up = _answer("2027-03-03", "2027. 3. 3.까지")["deadlines"]
    for deadlines in (made_up, _answer(*RIGHT)["deadlines"] + made_up):
        found = desk.put(_spoiled(desk.row(days=0, rules=0), deadlines=deadlines))
        assert found["used"] == 0
        assert found["rejected"][0]["why"] == "원문에서 찾지 못한 값이 있습니다: 1개"
        assert desk.turn(2) == {} and desk.ends() == ["2027-01-20"]
    # 적은 수가 많아도 답이 맞으면 들어간다
    assert desk.put(desk.row(days=9, rules=9))["used"] == 1


@pytest.mark.parametrize(
    ("changes", "missing"),
    [
        ({"summary": "3월 3일까지 신청하세요"}, "3월 3일"),
        ({"summary": "1.4~1.16에 신청하세요"}, "1.16"),
        ({"apply_method": "02-940-1234로 전화"}, "02-940-1234"),
    ],
)
def test_days_and_numbers_shown_to_students_must_be_in_the_page(
    desk: Desk, changes: dict[str, str], missing: str
) -> None:
    found = desk.put(_spoiled(desk.row(), **changes))
    why = f"요약이나 신청 방법에 원문에 없는 것이 있습니다: {missing}"
    assert (found["used"], found["rejected"][0]["why"]) == (0, why)
    assert desk.turn(2) == {} and "2027-01-20까지" in desk.notice().summary


def test_a_fix_cannot_hide_a_notice(desk: Desk) -> None:
    """숨긴 공지는 고침을 지워도 돌아오지 않는다."""
    found = desk.put(_spoiled(desk.row(), is_spam=True))
    assert "숨기는 고침" in found["rejected"][0]["why"]
    assert desk.turn(2) == {} and not desk.notice().is_ad


@pytest.mark.parametrize("has_files", [False, True])
def test_a_fix_that_renames_a_deadline_is_told(desk: Desk, has_files: bool) -> None:
    """이름도 때도 바뀌면 등록한 학생이 따라가지 못한다. 막지는 않고 알려 주기만 한다."""
    desk.post("n2", files=int(has_files), title="인턴 모집")
    desk.turn()
    if has_files:
        with desk.app.db.connection() as conn:
            conn.execute("DELETE FROM analysis_cache")
    row = desk.row("n2")
    renamed = [{**row["answer"]["deadlines"][0], "label": "서류 접수"}]
    found = desk.put(_spoiled(row, deadlines=renamed))
    assert found["used"] + found["waiting"] == 1
    assert found["renamed"] == [{"notice_id": "n2", "title": "인턴 모집", "names": ["신청"]}]
    same_day = [{**renamed[0], "ends_at": "2027-01-20", "evidence_quote": WRONG[1]}]
    assert desk.put(_spoiled(desk.row(), deadlines=same_day), name="two")["renamed"] == []


def test_a_fix_for_unseen_files_waits_and_never_asks_the_ai(desk: Desk) -> None:
    """첨부의 글이 우리에게 없다. 학교에 받는 차례가 오면 그때 견준다."""
    desk.post("n2", files=1, title="인턴 모집")
    assert desk.turn() == {"학교": 2, "AI": 1}
    with desk.app.db.connection() as conn:
        conn.execute("DELETE FROM analysis_cache")
    bad = desk.row("n2", ("2027-02-28", "2027. 2. 28.까지"))
    assert desk.put(bad)["waiting"] == 1
    assert desk.fixes["n2"] == ("waiting", "원문을 받은 뒤 견줍니다.")
    assert desk.see("n2")["fix"]["count"] == 0  # 지워도 바뀌는 공지가 없다
    assert desk.turn(6) == {"학교": 1}
    assert desk.fixes["n2"][0] == "rejected" and desk.ends("n2") == ["2027-01-20"]
    # 바르게 고쳐 다시 넣으면 받아 둔 것으로 견준다
    assert desk.put(desk.row("n2"))["used"] == 1
    assert desk.turn(1) == {} and desk.ends("n2") == ["2027-01-15"]


class _Busy:
    """본부처럼 다른 일에 떼어 둔 자리로 하루가 찬 서버. 첨부의 글은 모두 잊었다."""

    def __init__(self, desk: Desk, *uids: str, files: int = 1) -> None:
        self.desk, self.gate = desk, desk.app.politeness
        self.server = desk.app.sync_service._guard.server_group(HOST)
        for uid in uids:
            desk.post(uid, files=files, title=f"인턴 모집 {uid}")
            desk.turn()
        with desk.app.db.connection() as conn:
            conn.execute("DELETE FROM analysis_cache")
        while self.gate.has_reread_room({self.server: 1}):
            self.gate.count_new(self.server)

    @property
    def used(self) -> int:
        return SqliteCollectionLog(self.desk.app.db).gates()[self.server].used


def test_a_fix_does_not_wait_for_seats_kept_for_other_work(desk: Desk) -> None:
    busy = _Busy(desk, "n2", "n3")
    desk.app.notice_repo.reread_pages(["n3"])
    before = busy.used
    assert desk.turn(6) == {}  # 고침이 아닌 다시 읽기는 전처럼 기다린다
    assert desk.put(desk.row("n2"))["waiting"] == 1
    assert desk.turn(6) == {"학교": 1}
    assert desk.fixes["n2"][0] == "used" and desk.ends("n2") == ["2027-01-15"]
    assert busy.used == before + 1  # 관리자 화면의 횟수에 보인다


def test_dozens_of_fixes_are_fetched_one_by_one_and_only_so_many_a_day(desk: Desk) -> None:
    """한도를 다 쓴 날에도 정한 수까지만 받는다. 한 바퀴에 공지 하나다."""
    uids = [f"m{n}" for n in range(FIX_FILES_A_DAY + 5)]
    busy = _Busy(desk, *uids)
    while busy.used < DEFAULT_DAILY_CAPS[busy.server]:
        busy.gate.count_new(busy.server)
    full = busy.used
    desk.put(*(desk.row(uid) for uid in uids), confirm=True)
    turns = [desk.turn(1) for _ in range(40)]
    assert max(t["학교"] for t in turns) == 1 and not any(t["AI"] for t in turns)
    assert sum(t["학교"] for t in turns) == FIX_FILES_A_DAY
    assert busy.used == full + FIX_FILES_A_DAY
    states = Counter(state for state, _ in desk.fixes.values())
    assert states == {"used": FIX_FILES_A_DAY, "waiting": 5}
    desk.now += 86400  # 다음 날 나머지를 받는다
    assert desk.turn(20)["학교"] == 5
    assert {state for state, _ in desk.fixes.values()} == {"used"}


def test_a_fix_with_more_files_than_the_day_allows_is_not_begun(desk: Desk) -> None:
    """반만 받으면 받은 것까지 버린다."""
    busy = _Busy(desk, "n2", files=2)
    for _ in range(FIX_FILES_A_DAY - 1):
        busy.gate.count_reread(busy.server, for_fix=True)
    desk.put(desk.row("n2"))
    assert desk.turn(6) == {} and desk.fixes["n2"][0] == "waiting"


def test_a_fix_rests_when_the_school_refuses(desk: Desk) -> None:
    busy = _Busy(desk, "n2")
    busy.gate.record_block(busy.server, hard=True)
    desk.put(desk.row("n2"))
    assert desk.turn(6) == {}
    desk.now += 1800
    assert desk.turn(2) == {"학교": 1} and desk.fixes["n2"][0] == "used"


def test_files_of_a_fix_keep_their_distance(desk: Desk) -> None:
    """같은 서버는 1분에 한 번, 한 글의 파일은 3초 간격이다."""
    busy = _Busy(desk, "n2", "n3", files=2)
    asked, try_past = [], busy.gate.try_acquire_past

    def noted(server: str, gap_s: float) -> bool:
        if ok := try_past(server, gap_s):
            asked.append(desk.now)
        return ok

    busy.gate.try_acquire_past = noted  # type: ignore[method-assign]
    desk.put(desk.row("n2"), desk.row("n3"))
    for _ in range(12):
        desk.now -= 41  # 20초마다 한 바퀴
        desk.turn(1)
    gaps = [b - a for a, b in itertools.pairwise(asked)]
    assert len(asked) == 4 and gaps[0] >= 3 and gaps[1] >= 60 and gaps[2] >= 3


def test_many_at_once_are_asked_about_first(desk: Desk) -> None:
    uids = [f"m{n}" for n in range(MOST_AT_ONCE + 1)]
    for uid in uids:
        desk.post(uid, title=f"장학생 모집 {uid}")
    desk.turn(len(uids) + 1)
    rows = [desk.row(uid) for uid in uids]
    asked = desk.put(*rows)
    assert (asked["used"], asked["needs_confirm"]) == (0, {"count": len(uids)})
    assert desk.fixes == {} and desk.turn(4) == {}
    assert desk.put(*rows, confirm=True)["used"] == len(uids)
    assert desk.turn(3) == {}
    assert {desk.ends(uid)[0] for uid in uids} == {"2027-01-15"}


def test_a_big_file_left_by_hand_changes_nothing(desk: Desk) -> None:
    uids = [f"m{n}" for n in range(MOST_AT_ONCE + 1)]
    for uid in uids:
        desk.post(uid, title=f"장학생 모집 {uid}")
    desk.turn(len(uids) + 1)
    folder = desk.app.config.data_dir / "readings"
    folder.mkdir()
    (folder / "hand.json").write_text(json.dumps([desk.row(uid) for uid in uids]))
    (folder / "broken.json").write_text("{")
    assert desk.turn(3) == {} and desk.ends("m0") == ["2027-01-20"]
    assert desk.fixes["broken"] == ("rejected", "읽지 못함")
    # 읽지 못하는 파일이 있어도 나머지는 돈다
    assert desk.put(desk.row())["used"] == 1
    desk.turn(1)
    assert desk.ends() == ["2027-01-15"]


def test_the_later_fix_wins_and_the_first_value_is_kept(desk: Desk) -> None:
    later = desk.row(says=("2027-01-04", "2027. 1. 4."))
    desk.put(desk.row(), name="first")
    desk.turn(1)
    desk.put(later, name="second")
    desk.turn(1)
    assert desk.ends() == ["2027-01-04"]
    assert desk.see()["before"]["deadlines"][0]["ends_at"] == "2027-01-20"
    for name in ("first", "second"):
        desk.client.delete(f"{API}/fixes/{name}?all=1")
    assert desk.turn(2) == {} and desk.ends() == ["2027-01-20"]


def test_only_the_fix_of_one_notice_is_removed(desk: Desk) -> None:
    """아침마다 한 묶음에 모아 넣는다. 하나를 지워도 나머지는 그대로이고 다시 읽지 않는다."""
    for uid in ("n2", "n3"):
        desk.post(uid, title=f"{uid} 모집")
        desk.turn()
    desk.put(desk.row(), desk.row("n2"), desk.row("n3"))
    desk.turn(1)
    was = desk.client.get(f"{API}/fixes").json()["items"]
    assert desk.see()["fix"]["count"] == 1
    assert desk.client.delete(f"{API}/notices/n1/fix").json() == {"ok": True}
    assert (desk.see()["fix"], desk.see()["read_by"]) == (None, "ai")
    revision = desk.app.notice_repo.revision()
    assert desk.turn(4) == {} and desk.app.notice_repo.revision() == revision
    assert [desk.ends(uid) for uid in ("n1", "n2", "n3")] == [
        ["2027-01-20"],
        ["2027-01-15"],
        ["2027-01-15"],
    ]
    left = desk.client.get(f"{API}/fixes").json()["items"]
    assert left == [i for i in was if i["notice_id"] != "n1"]  # 넣은 때도 그대로다
    assert desk.client.delete(f"{API}/notices/n1/fix").status_code == 404
    for uid in ("n2", "n3"):
        desk.client.delete(f"{API}/notices/{uid}/fix")
    assert desk.fixes == {} and not list((desk.app.config.data_dir / "readings").iterdir())


def test_every_fix_of_the_notice_goes_with_one_press(desk: Desk) -> None:
    """앞서 넣은 고침이 남아 있으면 지워도 원래 값으로 돌아가지 않는다."""
    later = desk.row(says=("2027-01-04", "2027. 1. 4."))
    desk.put(desk.row(), name="first")
    desk.turn(1)
    desk.put(later, name="second")
    desk.turn(1)
    assert desk.client.delete(f"{API}/notices/n1/fix").status_code == 200
    assert desk.turn(2) == {} and desk.ends() == ["2027-01-20"] and desk.fixes == {}


def test_a_whole_bundle_is_not_removed_by_mistake(desk: Desk) -> None:
    desk.put(desk.row())
    desk.turn(1)
    assert desk.client.delete(f"{API}/fixes/one").status_code == 409
    assert desk.turn(1) == {} and desk.ends() == ["2027-01-15"]


def test_two_posts_with_one_title_are_told_apart_by_their_text(desk: Desk) -> None:
    desk.post("copy", BODY + " 문의는 경영학부")
    desk.turn()
    assert desk.put(desk.row("copy"))["used"] == 1
    desk.turn(1)
    assert (desk.ends("copy"), desk.ends()) == (["2027-01-15"], ["2027-01-20"])


def test_a_fix_keeps_no_phone_number(desk: Desk) -> None:
    row = desk.row()
    row["answer"]["summary"] = "문의 010-1234-5678"
    desk.put(row)
    kept = (desk.app.config.data_dir / "readings" / "one.json").read_text()
    assert "1234-5678" not in kept and "[연락처]" in kept


@pytest.mark.parametrize(
    "spoil",
    [
        lambda r: r.pop("mark"),
        lambda r: r.update(days="1"),
        lambda r: r.update(answer=[]),
        lambda r: r.update(rules=-1),
    ],
)
def test_a_wrong_shape_is_turned_away(desk: Desk, spoil: Callable[[dict], object]) -> None:
    row = copy.deepcopy(desk.row())
    spoil(row)
    assert desk.client.put(f"{API}/fixes/one", json=[row]).status_code == 422
    assert desk.client.put(f"{API}/fixes/one", json={"rows": []}).status_code == 422
    assert desk.fixes == {}


def test_names_sizes_and_strangers(desk: Desk) -> None:
    rows = [desk.row()]
    for name in ("..%2Fx", "a b", "x" * 61, "한글"):
        assert desk.client.put(f"{API}/fixes/{name}", json=rows).status_code in {404, 405, 422}
    big = "x" * (MOST_BYTES + 1)
    assert desk.client.put(f"{API}/fixes/one", content=big).status_code == 413
    desk.client.headers.pop("X-Admin-Token")
    for method, path in (
        ("GET", "/fixes"),
        ("PUT", "/fixes/one"),
        ("DELETE", "/fixes/one"),
        ("DELETE", "/notices/n1/fix"),
        ("GET", "/notices/n1"),
        ("POST", "/notices/n1/reread"),
    ):
        assert desk.client.request(method, API + path, json=rows).status_code == 401, path
    assert not (desk.app.config.data_dir / "readings").exists()


# ── 다시 읽기 ───────────────────────────────────────────────────────────


def _reread(desk: Desk, uid: str = "n1") -> str:
    return desk.client.post(f"{API}/notices/{uid}/reread").json()["state"]


def test_reading_again_asks_the_ai_once_and_shows_what_changed(desk: Desk, any_day: None) -> None:
    desk.says = RIGHT
    left = desk.see()["budget_left"]
    assert _reread(desk) == "queued" and _reread(desk) == "queued"
    seen = desk.see()
    assert (seen["reread"], seen["before"]) == ("queued", None)
    assert desk.turn(6) == {"AI": 1}
    seen = desk.see()
    assert (seen["reread"], seen["read_by"], seen["budget_left"]) == (None, "ai", left - 1)
    assert seen["values"]["deadlines"][0]["ends_at"] == "2027-01-15"
    assert seen["before"]["deadlines"][0]["ends_at"] == "2027-01-20"
    assert "신청기간: 2027. 1. 4." in seen["body"]
    assert seen["values"]["eligibility"] == ["평점 3.0 이상 재학생"]


def test_reading_again_gives_the_same_values(desk: Desk) -> None:
    _reread(desk)
    assert desk.turn(4) == {"AI": 1}
    seen = desk.see()
    assert seen["before"] == seen["values"]


def test_reading_again_waits_for_files_we_do_not_have(desk: Desk) -> None:
    desk.post("n2", files=1, title="인턴 모집")
    desk.turn()
    with desk.app.db.connection() as conn:
        conn.execute("DELETE FROM analysis_cache")
    before = desk.asked.copy()
    assert _reread(desk, "n2") == "waiting_source"
    assert desk.asked == before and desk.see("n2")["reread"] == "waiting_source"
    assert desk.turn(6) == {"학교": 1, "AI": 1}
    assert desk.see("n2")["reread"] is None


def test_reading_again_stops_at_the_daily_budget(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(type(desk.app.analyzer), "_daily_cap", 1)
    assert desk.see()["budget_left"] == 0
    assert _reread(desk) == "no_budget"
    assert desk.turn(4) == {} and desk.see()["reread"] is None
    # 고침에는 AI가 들지 않아 한도와 관계없다
    desk.put(desk.row())
    assert desk.turn(1) == {} and desk.ends() == ["2027-01-15"]


def test_an_answer_that_never_came_is_told(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(**_: object) -> None:
        raise RuntimeError

    desk.app.analyzer._claude._client.beta.messages.create = fail
    _reread(desk)
    desk.turn(2)
    seen = desk.see()
    assert (seen["reread"], seen["before"]) == ("failed", None) and desk.ends() == ["2027-01-20"]


def test_only_real_notices_can_be_read_again(desk: Desk) -> None:
    for path in ("/notices/none", "/notices/none/reread"):
        method = "POST" if path.endswith("reread") else "GET"
        assert desk.client.request(method, API + path).status_code == 404


# ── 알림 ────────────────────────────────────────────────────────────────


@pytest.fixture
def student(desk: Desk, sender: FakeSender) -> FakeSender:
    """`n1`의 틀린 날을 일정에 등록하고 알림을 켠 학생."""
    visit(desk.client)
    desk.client.put("/api/v1/push/subscription", json=device_body())
    pick = {"label": "신청", "ends_at": "2027-01-20"}
    sent = {"notice_id": "n1", "deadlines": [pick]}
    assert desk.client.post("/api/v1/bookmarks", json=sent).status_code == 200
    with desk.app.db.connection() as conn:
        conn.execute("UPDATE bookmarks SET created_at='2026-12-20T00:00:00+00:00'")
    sender.sent.clear()
    return sender


def test_a_fix_does_not_say_the_deadline_changed(desk: Desk, student: FakeSender) -> None:
    """원문은 그대로인데 우리가 바로잡은 것이다. 마감 변경 알림을 켜 두었어도 보내지 않는다."""
    changes = desk.app.deadline_changes
    changes._tells, changes._sender = True, student

    def look(at: str) -> int:
        now = datetime.fromisoformat(at).astimezone()
        changes._now, changes._looked_at = lambda: now, 0.0
        return changes.step()

    look("2026-12-28T12:00+09:00")
    desk.put(desk.row())
    desk.turn(1)
    assert desk.ends() == ["2027-01-15"]
    for at in ("2026-12-28T13:00+09:00", "2026-12-29T09:10+09:00", "2026-12-30T09:10+09:00"):
        assert look(at) == 0
    assert student.sent == []
    assert not desk.client.get("/api/v1/notices/n1").json()["is_edited"]


@pytest.mark.parametrize("way", ["고침", "다시 읽기", "고침을 지움"])
def test_a_device_already_told_is_not_told_again(
    desk: Desk, student: FakeSender, monkeypatch: pytest.MonkeyPatch, way: str
) -> None:
    wrong = "2027-01-20"
    if way == "고침을 지움":
        desk.put(desk.row(says=("2027-01-04", "2027. 1. 4.")))
        desk.turn(1)
        wrong = "2027-01-04"
    told = {"2027-01-20": ("2027-01-17", "2027-01-19"), "2027-01-04": ("2027-01-01", "2027-01-03")}
    for day in told[wrong]:
        assert remind_at(desk.client, monkeypatch, f"{day}T09:10") == 1
    if way == "고침":
        desk.put(desk.row(says=("2027-01-04", "2027. 1. 4.")))
    elif way == "다시 읽기":
        desk.says = ("2027-01-04", "2027. 1. 4.")
        _reread(desk)
    else:
        desk.client.delete(f"{API}/fixes/one?all=1")
    desk.turn(2)
    right = "2027-01-20" if wrong == "2027-01-04" else "2027-01-04"
    assert desk.ends() == [right]
    for day in told[right]:
        assert remind_at(desk.client, monkeypatch, f"{day}T09:10") == 0


def test_the_usual_reminders_follow_the_right_day(
    desk: Desk, student: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    """아직 아무것도 알리지 않았으면 바른 날에 맞춰 여느 때처럼 알린다."""
    desk.put(desk.row())
    desk.turn(1)
    assert remind_at(desk.client, monkeypatch, "2027-01-12T09:10") == 1
    assert remind_at(desk.client, monkeypatch, "2027-01-14T09:10") == 1
    for day in ("2027-01-17", "2027-01-19"):  # 틀린 날에 맞춘 알림은 가지 않는다
        assert remind_at(desk.client, monkeypatch, f"{day}T09:10") == 0


# ── 고침과 마감의 번호 ──────────────────────────────────────────────────


@pytest.mark.parametrize("follows", [True, False])
@pytest.mark.parametrize("path", ["fixes/one?all=1", "notices/n1/fix"])
def test_a_fix_and_its_removal_keep_the_number(
    desk: Desk, student: FakeSender, path: str, follows: bool
) -> None:
    """고침이 이름, 갈래, 날을 모두 바꿔도 같은 마감이다. 지우면 앞의 모습으로 돌아온다."""
    desk.app.notice_repo._follows_ids = follows

    def number() -> str:
        [only] = desk.notice().deadlines
        return only.id

    def saved() -> list[tuple[str, str]]:
        [item] = desk.client.get("/api/v1/bookmarks").json()["items"]
        return [(d["label"], d["ends_at"]) for d in item["deadlines"]]

    first, [registered] = number(), saved()
    assert first and registered == ("신청", "2027-01-20")
    row = desk.row()
    row["answer"]["deadlines"][0] |= {"label": "서류 보완", "kind": "document"}
    assert desk.put(row)["used"] == 1
    assert (desk.notice().deadlines[0].label, desk.ends()) == ("서류 보완", ["2027-01-15"])
    assert number() == first and saved() == [("서류 보완", "2027-01-15")]
    assert desk.client.delete(f"{API}/{path}").status_code == 200
    assert number() == first and saved() == [registered]
    links = desk.notice().ledger.links  # type: ignore[union-attr]
    assert [how for *_, how in links] == ["moved"]


def test_a_wrong_day_put_right_beside_the_day_it_was_taken_from(
    desk: Desk, student: FakeSender
) -> None:
    """`서류 보완`의 날을 `신청`의 날로 읽었던 것을 고침이 둘로 바로잡았다.

    `신청`을 등록한 학생이 때가 같은 `서류 보완`을 따라가면 진짜 신청 마감을 놓친다.
    """
    desk.app.notice_repo._follows_ids = True
    first = desk.notice().deadlines[0].id
    row = desk.row()
    papers = dict(_answer(*WRONG)["deadlines"][0], label="서류 보완", kind="document")
    row["answer"]["deadlines"].append(papers)
    row["days"] = 2
    assert desk.put(row)["used"] == 1
    ids = {d.label: d.id for d in desk.notice().deadlines}
    assert len(set(ids.values())) == 2 and first in ids.values()
    [item] = desk.client.get("/api/v1/bookmarks").json()["items"]
    assert [(d["label"], d["ends_at"]) for d in item["deadlines"]] == [("신청", "2027-01-15")]
    assert ids["신청"] == first
