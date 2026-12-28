"""학교 서버의 하루 한도. 새 글은 막지 않고 세고, 우리가 다시 받는 것은 한도 안에서만 받는다."""

from __future__ import annotations

import io
from collections import Counter
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from PIL import Image

from app.adapters.crawler import politeness_gate
from app.adapters.crawler.board_parsers import RawNoticeListItem
from app.adapters.crawler.politeness_gate import (
    DEFAULT_DAILY_CAPS,
    LISTS_A_DAY,
    LOOK_AGAIN_CAPS,
    NEW_POSTS_ON_A_BUSY_DAY,
    ONE_BITE,
    BoardListGate,
    FirstReadGate,
    RereadGate,
)
from app.adapters.db.collection_repository import SqliteCollectionLog
from app.config import AppConfig
from app.container import AppContainer
from app.domain.board_quiet import CLOSES, OPENS
from app.domain.notice import Notice
from app.scheduler.sync_scheduler import SyncScheduler
from app.services import sync_service
from app.services._sync_support import StreamFetchResult
from tests.support.ai import FakeAI

pytestmark = pytest.mark.today("2026-12-28")

HOST = "https://biz.kw.ac.kr"
VIEW = f"{HOST}/community/notice.php?BoardMode=view&UID="
NINE = datetime(2026, 12, 28, 0, tzinfo=UTC).timestamp()  # 한국 시각 아침 9시
DAY = 86400.0


def _png(shade: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (900, 1200), (shade, shade, shade)).save(out, "PNG")
    return out.getvalue()


class School:
    """한 서버만 있는 학교. 앱이 문을 지나 물은 것만 센다."""

    def __init__(self, config: AppConfig, monkeypatch: pytest.MonkeyPatch) -> None:
        self.app = AppContainer(config)
        self.sync, self.gate = self.app.sync_service, self.app.politeness
        self.now, self.asked = NINE, Counter[str]()
        self.pages: dict[str, str] = {}
        self.gate._time_fn = lambda: self.now
        self.gate._sleep_fn = lambda s: None
        monkeypatch.setattr(sync_service.time, "time", lambda: self.now)
        monkeypatch.setattr(self.sync, "_now_utc", lambda: datetime.fromtimestamp(self.now, UTC))
        monkeypatch.setattr(sync_service, "stream_validated_url", self.answer)
        self.sync._analyzer = FakeAI(backfilling=True)
        self.server = self.sync._guard.server_group(HOST)

    def answer(
        self, *, url: str, guard: object, politeness, asset: bool = False, **_: object
    ) -> StreamFetchResult:
        server = self.sync._guard.server_group(url)
        while not (got := politeness.try_acquire(server, asset=asset))[0]:
            if got[1] != "interval" or not asset:
                return StreamFetchResult("politeness", reason=got[1])
            self.now += 3
        self.asked["파일" if asset else "쪽"] += 1
        if url in self.pages:
            return StreamFetchResult("ok", content=self.pages[url].encode(), content_type="html")
        name = url.rsplit("/", 1)[-1].split(".")[0]
        content = _png(int(name)) if url.endswith(".png") else "신청 안내".encode()
        return StreamFetchResult("ok", reason="ok", content=content, content_type="")

    def write(self, uid: str, body: str = "신청은 1월 20일까지", files: int = 0, images: int = 0):
        links = "".join(f'<a href="{HOST}/file/{n}.txt">요강{n}.txt</a>' for n in range(files))
        shown = "".join(f'<img src="{HOST}/i/{n + 10}.png">' for n in range(images))
        self.pages[VIEW + uid] = (
            f'<div class="view_con"><p>{body}</p>{shown}</div><div class="view_file">{links}</div>'
        )

    def list_it(self, uid: str, title: str = "장학생 모집", *, fresh: bool = False) -> None:
        today = date(2026, 12, 28).isoformat()
        item = RawNoticeListItem(
            notice_id=uid,
            source_board="dept-biz",
            board_label="경영학부",
            department="경영학부",
            college="경영대학",
            title=title,
            source_url=VIEW + uid,
            posted_at=today,
            updated_at=today,
        )
        self.sync.save_listed([item], fresh=fresh)

    def turns(self, count: int = 1) -> Counter[str]:
        """몇 바퀴 돌리고 그동안 물은 수를 준다."""
        before = self.asked.copy()
        for _ in range(count):
            self.now += 61
            self.sync.read_waiting(since="2020-01-01")
        return self.asked - before

    def spend_rereads(self) -> None:
        while self.gate.has_reread_room({self.server: 1}):
            self.gate.count_reread(self.server)

    def notice(self, uid: str) -> Notice:
        found = self.app.notice_repo.get_by_id(uid)
        assert found is not None
        return found

    @property
    def used(self) -> int:
        return SqliteCollectionLog(self.app.db).gates()[self.server].used


@pytest.fixture
def school(config: AppConfig, monkeypatch: pytest.MonkeyPatch) -> School:
    found = School(config, monkeypatch)
    # 날마다 다시 보기와 게시판 목록은 따로 시험한다. 여기서는 줄에 세운 것만 받는다
    monkeypatch.setattr(found.sync, "_due_for_another_look", lambda now: [])
    monkeypatch.setitem(politeness_gate.LISTS_A_DAY, found.server, 0)
    monkeypatch.setitem(politeness_gate.NEW_POSTS_A_DAY, found.server, 0)
    monkeypatch.setitem(politeness_gate.NEW_POSTS_ON_A_BUSY_DAY, found.server, 0)
    return found


def _read_one(school: School, uid: str = "dept-biz-9", **page: int) -> None:
    school.write(uid, **page)
    school.list_it(uid)
    school.turns(2)
    assert school.notice(uid).analysis_source == "anthropic"


def test_a_new_post_is_counted_but_never_waits(school: School) -> None:
    school.spend_rereads()
    spent = school.used
    school.write("dept-biz-9", files=2)
    school.list_it("dept-biz-9")
    asked = school.turns(2)
    assert asked == {"쪽": 1, "파일": 2}
    assert school.used == spent + 3
    assert school.notice("dept-biz-9").analysis_source == "anthropic"


def test_what_new_posts_asked_leaves_less_to_read_again_but_not_to_look_again(
    school: School,
) -> None:
    server, gate = school.server, school.gate
    cap, looks = DEFAULT_DAILY_CAPS[server], LOOK_AGAIN_CAPS[server]
    for _ in range(cap - looks - 1):
        gate.count_new(server)
    assert gate.has_reread_room({server: 1})
    gate.count_new(server)
    assert not gate.has_reread_room({server: 1})
    gate.expect_looks({server: looks - 2})  # 오늘 다시 볼 글이 그보다 적은 것을 알게 됐다
    assert gate.has_reread_room({server: 2}) and not gate.has_reread_room({server: 3})
    for _ in range(cap):
        gate.count_new(server)
    assert sum(gate.take_detail_turn(server) for _ in range(looks + 3)) == looks


def test_looks_still_to_come_today_are_left_free(school: School) -> None:
    """다시 받기가 먼저 와도 그날의 합이 한도를 넘지 않는다."""
    server, gate = school.server, school.gate
    for _ in range(12):
        gate.count_new(server)
    school.spend_rereads()
    while gate.take_detail_turn(server):
        pass
    assert school.used == DEFAULT_DAILY_CAPS[server]


@pytest.mark.parametrize("way", ["원문부터 다시", "못 받은 파일", "본문만 다시"])
def test_every_way_we_read_again_waits_for_tomorrow(school: School, way: str) -> None:
    _read_one(school, files=2)
    repo = school.app.notice_repo
    if way == "원문부터 다시":
        repo.reread_pages_once("시험", ["dept-biz-9"])
    elif way == "못 받은 파일":
        state = school.sync._get_sync_state("dept-biz-9")
        state.assets_complete = state.ai_succeeded = False
        state.reread_can_wait = True  # 여러 번 해도 못 받아 급하지 않은 일로 넘긴 것
        repo.save_sync_state(state)
    else:
        with school.app.db.connection() as conn:
            conn.execute("DELETE FROM notice_bodies")
    school.spend_rereads()
    assert school.turns(6) == {}
    school.now += DAY
    before = school.used if school.used < 5 else 0
    asked = school.turns(6)
    assert asked["쪽"] == 1  # 다음 날 한 번이면 된다
    assert school.used == before + sum(asked.values())
    assert school.turns(6) == {}


def test_a_post_the_school_edited_does_not_wait(school: School) -> None:
    """마감이 바뀌었을 수 있다. 우리가 다시 받으려고 세운 줄에 이미 있어도 먼저다."""
    _read_one(school)
    school.app.notice_repo.reread_pages_once("시험", ["dept-biz-9"])
    school.spend_rereads()
    assert school.turns(4) == {}
    state = school.sync._get_sync_state("dept-biz-9")
    state.needs_reread, state.reread_can_wait = True, False
    school.app.notice_repo.save_sync_state(state)
    # 고친 글이 줄에 선 뒤에 우리가 또 세워도 순서는 바뀌지 않는다
    school.app.notice_repo.reread_pages_once("시험 둘", ["dept-biz-9"])
    school.write("dept-biz-9", "신청은 1월 25일까지", files=1)
    assert school.turns(2) == {"쪽": 1, "파일": 1}
    assert [d.ends_at[:10] for d in school.notice("dept-biz-9").deadlines] == ["2027-01-25"]


def test_a_new_title_in_the_list_puts_the_post_ahead(school: School) -> None:
    _read_one(school)
    notice = replace(school.notice("dept-biz-9"), source_board="kw-notice")
    school.app.notice_repo.upsert_many([notice])
    school.app.notice_repo.reread_pages_once("시험", ["dept-biz-9"])
    raw = RawNoticeListItem(
        notice_id="dept-biz-9",
        source_board="kw-notice",
        board_label="",
        department="",
        college="",
        title="장학생 모집(기간 연장)",
        source_url=VIEW + "dept-biz-9",
        posted_at="2026-12-28",
        updated_at="2026-12-29",
    )
    school.sync._after_edit(notice, raw, raw.title, "2026-12-29T00:00:00+00:00")
    state = school.sync._get_sync_state("dept-biz-9")
    assert state.needs_reread and not state.reread_can_wait


def test_a_notice_bigger_than_the_day_goes_on_the_next_day(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    """한도가 여덟인 작은 서버에 쪽 하나, 첨부 셋, 그림 넷짜리 공지가 있다."""
    server = school.server
    _read_one(school)
    monkeypatch.setitem(politeness_gate.DEFAULT_DAILY_CAPS, server, 8)
    monkeypatch.setitem(politeness_gate.LOOK_AGAIN_CAPS, server, 2)
    school.write("dept-biz-9", "신청은 1월 25일까지", files=3, images=4)
    school.app.notice_repo.reread_pages_once("시험", ["dept-biz-9"])
    school.now = NINE + DAY
    a_day: list[int] = []
    while not a_day or a_day[-1]:
        a_day.append(sum(school.turns(30).values()))
        assert sum(school.gate.take_detail_turn(server) for _ in range(3)) == 2
        assert school.used <= 8
        school.now = NINE + DAY * (len(a_day) + 1)
        assert len(a_day) < 6
    assert max(a_day) <= 6 and len(a_day) <= 5
    assert [d.ends_at[:10] for d in school.notice("dept-biz-9").deadlines] == ["2027-01-25"]
    assert school.sync._analyzer.images[-1] == 4


def test_a_big_notice_starts_even_when_the_day_is_small(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    """하루에 받을 수 있는 것보다 많이 드는 공지. 하루치가 비어 있을 때만 시작한다."""
    server, gate = school.server, school.gate
    monkeypatch.setitem(politeness_gate.DEFAULT_DAILY_CAPS, server, 9)
    monkeypatch.setitem(politeness_gate.LOOK_AGAIN_CAPS, server, 2)
    assert gate.has_reread_room({server: 8})
    gate.count_reread(server)
    assert not gate.has_reread_room({server: 8}) and gate.has_reread_room({server: 6})
    # 목록이 많아 하루치가 줄어도 떼어 둔 만큼은 받는다
    monkeypatch.setitem(politeness_gate.LISTS_A_DAY, server, 40)
    school.now += DAY
    assert gate.has_reread_room({server: 8})
    for _ in range(ONE_BITE):
        assert gate.has_reread_room({server: 1})
        gate.count_reread(server)
    assert not gate.has_reread_room({server: 1})


def _read_with_a_broken_file(school: School, monkeypatch: pytest.MonkeyPatch) -> dict[str, bool]:
    """첨부 둘 가운데 하나가 500이었던 새 글."""
    broken = {"on": True}

    def answer(**asked):
        found = school.answer(**asked)
        is_broken = broken["on"] and asked["url"].endswith("/file/1.txt")
        return StreamFetchResult("broken", reason="http_500") if is_broken else found

    monkeypatch.setattr(sync_service, "stream_validated_url", answer)
    school.spend_rereads()
    _read_one(school, files=2)
    assert [a.read_state for a in school.notice("dept-biz-9").attachments] == ["read", "broken"]
    return broken


@pytest.mark.parametrize("backfilling", [True, False])
def test_a_file_the_first_read_missed_is_part_of_the_new_post(
    school: School, monkeypatch: pytest.MonkeyPatch, backfilling: bool
) -> None:
    """목록이 많은 서버에서 다시 받을 몫을 다 쓴 날이다."""
    monkeypatch.setitem(politeness_gate.LISTS_A_DAY, school.server, 40)
    school.sync._analyzer.backfilling = backfilling
    broken = _read_with_a_broken_file(school, monkeypatch)
    broken["on"] = False
    before = school.used
    assert school.turns(4) == {}  # 여섯 시간은 쉰다
    school.now += 6 * 3600
    asked = school.turns(4)
    assert asked["파일"] == 2 and school.used == before + sum(asked.values())
    assert [a.read_state for a in school.notice("dept-biz-9").attachments] == ["read", "read"]
    assert school.sync._get_sync_state("dept-biz-9").assets_complete


def test_a_file_that_never_comes_stops_being_urgent(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    _read_with_a_broken_file(school, monkeypatch)
    tries = []
    for hour in range(1, 24 * 6):
        school.now = NINE + hour * 3600
        school.spend_rereads()
        if school.turns(2):
            tries.append(hour)
    assert len(tries) == 2 and tries[1] - tries[0] >= 12
    state = school.sync._get_sync_state("dept-biz-9")
    assert state.reread_can_wait and not state.assets_complete
    # 그 뒤로는 다시 받을 몫 안에서만, 한 번 더 해 보고 한 주에 한 번 본다
    for days, files in ((7, 2), (13, 0), (15, 2), (16, 0)):
        school.now = NINE + DAY * days
        assert school.turns(6)["파일"] == files


def test_looking_again_is_counted_once(school: School, monkeypatch: pytest.MonkeyPatch) -> None:
    _read_one(school)
    school.now += DAY
    monkeypatch.setattr(
        school.sync, "_due_for_another_look", lambda now: [school.notice("dept-biz-9")]
    )
    assert school.turns(1) == {"쪽": 1}
    assert school.used == 1


def test_the_lists_we_expect_match_the_timetable() -> None:
    """게시판이 늘거나 도는 때가 바뀌면 `LISTS_A_DAY`도 고친다."""
    day = datetime(2026, 12, 30)
    slots = {
        slot: at
        for at in (day + timedelta(minutes=m) for m in reversed(range(24 * 60)))
        if (slot := SyncScheduler._decide_slot(at)[0])
    }
    runs = sum(OPENS <= at.hour < CLOSES for at in slots.values())
    boards = [spec[5] for spec in sync_service.BOARD_SPECS if spec[4] in {"A", "B", "C"}]
    widgets = (CLOSES - OPENS) * 3600 / sync_service.AICON_EVERY_S
    for server, count in Counter(boards).items():
        needed = runs * count / len(boards) + (widgets if server == "E3" else 0)
        assert needed <= LISTS_A_DAY[server] <= needed + 4


@pytest.mark.parametrize(
    ("server", "asked", "due"),
    [("www", 0, 42), ("E1", 17, 12), ("E2", 4, 12), ("E3", 19, 8), ("E3", 40, 12), ("E4", 4, 11)],
)
@pytest.mark.parametrize("is_busy", [False, True])
@pytest.mark.parametrize("looks_at", ["고르게", "아침과 여섯 시간 뒤"])
def test_every_day_has_room_for_looks_and_a_bite_of_rereading(
    config: AppConfig, server: str, asked: int, due: int, is_busy: bool, looks_at: str
) -> None:
    """아침 9시부터 밤 11시까지 목록, 새 글, 다시 보기, 다시 받기가 1분마다 함께 온다."""
    gate, cap, clock = AppContainer(config).politeness, DEFAULT_DAILY_CAPS[server], [NINE]
    gate._time_fn = lambda: clock[0]
    gate.expect_looks({server: due})
    usual = politeness_gate.NEW_POSTS_A_DAY.get(server, 0)
    posts = NEW_POSTS_ON_A_BUSY_DAY.get(server, 0) if is_busy else usual
    board, again, minutes = BoardListGate(gate), RereadGate(gate), (CLOSES - OPENS) * 60
    list_at = {int(n * minutes / asked) + 7 for n in range(asked)}
    post_at = Counter(int(n * 540 / posts) + 11 for n in range(posts))  # 저녁 여섯 시까지
    even = {int(n * 720 / due) + 20 for n in range(due)}
    early = {20 + 2 * n for n in range(due - 4)} | {380, 382, 740, 742}
    look_at = (even if looks_at == "고르게" else early) - list_at
    lists_got = looks_got = files = 0
    for minute in range(minutes):
        clock[0] = NINE + minute * 60
        for _ in range(post_at[minute]):
            gate.count_new(server)
        if minute in list_at:
            lists_got += board.try_acquire(server)[0]
        elif minute in look_at:
            looks_got += gate.take_detail_turn(server)
        elif minute + 1 not in list_at:  # 목록은 앞의 요청과 1분을 띄운다
            clock[0] += 3
            files += again.try_acquire(server, asset=True)[0]
    assert looks_got == len(look_at)
    if not (server == "www" and is_busy):  # 다시 볼 42건과 새 글 30개만으로 한도가 찬다
        assert files >= ONE_BITE
    assert lists_got + posts + looks_got + files <= cap
    if asked <= LISTS_A_DAY.get(server, 0) and not is_busy:
        assert lists_got == len(list_at)


def test_room_kept_for_lists_is_let_go_as_the_day_passes(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate, server = school.gate, school.server
    monkeypatch.setitem(politeness_gate.LISTS_A_DAY, server, 20)
    room = DEFAULT_DAILY_CAPS[server] - LOOK_AGAIN_CAPS[server]
    for hour, kept in ((0, 20), (7, 10), (14, 0)):
        school.now = NINE + hour * 3600
        assert gate.has_reread_room({server: 1})
        school.spend_rereads()
        assert school.used == room - kept


def test_new_posts_of_a_busy_day_keep_their_room(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    """아침에 다시 받기를 먼저 해도, 새 글이 많은 날까지 한도 안이다."""
    server, gate = school.server, school.gate
    monkeypatch.setitem(politeness_gate.NEW_POSTS_A_DAY, server, 7)
    monkeypatch.setitem(politeness_gate.NEW_POSTS_ON_A_BUSY_DAY, server, 21)
    school.spend_rereads()
    for _ in range(21):
        gate.count_new(server)
    while gate.take_detail_turn(server):
        pass
    assert school.used == DEFAULT_DAILY_CAPS[server]
    # 큰 공지를 시작할지는 많은 날이 아니라 여느 날의 자리로 본다
    cap, looks = DEFAULT_DAILY_CAPS[server], LOOK_AGAIN_CAPS[server]
    assert gate._look_at_today(server).usual == cap - looks - 7


def test_the_periodic_run_does_not_spend_the_daily_looks(school: School) -> None:
    """20분마다 도는 수집이 새 글을 읽어도 날마다 다시 볼 자리는 그대로다."""
    for n in range(9):
        school.write(f"dept-biz-{n}", files=1)
        school.list_it(f"dept-biz-{n}", f"장학생 모집 {n}")
    for _ in range(24):
        school.now += 1200
        school.sync.sync_once(max_details=3, one_per_server=True, lists_watched=True)
    assert school.asked["파일"] == 9
    looks = LOOK_AGAIN_CAPS[school.server]
    assert sum(school.gate.take_detail_turn(school.server) for _ in range(looks + 3)) == looks


def test_the_periodic_run_keeps_our_rereading_inside_the_day(school: School) -> None:
    _read_one(school)
    school.app.notice_repo.reread_pages_once("시험", ["dept-biz-9"])
    school.spend_rereads()

    def run() -> int:
        school.sync._round_robin = next(
            n for n, spec in enumerate(sync_service.BOARD_SPECS) if spec[5] == "E1"
        )
        school.sync._aicon_at = school.now + DAY
        school.sync.sync_once(max_details=3, one_per_server=True, lists_watched=True)
        return school.used

    spent = school.used
    assert run() == spent
    school.now += DAY
    assert run() == 1


def test_the_ai_college_page_is_seen_every_two_hours(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    """자주 보면 E3의 다시 볼 자리가 모자란다. 못 물은 때는 다음 바퀴에 다시 본다."""
    seen: list[float] = []
    refused = {"left": 0}

    def answer(*, url: str, **_: object) -> StreamFetchResult:
        if "aicon.kw.ac.kr/main" in url and refused["left"]:
            refused["left"] -= 1
            return StreamFetchResult("politeness", reason="interval")
        if "aicon.kw.ac.kr/main" in url:
            seen.append((school.now - NINE) / 3600)
        return StreamFetchResult("ok", content=b"", content_type="html")

    monkeypatch.setattr(sync_service, "stream_validated_url", answer)

    def run(turns: int) -> None:
        for _ in range(turns):
            school.sync._round_robin = 0  # E3이 아닌 게시판의 차례
            school.sync.sync_once(max_details=0, one_per_server=True, lists_watched=True)
            school.now += 1200

    run(3 * (CLOSES - OPENS))
    assert len(seen) == 7 and seen[1] - seen[0] >= 2
    seen.clear()
    refused["left"] = 2
    school.now = NINE + DAY
    run(6)
    assert [round(hour - 24, 1) for hour in seen] == [0.7]


def test_the_turn_of_boards_goes_on_after_a_restart(config: AppConfig) -> None:
    first = AppContainer(config).sync_service
    asked: list[str] = []

    def run(sync: sync_service.CampusSyncService) -> None:
        sync._stream_get = lambda url, **_: asked.append(url) or StreamFetchResult("ok")
        sync._aicon_at = 1e12
        sync.sync_once(max_details=0, lists_watched=True)

    boards = [spec for spec in sync_service.BOARD_SPECS if spec[4] in {"A", "B", "C"}]
    for _ in range(len(boards) - 1):
        run(first)
    again = AppContainer(config).sync_service
    run(again)
    run(again)
    seen = [url.split("//")[1].split("/")[0] for url in asked if "www.kw.ac.kr" not in url]
    hosts = [spec[2] for spec in boards]
    assert seen == [*hosts, hosts[0]]


def test_only_reading_again_says_the_day_is_spent(school: School) -> None:
    again, first = RereadGate(school.gate), FirstReadGate(school.gate)
    school.spend_rereads()
    assert again.try_acquire(school.server) == (False, "daily_cap") and again.is_spent
    school.now += 61
    assert first.try_acquire(school.server) == (True, "ok")


class _PowerCut(BaseException):
    """배포가 서버를 껐다."""


def _cut_while(school: School, monkeypatch: pytest.MonkeyPatch, *, asking: bool) -> School:
    """읽는 도중에 꺼졌다가 새로 켜진 서버."""

    def stop(*_: object, **__: object) -> None:
        raise _PowerCut

    if asking:
        monkeypatch.setattr(school.sync._analyzer, "analyze", stop)
    else:
        monkeypatch.setattr(school.sync, "_read_original", stop)
    with pytest.raises(_PowerCut):
        school.turns(2)
    again = School(school.app.config, monkeypatch)
    monkeypatch.setattr(again.sync, "_due_for_another_look", lambda now: [])
    again.pages, again.now = school.pages, school.now
    return again


@pytest.mark.parametrize("asking", [True, False])
def test_a_read_cut_by_a_restart_goes_on_right_away(
    school: School, monkeypatch: pytest.MonkeyPatch, asking: bool
) -> None:
    school.write("dept-biz-9", files=2)
    school.list_it("dept-biz-9")
    again = _cut_while(school, monkeypatch, asking=asking)
    assert again.turns(2) == {"쪽": 1, "파일": 2}
    assert again.notice("dept-biz-9").analysis_source == "anthropic"
    assert len(again.sync._analyzer.read) == 1
    assert again.turns(6) == {}


def test_every_read_cut_during_a_day_of_restarts_goes_on(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    """켤 때마다 다른 글이 끊겼다. 다음에 온전히 켜지면 모두 한 번씩만 AI에 묻는다."""
    on = school
    for n in range(4):
        on.write(f"dept-biz-{n}", files=1)
        on.list_it(f"dept-biz-{n}", f"장학생 모집 {n}")
        # 앞서 끊긴 글은 아직 쉬는 채로 둔다. 새 코드가 처음 켜지는 때와 같다
        on.sync._resumed = True
        on = _cut_while(on, monkeypatch, asking=n % 2 == 0)
    assert on.turns(8) == {"쪽": 4, "파일": 4}
    assert len(on.sync._analyzer.read) == 4
    assert {on.notice(f"dept-biz-{n}").analysis_source for n in range(4)} == {"anthropic"}


def test_a_cut_from_long_ago_is_left_alone(school: School, monkeypatch: pytest.MonkeyPatch) -> None:
    """쉬는 때가 지난 것은 이미 제 차례를 기다린다. 한꺼번에 다시 받지 않는다."""
    _read_one(school)
    school.now += DAY
    monkeypatch.setattr(
        school.sync, "_due_for_another_look", lambda now: [school.notice("dept-biz-9")]
    )
    again = _cut_while(school, monkeypatch, asking=False)
    again.now += DAY
    assert again.turns(4) == {}


def test_a_notice_that_keeps_stopping_the_server_rests(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    school.write("dept-biz-9")
    school.list_it("dept-biz-9")
    again = _cut_while(school, monkeypatch, asking=True)
    again = _cut_while(again, monkeypatch, asking=True)
    assert again.turns(4) == {}
    again.now += 3600
    assert again.turns(2) == {"쪽": 1}


@pytest.mark.parametrize("has_changed", [True, False])
def test_an_edited_notice_cut_by_a_restart_is_compared_again(
    school: School, monkeypatch: pytest.MonkeyPatch, has_changed: bool
) -> None:
    """날마다 다시 보다가 끊겼다. 바뀐 글이면 읽고, 그대로면 AI를 부르지 않는다."""
    _read_one(school)
    school.now += DAY
    if has_changed:
        school.write("dept-biz-9", "신청은 1월 25일까지")
    monkeypatch.setattr(
        school.sync, "_due_for_another_look", lambda now: [school.notice("dept-biz-9")]
    )
    again = _cut_while(school, monkeypatch, asking=has_changed)
    assert again.turns(2) == {"쪽": 1}
    ends = [d.ends_at[:10] for d in again.notice("dept-biz-9").deadlines]
    assert ends == ["2027-01-25" if has_changed else "2027-01-20"]
    assert len(again.sync._analyzer.read) == has_changed
    assert again.turns(4) == {}


def test_an_ai_answer_cut_by_a_restart_is_asked_again(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    """받아 둔 원문을 AI가 다시 읽다가 끊겼다. 학교에는 묻지 않는다."""
    _read_one(school)
    school.app.notice_repo.read_again_once("시험", ["dept-biz-9"])
    again = _cut_while(school, monkeypatch, asking=True)
    assert again.turns(4) == {}
    assert len(again.sync._analyzer.read) == 1
    assert again.sync._get_sync_state("dept-biz-9").ai_succeeded
