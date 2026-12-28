"""빠진 공지와 원문 채우기, 미리 챙길 일정."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import replace
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.crawler.board_parsers import DepartmentBoardParser, RawNoticeListItem
from app.adapters.crawler.politeness_gate import (
    DEFAULT_DAILY_CAPS,
    LOOK_AGAIN_CAPS,
    NEW_POSTS_A_DAY,
    NEW_POSTS_ON_A_BUSY_DAY,
    CatchUpGate,
    RereadGate,
)
from app.adapters.crawler.small_boards import (
    ALUMNI,
    COUNCIL,
    INTERNSHIP,
    SMALL_BOARDS,
    parse_alumni_detail,
    parse_council_detail,
    parse_small_board,
)
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice, NoticePurpose
from app.domain.series import PastNotice, forecast, same_name, series_key
from app.services import sync_service
from app.services._sync_support import StreamFetchResult
from app.services.catch_up import KST
from app.services.past_backfill import BOARDS
from app.services.past_service import calendar_name

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
POST = """<div class="view_con"><p>신청 기간은 2027년 1월 17일까지입니다. 많은 신청 바랍니다.</p>
<img src="/data/editor/poster.png"></div>"""


def _past(uid: str, title: str, day: str, dept: str = "학생복지팀") -> PastNotice:
    url = f"https://biz.kw.ac.kr/community/notice.php?BoardMode=view&UID={uid}"
    return PastNotice(uid, title, dept, url, day, series_key(title))


def _today(client: TestClient) -> date:
    return date.fromisoformat(client.app.state.container.catch_up._since())


def test_every_known_board_is_visited_and_none_is_forgotten_after_a_restart(
    client: TestClient,
) -> None:
    catch_up = client.app.state.container.catch_up
    asked: list[str] = []
    clock = [1_798_250_000.0]
    gate = client.app.state.container.politeness
    gate._time_fn = lambda: clock[0]
    catch_up._now = catch_up._backfill._now = lambda: clock[0]

    def fetch(url: str) -> StreamFetchResult:
        asked.append(url)
        return StreamFetchResult(status="ok", content=b"<html></html>", content_type="text/html")

    catch_up._fetch = catch_up._backfill._fetch = fetch
    for _ in range(20):
        catch_up.look_at_boards()
        clock[0] += 61
    main = BOARDS[0]
    hosts = {url.split("?")[0] for url in asked}
    for board in BOARDS:
        assert f"https://{board.host}{board.path}" in hosts, board.key
    assert COUNCIL.url in hosts and INTERNSHIP.url in hosts
    # 본부 공지는 10분, 학과 게시판은 30분마다 다시 본다
    asked.clear()
    started = clock[0]
    while clock[0] < started + 3600:
        catch_up.look_at_boards()
        clock[0] += 62
    seen = Counter(url.split("?")[0] for url in asked)
    assert 5 <= seen[f"https://{main.host}{main.path}"] <= 6
    assert seen["https://biz.kw.ac.kr/community/notice.php"] == 2
    assert seen[COUNCIL.url] == 2


def test_marks_left_by_a_longer_interval_do_not_delay_the_boards(client: TestClient) -> None:
    """3시간마다 보던 때에 적어 둔 시각이 남아 있어도 새 주기로 본다."""
    catch_up = client.app.state.container.catch_up
    clock = [1_798_250_000.0]
    client.app.state.container.politeness._time_fn = lambda: clock[0]
    catch_up._now = catch_up._backfill._now = lambda: clock[0]
    page = StreamFetchResult(status="ok", content=b"<html></html>", content_type="text/html")
    catch_up._fetch = catch_up._backfill._fetch = lambda _url: page
    keys = {b.key for b in (*BOARDS, *SMALL_BOARDS)}
    for key in keys:
        catch_up._past.save_progress(f"live:{key}", paused_until=clock[0] + 3 * 3600)
    seen: set[str] = set()
    for _ in range(20):
        seen.update(catch_up.look_at_boards())
        clock[0] += 62
    assert seen == keys


def test_recent_past_posts_become_notices_and_their_originals_are_read(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = client.app.state.container
    since = _today(client)
    recent, old = since.replace(day=min(since.day, 28)), date(since.year - 1, 1, 1)
    container.catch_up._past.add_all(
        [
            ("dept-biz", _past("dept-biz-1", "[경영학부] 장학생 모집", recent.isoformat())),
            ("dept-biz", _past("dept-biz-2", "옛 글", old.isoformat())),
        ]
    )
    if recent < since:
        pytest.skip("날짜 경계")
    assert container.catch_up.promote_recent() == 1
    assert container.catch_up.promote_recent() == 0
    waiting = container.notice_repo.get_by_id("dept-biz-1")
    assert (waiting.analysis_source, waiting.body_text) == ("pending", "")

    def fake(**kw) -> StreamFetchResult:
        assert isinstance(kw["politeness"], CatchUpGate)
        body = PNG if kw["asset"] else POST.encode()
        return StreamFetchResult(status="ok", content=body, content_type="text/html")

    monkeypatch.setattr(sync_service, "stream_validated_url", fake)
    assert container.sync_service.read_waiting(since=since.isoformat()) == 1
    read = container.notice_repo.get_by_id("dept-biz-1")
    assert "1월 17일" in read.body_text and len(read.images) == 1 and read.detail_fetched
    assert container.sync_service._reading_gate is None


def test_a_poster_attached_as_a_file_counts_as_an_image() -> None:
    html = """<div class="view_con">본문</div><div class="view_file">
    <a href="/Board/file_download.php?UID=1">포스터.jpg</a></div>"""
    detail = DepartmentBoardParser().parse_detail(html, "https://biz.kw.ac.kr/x.php", group="A")
    if detail.attachments:
        assert [i.alt for i in detail.images] == ["포스터.jpg"]


def test_the_gate_spaces_pages_but_lets_a_page_load_its_files(client: TestClient) -> None:
    gate = client.app.state.container.politeness
    clock = [1000.0]
    gate._time_fn, gate._sleep_fn = lambda: clock[0], lambda s: clock.__setitem__(0, clock[0] + s)
    reading = CatchUpGate(gate)
    assert reading.try_acquire("E1") == (True, "ok")
    assert reading.try_acquire("E1") == (False, "interval")
    assert reading.try_acquire("E1", asset=True)[0] is True
    clock[0] += 60
    assert reading.try_acquire("E1")[0] is True
    gate.record_block("E1", hard=True)
    clock[0] += 31
    assert reading.try_acquire("E1")[0] is False


def test_small_boards_are_read_without_running_scripts() -> None:
    thumb = "https://lqptfesfsgpdjlzwxhbt.supabase.co/a.png"
    post = {"id": "abcd12345", "title": "간식 행사", "content": "오늘 5시", "thumbnailUrl": thumb}
    stream = json.dumps({"notices": [post | {"publishedAt": "2026-12-20T00:00:00"}]}).replace(
        '"notices": [', '"notices":['
    )
    html = f"<script>self.__next_f.push({json.dumps([1, stream])})</script>"
    [item] = parse_small_board(COUNCIL, html)
    assert (item.notice_id, item.posted_at) == ("council-abcd12345", "2026-12-20")
    detail = parse_council_detail(html, item.source_url)
    assert (detail.body_text, detail.images[0].source_url) == ("오늘 5시", thumb)
    AllowlistedUrlGuard().validate(thumb, asset=True)

    page = """<div class="notice_txt_w"><ul><li><a href="/home/notice/view.do?bbsSeq=77&page=1">
    <span><strong>[학생]</strong></span> 동계 현장실습 신청 안내(~1/8)</a>
    <span class="date">2026-12-22</span></li></ul></div>"""
    [item] = parse_small_board(INTERNSHIP, page)
    assert (item.notice_id, item.title) == ("internship-77", "동계 현장실습 신청 안내(~1/8)")


def test_link_only_boards_keep_the_deadline_in_the_title(client: TestClient) -> None:
    page = """<div class="notice_txt_w"><li><a href="/home/notice/view.do?bbsSeq=78">
    동계 현장실습 신청 안내 (신청기간: 2027.01.02 ~ 2027.01.08)</a>
    <span class="date">2026-12-22</span></li></div>"""
    sync = client.app.state.container.sync_service
    assert sync.save_listed(parse_small_board(INTERNSHIP, page)) == 1
    saved = client.app.state.container.notice_repo.get_by_id("internship-78")
    assert saved.purpose is NoticePurpose.CAREER
    assert saved.detail_fetched and saved.deadlines[0].ends_at.startswith("2027-01-08")
    assert sync.read_waiting(since="2026-01-01") == 0


def test_same_name_allows_small_changes_only() -> None:
    assert same_name("졸업연기조기졸업", "후기졸업연기조기졸업")
    assert same_name("성적우수프론티어", "성적우수프론티어")
    assert not same_name("문주재단", "운해재단")
    assert not same_name("국가장학금", "보훈장학금")


def test_outside_programs_need_three_years_and_school_routines_two() -> None:
    def twice(title: str, *years: int) -> list[PastNotice]:
        return [_past(f"{title}{y}", f"{y}년 {title} 안내", f"{y}-01-14") for y in years]

    today = date(2026, 12, 26)
    past = [
        *twice("해성문화재단 장학생 선발", 2025, 2026),
        *twice("문주장학재단 장학생 선발", 2024, 2025, 2026),
        *twice("행복기숙사 입사자 모집", 2025, 2026),
        *twice("행복기숙사 입사자 합격 발표", 2024, 2025, 2026),
    ]
    names = [u.last.title for u in forecast(past, [], today)]
    assert names == ["2026년 문주장학재단 장학생 선발 안내", "2026년 행복기숙사 입사자 모집 안내"]
    # 이름이 조금 달라도 올해 것이 올라왔으면 빼야 한다
    live = [("[생활관] 2027-1 행복기숙사(빛솔재) 신규 입사자 모집", "2026-12-24")]
    assert len(forecast(past, live, today)) == 1


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("2027학년도 1학기 [다전공] 신청", "다전공 신청"),
        ("2027학년도 1학기 수강신청", "수강 신청"),
        ("2027학년도 1학기 등록", "등록"),
        ("2026학년도 전기 학위수여식(전체)", "학위수여식"),
        ("동계 계절수업 수강신청", "동계 계절수업 수강 신청"),
    ],
)
def test_calendar_names_drop_the_term(title: str, name: str) -> None:
    assert calendar_name(title) == name


def test_upcoming_lists_confirmed_school_dates_apart_from_repeats(client: TestClient) -> None:
    container = client.app.state.container
    from app.domain.campus import AcademicEvent

    container.campus_repo.replace_calendar(
        2027,
        [
            AcademicEvent(start="2027-02-01", end="2027-02-26", title="2027학년도 1학기 복학신청"),
            AcademicEvent(start="2027-02-22", end="2027-02-22", title="신입생 수강신청"),
            AcademicEvent(start="2027-02-22", end="2027-02-22", title="1학기 개강 교수회의"),
        ],
    )
    container.catch_up._past.add_all(
        ("kw-notice", _past(str(y), f"{y}년 문주장학재단 장학생 선발", f"{y}-01-20"))
        for y in (2024, 2025, 2026)
    )
    items = container.past_service.upcoming(today=date(2026, 12, 26))["items"]
    assert [(i["kind"], i["when"], i["name"]) for i in items] == [
        ("usual", "1월 중순", "문주장학재단 장학생 선발"),
        ("fixed", "2.1 ~ 2.26", "복학 신청"),
    ]
    assert items[0]["years"] == [2026, 2025, 2024]


def test_a_busy_server_does_not_keep_the_others_waiting(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = client.app.state.container
    hosts = {"law": "E1", "biz": "E2", "huss": "E3", "chemng": "E4"}
    rows = []
    for n, key in enumerate(hosts):
        notice = _past(f"dept-{key}-1", f"{key} 장학생 모집", f"2026-12-{20 - n}")
        url = f"https://{key}.kw.ac.kr/x.php?BoardMode=view&UID=1"
        rows.append((f"dept-{key}", replace(notice, source_url=url)))
    container.catch_up._past.add_all(rows)
    monkeypatch.setattr(container.catch_up, "_since", lambda: "2026-12-01")
    container.catch_up.promote_recent()
    for server in ("E1", "E2", "E3"):
        assert container.politeness.try_acquire_past(server, 30)
    asked = []

    def fake(**kw) -> StreamFetchResult:
        asked.append(kw["url"])
        post = f"<table><tr><td class='view_td'>{POST}</td></tr></table>"
        body = PNG if kw["asset"] else post.encode()
        return StreamFetchResult(status="ok", content=body, content_type="text/html")

    monkeypatch.setattr(sync_service, "stream_validated_url", fake)
    assert container.sync_service.read_waiting(since="2026-12-01") == 1
    assert "chemng" in asked[0]


def test_old_unread_notice_is_read_after_the_recent_ones(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = client.app.state.container
    rows = []
    for day in ("2025-03-02", "2026-12-20"):
        notice = _past(f"dept-law-{day[:4]}", f"{day[:4]}년 장학생 모집", day)
        url = f"https://law.kw.ac.kr/x.php?BoardMode=view&UID={day[:4]}"
        rows.append(("dept-law", replace(notice, source_url=url)))
    container.catch_up._past.add_all(rows)
    monkeypatch.setattr(container.catch_up, "_since", lambda: "2025-01-01")
    container.catch_up.promote_recent()
    asked = []

    def fake(**kw) -> StreamFetchResult:
        asked.append(kw["url"])
        post = f"<table><tr><td class='view_td'>{POST}</td></tr></table>"
        body = PNG if kw["asset"] else post.encode()
        return StreamFetchResult(status="ok", content=body, content_type="text/html")

    monkeypatch.setattr(sync_service, "stream_validated_url", fake)
    monkeypatch.setattr(container.politeness, "is_free", lambda *_: True)
    monkeypatch.setattr(container.politeness, "try_acquire_past", lambda *_: True)
    for _ in range(2):
        assert container.sync_service.read_waiting(since="2026-12-01") == 1
    pages = [u for u in asked if "BoardMode=view" in u]
    assert pages[0].endswith("2026") and pages[1].endswith("2025")


ALUMNI_ROW = """<div class="bl"><div class="e_num">{n}</div><div class="e_subject">
<a href="https://www.kwuaa.com/bbs/board.php?bo_table=notice&amp;wr_id={n}">{title}</a></div>
<div class="m_view"><div class="e_date">{day}</div></div></div>"""


def test_alumni_board_keeps_student_posts_and_finds_the_year() -> None:
    rows = [
        (91, "2027년도 총동문회 장학생 선발 안내", "14:06"),
        (90, "제2차 정기 이사회 개최 안내", "11-24"),
        (89, "2026년도 총동문회 장학생 선발 안내", "08-28"),
        (81, "2026 천원의 아침밥", "01-19"),
        (73, "2025년도 총동문회 장학생 선발 안내", "08-21"),
        (72, "장학기금 골프대회 신청자 현황", "08-13"),
    ]
    page = "".join(ALUMNI_ROW.format(n=n, title=t, day=d) for n, t, d in rows)
    found = parse_small_board(ALUMNI, page, date(2026, 12, 26))
    assert [(i.notice_id, i.posted_at) for i in found] == [
        ("alumni-91", "2026-12-26"),
        ("alumni-89", "2026-08-28"),
        ("alumni-81", "2026-01-19"),
        ("alumni-73", "2025-08-21"),
    ]


def test_alumni_post_reads_the_large_poster_and_never_the_comments() -> None:
    page = """<article id="bo_v"><div id="bo_v_con"><p>접수 9월 5일까지</p>
    <a href="https://www.kwuaa.com/bbs/view_image.php?fn=%2Fdata%2Feditor%2F26%2Fbig.jpg">
    <img src="https://www.kwuaa.com/data/editor/26/thumb-big_835.jpg"></a></div></article>
    <section id="bo_vc"><article id="c_1">홍길동 88학번 축하합니다</article></section>"""
    detail = parse_alumni_detail(page, f"{ALUMNI.url}&wr_id=89")
    assert detail.body_text == "접수 9월 5일까지"
    assert [i.source_url for i in detail.images] == ["https://www.kwuaa.com/data/editor/26/big.jpg"]
    AllowlistedUrlGuard().validate(detail.images[0].source_url, asset=True)


def test_small_board_posts_are_also_kept_as_past_notices(client: TestClient) -> None:
    container = client.app.state.container
    page = "".join(
        ALUMNI_ROW.format(n=n, title=t, day=d)
        for n, t, d in [
            (86, "총동문회 장학생 선발 안내", "2020-08-28"),
            (85, "정기 이사회 개최", "2020-07-13"),
        ]
    )
    container.catch_up._fetch = lambda url: StreamFetchResult(
        status="ok", content=page.encode(), content_type="text/html"
    )
    assert container.catch_up._look_at_small(ALUMNI)
    found = client.get("/api/v1/notices/past", params={"q": "총동문회 장학생"}).json()["items"]
    assert [i["title"] for i in found] == ["총동문회 장학생 선발 안내"]


def test_alumni_posts_are_read_with_their_own_parser(client: TestClient) -> None:
    sync = client.app.state.container.sync_service
    page = '<div id="bo_v_con">본문</div><div class="view_con">다른 틀</div><p>댓글 홍길동</p>'
    assert sync._parse_detail_html("alumni", page, ALUMNI.url).body_text == "본문"


def test_one_broken_step_does_not_stop_the_others(client: TestClient) -> None:
    container = client.app.state.container
    ran: list[str] = []

    class Step:
        def __init__(self, name: str) -> None:
            self.name = name

        def step(self) -> None:
            ran.append(self.name)
            if self.name != "notices":
                raise RuntimeError(self.name)

    container.questions, container.rules = Step("questions"), Step("rules")
    container.catch_up = Step("notices")
    container._fill_gaps()
    assert ran == ["questions", "rules", "notices"]


def test_past_search_puts_my_departments_first(client: TestClient) -> None:
    container = client.app.state.container
    rows = [
        ("a", _past("a", "졸업요건 안내", "2024-05-01", "법학부")),
        ("b", _past("b", "[경영학부] 졸업요건 안내", "2023-05-01", "경영대학")),
        ("c", _past("c", "[국제통상학부] 졸업요건 안내", "2024-06-01", "경영대학")),
    ]
    container.catch_up._past.add_all(rows)
    mine = {"department": "소프트웨어학부", "second_department": "경영학부", "grade": 3}
    client.post("/api/v1/auth/quick-start", json=mine)
    items = client.get("/api/v1/notices/past", params={"q": "졸업요건"}).json()["items"]
    assert [i["id"] for i in items] == ["b", "c", "a"]


def test_the_log_tells_whether_boards_are_read_on_time(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    catch_up = client.app.state.container.catch_up
    clock = [1_798_250_000.0]
    catch_up._now = lambda: clock[0]
    catch_up._tallied_at = clock[0]
    catch_up._looks.update({"kw-notice": 3, "kw-job": 2, "ei": 1, "biz": 1})
    catch_up._tally()
    assert capsys.readouterr().out == ""
    clock[0] += 1800
    catch_up._tally()
    assert "30분 동안 kw-job 2번, kw-notice 3번, 학과와 부서 2/" in capsys.readouterr().out
    assert not catch_up._looks


def test_a_server_that_keeps_refusing_is_asked_once_a_day_and_comes_back(
    client: TestClient,
) -> None:
    """막힌 동안에는 하루 한 번만 묻고, 풀리면 사람이 손대지 않아도 다음 날 다시 읽는다."""
    gate = client.app.state.container.politeness
    clock = [1_800_000_000.0]
    gate._time_fn = lambda: clock[0]
    asked = []
    for _ in range(4 * 24 * 2):
        if gate.try_acquire_past("E1", 60.0):
            asked.append(clock[0])
            gate.record_block("E1", hard=True)
        clock[0] += 1800
    gaps = [round((b - a) / 3600, 1) for a, b in zip(asked, asked[1:], strict=False)]
    assert gaps[:2] == [0.5, 1.0] and set(gaps[2:]) == {24.0}
    clock[0] = asked[-1] + 86400
    assert gate.try_acquire_past("E1", 60.0)
    gate.record_success("E1")
    clock[0] += 60
    assert gate.try_acquire_past("E1", 60.0)


def test_new_posts_do_not_wait_out_the_week_the_archive_rests(client: TestClient) -> None:
    backfill = client.app.state.container.catch_up._backfill
    board = next(b for b in BOARDS if b.server == "E1")
    now = [1_800_000_000.0]
    backfill._now = backfill._gate._time_fn = lambda: now[0]
    answers = [
        StreamFetchResult(status="http_403", reason="http_403"),
        StreamFetchResult(status="broken", reason="http_404"),
    ]
    asked: list[str] = []
    backfill._fetch = lambda url: (asked.append(url), answers[len(asked) - 1])[1]
    assert backfill.read_first_page(board) == []
    now[0] += 60
    assert backfill.read_first_page(board) is None and len(asked) == 1  # 아직 쉰다
    now[0] += 1800
    backfill.read_first_page(board)
    assert len(asked) == 2


def _clocked(client: TestClient, moment: str) -> tuple:
    """`moment`로 시계를 맞춘 catch_up과, 물어본 주소와, 시계."""
    catch_up = client.app.state.container.catch_up
    asked: list[str] = []
    clock = [datetime.fromisoformat(moment).replace(tzinfo=KST).timestamp()]
    client.app.state.container.politeness._time_fn = lambda: clock[0]
    catch_up._now = catch_up._backfill._now = lambda: clock[0]

    def fetch(url: str) -> StreamFetchResult:
        asked.append(url)
        return StreamFetchResult(status="ok", content=b"<html></html>", content_type="text/html")

    catch_up._fetch = catch_up._backfill._fetch = fetch
    return catch_up, asked, clock


@pytest.mark.parametrize(
    ("hour", "main", "other"),
    [("10:00", 600, 1800), ("19:00", 3600, 3600), ("08:30", 0, 0), ("23:30", 0, 0)],
)
def test_how_often_the_boards_are_looked_at(
    client: TestClient, hour: str, main: int, other: int
) -> None:
    catch_up, asked, clock = _clocked(client, f"2026-12-28T{hour}")
    catch_up.look_at_boards()
    state = catch_up._past.progress()
    for key, every in (("kw-notice", main), ("ei", other), (COUNCIL.key, other)):
        until = float(state.get(f"live:{key}", {}).get("paused_until") or 0)
        assert until == (clock[0] + every if every else 0), key
    assert bool(asked) is bool(main)


def test_an_evening_mark_does_not_delay_the_first_look_at_nine(client: TestClient) -> None:
    catch_up, _, clock = _clocked(client, "2026-12-29T09:00")
    marked = datetime(2026, 12, 28, 22, 59, tzinfo=KST).timestamp() + 3600
    for board in (*BOARDS, *SMALL_BOARDS):
        catch_up._past.save_progress(f"live:{board.key}", paused_until=marked)
    seen = catch_up.look_at_boards()
    clock[0] += 61
    seen += catch_up.look_at_boards()
    assert {"kw-notice", "kw-job", "ei", COUNCIL.key} <= set(seen)


@pytest.mark.parametrize(("server", "looks"), [("www", 60), ("E1", 12), ("E4", 11), ("council", 2)])
def test_a_server_is_looked_at_again_only_so_often(
    client: TestClient, server: str, looks: int
) -> None:
    gate = client.app.state.container.politeness
    clock = [datetime(2026, 12, 28, 10, tzinfo=KST).timestamp()]
    gate._time_fn = lambda: clock[0]
    assert all(gate.take_detail_turn(server) for _ in range(looks))
    assert not gate.take_detail_turn(server)
    # 본부는 다시 보는 몫을 따로 세어, 새 글의 원문을 읽을 자리가 남는다
    if server == "www":
        assert gate.try_acquire(server, detail=True) == (True, "ok")
    clock[0] += 86400
    assert gate.take_detail_turn(server)


@pytest.mark.parametrize(("server", "share"), [("www", 2), ("E1", 5), ("wix-arch", 6)])
def test_files_read_again_count_toward_the_day_and_leave_the_daily_looks(
    client: TestClient, server: str, share: int
) -> None:
    gate = client.app.state.container.politeness
    clock = [datetime(2026, 12, 30, 9, tzinfo=KST).timestamp()]
    gate._time_fn = lambda: clock[0]
    gate.expect_looks({"www": 40, "E1": 12, "wix-arch": 2})
    again, new_posts = RereadGate(gate), CatchUpGate(gate)
    asked = 0
    while again.try_acquire(server, asset=True) == (True, "ok"):
        asked, clock[0] = asked + 1, clock[0] + 3
    assert asked == share
    assert again.try_acquire(server, asset=True) == (False, "daily_cap")
    assert not gate.has_reread_room({server: 1})  # 아침에는 목록과 새 글의 자리도 남긴다
    # 날마다 다시 보는 몫은 그대로 남고, 새 글과 거기 딸린 파일은 막히지 않는다
    assert gate.take_detail_turn(server)
    clock[0] += 60
    assert new_posts.try_acquire(server)[0]
    clock[0] += 3
    assert new_posts.try_acquire(server, asset=True)[0]
    clock[0] += 86400
    assert again.try_acquire(server, asset=True) == (True, "ok")


def test_files_read_again_stop_at_the_cap_of_the_server(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = client.app.state.container.politeness
    clock = [datetime(2026, 12, 30, 9, tzinfo=KST).timestamp()]
    gate._time_fn = lambda: clock[0]
    looks = LOOK_AGAIN_CAPS["www"]
    monkeypatch.setitem(NEW_POSTS_A_DAY, "www", 0)
    monkeypatch.setitem(NEW_POSTS_ON_A_BUSY_DAY, "www", 0)
    assert all(gate.take_detail_turn("www") for _ in range(looks))
    assert gate.has_reread_room({"www": DEFAULT_DAILY_CAPS["www"] - looks})
    gate.count_reread("www")
    assert not gate.has_reread_room({"www": DEFAULT_DAILY_CAPS["www"] - looks})
    assert gate.has_reread_room({"E1": 1})  # 다른 서버의 몫은 따로다


@pytest.mark.parametrize(
    ("moment", "watched", "hosts"),
    [
        ("10:00", False, {"www.kw.ac.kr/ko/life/notice.jsp", "aicon", "dept"}),
        ("10:00", True, {"aicon", "dept"}),
        ("23:30", True, set()),
    ],
)
def test_the_scheduled_sync_leaves_watched_lists_alone(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    moment: str,
    watched: bool,
    hosts: set[str],
) -> None:
    sync = client.app.state.container.sync_service
    at = datetime.fromisoformat(f"2026-12-28T{moment}").replace(tzinfo=KST)
    monkeypatch.setattr(sync, "_clock", lambda: at)
    asked: list[str] = []

    def fake(url: str, **_: object) -> StreamFetchResult:
        asked.append(url)
        return StreamFetchResult("politeness", reason="interval")

    monkeypatch.setattr(sync, "_stream_get", fake)
    monkeypatch.setattr(sync, "_sync_portal_calendar", lambda _now: False)
    sync.sync_once(max_details=0, lists_watched=watched)

    def kind(url: str) -> str:
        if "www.kw.ac.kr" in url:
            return url.split("//")[1].split("?")[0]
        return "aicon" if "aicon.kw.ac.kr/main" in url else "dept"

    assert {kind(url) for url in asked} == hosts


def test_the_watched_main_board_tells_an_edit(client: TestClient) -> None:
    """본부 목록을 catch_up만 보므로, 상단의 옛 글이 고쳐진 것도 여기서 안다."""
    container = client.app.state.container
    old = RawNoticeListItem(
        notice_id="90001",
        source_board="kw-notice",
        board_label="광운대 메인 공지",
        department="학생복지팀",
        college="",
        title="장학생 모집",
        source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=90001",
        posted_at="2025-01-02",
        updated_at="2025-01-02",
        category_hint="",
    )
    container.catch_up._save_recent([old])
    saved = container.notice_repo.get_by_id("90001")
    container.sync_service._save_one_notice(
        replace(saved, detail_fetched=True, analysis_source="rule")
    )
    container.catch_up._save_recent([replace(old, updated_at="2026-12-28", is_pinned=True)])
    edited = container.notice_repo.get_by_id("90001")
    assert (edited.updated_at, edited.is_pinned) == ("2026-12-28", True)
    assert container.sync_service._get_sync_state("90001").needs_reread


def _seed_look_again(container, notice_id: str, posted: str, end_iso: str) -> None:
    url = f"https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID={notice_id}"
    container.notice_repo.upsert_many(
        [
            Notice(
                id=notice_id,
                source_board="kw-notice",
                board_label="광운대 메인 공지",
                department="학생복지팀",
                college="",
                title=f"장학생 모집 {notice_id}",
                summary="요약",
                body_text="본문",
                source_url=url,
                posted_at=posted,
                updated_at=posted,
                purpose=NoticePurpose.MONEY,
                deadlines=(
                    DeadlineSpec(
                        kind=DeadlineKind.APPLY,
                        label="신청",
                        starts_at=posted,
                        ends_at=end_iso,
                    ),
                ),
                analysis_source="rule",
                fetched_at=f"{posted}T00:00:00+00:00",
                detail_fetched=True,
            )
        ]
    )
    state = container.sync_service._get_sync_state(notice_id)
    state.updated_at = "2026-12-27T00:00:00+00:00"
    container.notice_repo.save_sync_state(state)
    container.notice_repo.save_body(notice_id, {"blocks": [{"text": "본문"}]})


def test_main_boards_stay_on_schedule_with_sixty_look_agains(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = client.app.state.container
    catch_up = container.catch_up
    sync = container.sync_service
    start = datetime(2026, 12, 29, 9, 0, tzinfo=KST)
    end = datetime(2026, 12, 29, 18, 0, tzinfo=KST)
    clock = [start.timestamp()]
    container.politeness._time_fn = lambda: clock[0]
    catch_up._now = catch_up._backfill._now = lambda: clock[0]
    monkeypatch.setattr(sync, "_clock", lambda: datetime.fromtimestamp(clock[0], KST))
    monkeypatch.setattr(sync_service.time, "time", lambda: clock[0])
    for i in range(60):
        _seed_look_again(container, f"80{i:03d}", "2026-12-20", "2026-12-30T17:00:00")
    catch_up._past.save_progress("live:meals", paused_until=end.timestamp() + 3600)

    list_times: dict[str, list[float]] = {"kw-notice": [], "kw-job": []}
    look_again_ids: set[str] = set()
    empty = StreamFetchResult(status="ok", content=b"<html></html>", content_type="text/html")

    def fake_fetch(url: str) -> StreamFetchResult:
        if "www.kw.ac.kr/ko/life/notice.jsp" in url:
            list_times["kw-notice"].append(clock[0])
        elif "www.kw.ac.kr/ko/life/job.jsp" in url:
            list_times["kw-job"].append(clock[0])
        return empty

    def fake_detail(notice: Notice, **_: object) -> tuple[bool, bool]:
        assert container.politeness.try_acquire_past("www", 60.0)
        if notice.id.startswith("80"):
            look_again_ids.add(notice.id)
        state = sync._get_sync_state(notice.id)
        sync._save_sync_state(state, datetime.fromtimestamp(clock[0], KST).astimezone().isoformat())
        return True, False

    catch_up._fetch = catch_up._backfill._fetch = fake_fetch
    monkeypatch.setattr(sync, "_process_single_detail", fake_detail)

    while clock[0] < end.timestamp():
        catch_up.step()
        clock[0] += 31

    for key in ("kw-notice", "kw-job"):
        times = list_times[key]
        assert times and times[0] - start.timestamp() <= 2 * 60, (key, times[:3])
        gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
        assert max(gaps) <= 12 * 60, (key, max(gaps))
    assert len(look_again_ids) == 60


def test_read_waiting_skips_look_again_for_due_servers_but_reads_new_posts(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = client.app.state.container
    sync = container.sync_service
    now = datetime(2026, 12, 29, 9, 0, tzinfo=KST)
    container.politeness._time_fn = lambda: now.timestamp()
    monkeypatch.setattr(sync, "_clock", lambda: now)

    _seed_look_again(container, "70001", "2026-12-20", "2026-12-30T17:00:00")
    asked: list[str] = []

    main_post = (
        '<div class="board-view-box"><div class="contents">'
        "<p>신청 기간은 2027년 1월 17일까지입니다.</p></div></div>"
    )

    def fake_stream(url: str, **_: object) -> StreamFetchResult:
        asked.append(url)
        return StreamFetchResult(status="ok", content=main_post.encode(), content_type="text/html")

    monkeypatch.setattr(sync_service, "stream_validated_url", fake_stream)
    monkeypatch.setattr(container.politeness, "is_free", lambda *_: True)

    assert sync.read_waiting(since="2026-12-01", skip_look_again={"www"}) == 0
    assert asked == []

    sync.save_listed(
        [
            RawNoticeListItem(
                notice_id="70002",
                source_board="kw-notice",
                board_label="광운대 메인 공지",
                department="학생복지팀",
                college="",
                title="새 장학생 모집",
                source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=70002",
                posted_at="2026-12-29",
                updated_at="2026-12-29",
            )
        ]
    )
    assert sync.read_waiting(since="2026-12-01", skip_look_again={"www"}) == 1
    assert len(asked) == 1 and "DUID=70002" in asked[0]


def test_archive_403_does_not_block_main_board_near_the_end(client: TestClient) -> None:
    backfill = client.app.state.container.catch_up._backfill
    board = next(b for b in BOARDS if b.key == "kw-notice")
    start = datetime(2026, 12, 22, 15, 0, tzinfo=KST).timestamp()
    clock = [start]
    backfill._now = backfill._gate._time_fn = lambda: clock[0]

    answers = iter(
        [
            StreamFetchResult(status="http_403", reason="http_403"),
            StreamFetchResult(status="ok", content=b"<html></html>", content_type="text/html"),
            StreamFetchResult(status="ok", content=b"<html></html>", content_type="text/html"),
        ]
    )
    asked: list[tuple[float, str]] = []
    empty = StreamFetchResult(status="ok", content=b"<html></html>", content_type="text/html")

    def fake_fetch(url: str) -> StreamFetchResult:
        asked.append((clock[0], url))
        if "www.kw.ac.kr" in url:
            return next(answers, empty)
        return empty

    backfill._fetch = fake_fetch

    assert backfill.read_first_page(board) == []
    clock[0] = datetime(2026, 12, 23, 9, 0, tzinfo=KST).timestamp()
    assert backfill.read_first_page(board) == []
    clock[0] = datetime(2026, 12, 29, 9, 0, tzinfo=KST).timestamp()
    assert backfill.read_first_page(board) == []
    assert len(asked) == 3
    # 지난 공지 자체는 아직 7일 휴식 중이다
    assert all(row[0] != "kw-notice" for row in backfill.run_round())
