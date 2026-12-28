from __future__ import annotations

import unicodedata
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.crawler.board_parsers import clean_notice_title
from app.adapters.crawler.politeness_gate import PAGE_GAP_S, ServerPolitenessGate
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.adapters.db.connection import SqliteManager
from app.adapters.db.daily_counter import SqliteDailyCounter
from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.adapters.db.repositories import SqliteNoticeRepository
from app.adapters.db.transfer import import_rows
from app.domain.notice import EligibilityCriteria, NoticePurpose
from app.domain.search import build_search
from app.domain.series import PastNotice, differs, forecast, is_call, series_key
from app.ports.gateways import AnalysisResult
from app.seed.past_facts import past_facts
from app.services._sync_support import StreamFetchResult
from app.services.past_backfill import BOARDS, PastNoticeBackfill
from app.services.past_service import (
    FACTS_A_DAY,
    PastNoticeService,
    _same_season,
    _upcoming_purpose,
    display_name,
)


def _past(notice_id: str, title: str, posted_at: str) -> PastNotice:
    return PastNotice(notice_id, title, "학생복지팀", "https://x", posted_at, series_key(title))


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (
            "2026학년도 문주장학재단 신규장학생 선발 안내",
            "2024학년도 문주장학재단 신규 장학생 선발 안내",
        ),
        (
            "[교외장학_교내모집] 2026년도 형남진장학재단 장학생 선발 안내_생활비성",
            "2024년도 형남진장학재단 장학생 선발 안내",
        ),
        ("제35기 미래에셋 해외교환 장학생 모집 안내", "제33기 미래에셋 해외교환 장학생 선발 안내"),
        (
            "2026년도 재단법인 하림장학재단 장학생 신규 선발 안내(생활비성)",
            "2025년도 재단법인 하림장학재단 장학생 추천 안내",
        ),
    ],
)
def test_same_series_across_years(a: str, b: str) -> None:
    assert series_key(a) == series_key(b) != ""


def test_short_scholarship_names_keep_the_word() -> None:
    assert series_key("2026학년도 1학기 국가장학금 2차 신청 안내") == "국가장학금"
    assert series_key("2026학년도 1학기 보훈장학금 신청 안내") == "보훈장학금"


def test_generic_titles_have_no_series() -> None:
    assert series_key("2026학년도 1학기 교내장학금 신청 안내") == ""
    assert series_key("2026학년도 1학기 장학생 선발 안내") == ""


def test_forecast_needs_repeats_and_no_current_notice() -> None:
    past = [
        _past("1", "2026학년도 문주장학재단 신규장학생 선발 안내", "2026-01-20"),
        _past("2", "2025학년도 문주장학재단 신규장학생 선발 안내", "2025-01-17"),
        _past("6", "2024학년도 문주장학재단 신규장학생 선발 안내", "2024-01-22"),
        _past("3", "2026년 한번재단 장학생 모집", "2026-01-22"),
        _past("4", "2026년도 삼송장학회 장학생 선발", "2026-01-25"),
        _past("5", "2025년도 삼송장학회 장학생 선발", "2025-01-14"),
    ]
    live = [("2027년도 삼송장학회 장학생 선발 안내", "2026-12-24")]
    found = forecast(past, live, date(2026, 12, 26))
    assert [(u.last.id, u.expected_on, u.years) for u in found] == [
        ("1", date(2027, 1, 20), (2026, 2025, 2024))
    ]
    assert [n.id for n in found[0].history] == ["1", "2", "6"]  # 해마다 하나씩, 가까운 해부터


def _db(tmp_path: Path) -> SqliteManager:
    db = SqliteManager(tmp_path / "t.db")
    db.initialize()
    return db


def _job(db: SqliteManager, clock: list[float], fetch) -> PastNoticeBackfill:
    gate = ServerPolitenessGate(db, time_fn=lambda: clock[0])
    return PastNoticeBackfill(
        SqlitePastNoticeRepository(db),
        AllowlistedUrlGuard(),
        gate,
        fetch=fetch,
        now=lambda: clock[0],
    )


def _page(uid: int, day: str) -> bytes:
    row = f'<tr><td>1</td><td><a href="?BoardMode=view&UID={uid}">2025 글 {uid}</a></td>'
    return f'<table class="board_table">{row}<td>{day}</td></tr></table>'.encode()


def test_one_request_per_server_every_minute(tmp_path: Path) -> None:
    clock, asked = [1_800_000_000.0], []

    def fetch(url: str) -> StreamFetchResult:
        asked.append(url)
        return StreamFetchResult(status="ok", content=_page(len(asked), "2025-03-01"))

    job = _job(_db(tmp_path), clock, fetch)
    job.run_round()
    servers = len({b.server for b in BOARDS})
    assert len(asked) == servers
    clock[0] += PAGE_GAP_S - 1
    assert job.run_round() == []
    clock[0] += 1
    # 이 가짜 쪽을 읽지 못하는 게시판의 서버는 쉬고, 나머지는 다음 게시판을 읽는다
    assert {row[0] for row in job.run_round()} >= {"ee", "english", "psy"}


def test_a_refusal_rests_only_that_server(tmp_path: Path) -> None:
    clock, asked = [1_800_000_000.0], []

    def fetch(url: str) -> StreamFetchResult:
        asked.append(url)
        if "www.kw.ac.kr" in url:
            return StreamFetchResult(status="http_403", reason="http_403")
        return StreamFetchResult(status="ok", content=_page(len(asked), "2025-03-01"))

    job = _job(_db(tmp_path), clock, fetch)
    for _ in range(4):
        job.run_round()
        clock[0] += PAGE_GAP_S
    assert sum("www.kw.ac.kr" in u for u in asked) == 1
    assert len(asked) > 10


def test_every_board_address_is_allowed() -> None:
    guard = AllowlistedUrlGuard()
    for board in BOARDS:
        assert guard.validate(board.url(2)).startswith(f"https://{board.host}/")
        assert guard.server_group(board.url(2)) in {board.server, board.host}


_WORK = [
    _past("w1", "2026학년도 1학기 국가근로장학금 신청 안내", "2026-01-20"),
    _past("w2", "2025학년도 1학기 국가근로장학금 신청 안내", "2025-01-21"),
]


def _still_expected(*live: tuple[str, str]) -> bool:
    return [u.last.id for u in forecast(_WORK, list(live), date(2026, 12, 29))] == ["w1"]


@pytest.mark.parametrize(
    "title",
    [
        "2026학년도 2학기 국가근로장학금 지급 안내",
        "2026학년도 2학기 국가근로장학금 선발 결과 발표",
        "2026학년도 2학기 국가근로장학금 장학생 선발 확정 안내",
        "2026학년도 2학기 국가근로장학금 지급 (예정)안내",
        "2027학년도 1학기 국가근로장학금 사전 교육 안내",
    ],
)
def test_a_payment_or_result_post_is_not_this_years_notice(title: str) -> None:
    assert _still_expected((title, "2026-12-26"))


@pytest.mark.parametrize(
    "title",
    [
        "2027학년도 1학기 국가근로장학금 신청 안내",
        "2027학년도 1학기 국가근로장학금 신청 안내(기간 연장)",
        "2027학년도 1학기 국가근로장학금 신청 일정 변경 안내",
        "2027학년도 1학기 국가근로장학금 추가 신청 안내",
        "2027학년도 1학기 국가근로장학금 신청 안내(장학금 지급 예정)",
    ],
)
def test_an_application_post_ends_the_wait_even_when_changed(title: str) -> None:
    assert not _still_expected((title, "2026-12-26"))


def test_another_round_or_semester_does_not_end_the_wait() -> None:
    past = [
        _past("a", "2026학년도 1학기 국가장학금 2차 신청 안내", "2026-01-28"),
        _past("b", "2025학년도 1학기 국가장학금 2차 신청 안내", "2025-02-03"),
    ]
    first_round = ("2027학년도 1학기 국가장학금 1차 신청 안내(기간 연장)", "2026-12-20")
    assert len(forecast(past, [first_round], date(2026, 12, 29))) == 1
    second_round = ("2027학년도 1학기 국가장학금 2차 신청 안내", "2026-12-28")
    assert forecast(past, [second_round], date(2026, 12, 29)) == []


def test_only_application_posts_are_the_basis_of_a_forecast() -> None:
    past = [
        _past("1", "2026학년도 파견 교환학생 면접전형 안내", "2026-01-20"),
        _past("2", "2025학년도 파견 교환학생 면접전형 안내", "2025-01-21"),
    ]
    assert forecast(past, [], date(2026, 12, 29)) == []


def test_the_second_half_of_the_year_is_not_a_review() -> None:
    past = [
        _past("1", "2025학년도 후기(2026년 8월) 졸업연기 및 조기졸업 신청 안내", "2026-02-24"),
        _past("2", "2024학년도 후기(2025년 8월) 졸업연기 및 조기졸업 신청 안내", "2025-02-21"),
    ]
    assert len(forecast(past, [], date(2026, 12, 29))) == 1


@pytest.mark.parametrize(
    ("title", "call"),
    [
        ("장학생 선발 결과 및 추가모집 안내", True),
        ("장학생 선발 결과 안내", False),
        ("후기 신(편)입생 교내장학금 신청 안내_정시모집 합격자", True),
        ("주거안정장학금 신청 및 우선지원/지급제외 기준 안내", True),
        ("2026 취업성공수기 공모전 안내", True),
        ("수강후기 에세이 공모전 수상자 안내", False),
        ("행복기숙사 입사자 합격 안내", False),
        ("장학생 선정 안내", False),
        ("미래도약 장학금 안내(취소)", False),
        ("편의점사업부 신입사원 모집 및 채용설명회 안내", True),
        ("학습공동체 프로그램 선정팀 공지", False),
    ],
)
def test_calls_for_applications(title: str, call: bool) -> None:
    assert is_call(title) is call


def test_semesters_and_rounds_are_told_apart_only_when_both_say_so() -> None:
    assert differs("2026학년도 2학기 화도장학금", "2026학년도 1학기 화도장학금")
    assert differs("2025-2학기 모집", "2025-1학기 모집")
    assert differs("하계 계절학기 학점교류", "동계 계절학기 학점교류")
    assert differs("상반기 입주기업 모집", "하반기 입주기업 모집")
    assert not differs("국가장학금 2차 신청", "국가장학금 신청")
    assert not differs("제6차 산업 공모전", "제7차 산업 공모전")
    assert not differs("2차전지 직무 아카데미", "3차원 직무 아카데미")
    assert differs("2024학년도 전기 졸업시험", "2024학년도 후기 졸업시험")
    assert differs("행복기숙사 입사자 모집", "행복기숙사 입사자 모집 (외국인)")


@pytest.mark.parametrize(
    ("title", "shown"),
    [
        ("2026학년도 1학기 보훈장학금 신청 안내", True),
        ("2026학년도 1학기 다전공 신청 안내", False),  # 학사일정에 날짜가 있다
        ("2026학년도 1학기 석박사통합과정 중도포기 신청 안내", False),
        ("2026학년도 1학기 어울림 멘토링 신청 안내(International student)", False),
    ],
)
def test_expected_notices_leave_out_only_what_is_covered_elsewhere(
    title: str, shown: bool, client: TestClient
) -> None:
    container = client.app.state.container
    day = date.today() + timedelta(days=25)
    container.catch_up._past.add_all(
        ("kw-notice", _past(f"p{n}", title, (day - timedelta(days=365 * n)).isoformat()))
        for n in (1, 2, 3)
    )
    names = [u.last.title for u in container.past_service.expected(date.today())]
    assert names == ([title] if shown else [])


def test_previous_posts_come_from_the_same_season() -> None:
    assert _same_season("2026-11-20", "2025-11-25")
    assert _same_season("2026-12-22", "2026-01-06")
    assert not _same_season("2026-11-20", "2026-01-28")
    assert not _same_season("2026-12-22", "2026-12-20")


def test_last_years_title_does_not_look_current() -> None:
    assert display_name("[교외장학] 2026년도 형남진장학재단 장학생 선발 안내_생활비성") == (
        "형남진장학재단 장학생 선발"
    )


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("2026학년도 문주장학재단 장학생 선발 안내(1.20.까지)", "문주장학재단 장학생 선발"),
        ("2026년 A재단 장학생 모집(신청기간: 1/5~1/20)", "A재단 장학생 모집"),
        ("2026년 A재단 장학생 모집(마감 1월 20일)", "A재단 장학생 모집"),
        ("2026-1학기 교환학생 모집 안내", "교환학생 모집"),
        ("26년도 B재단 장학생 선발", "B재단 장학생 선발"),
        ("2026학년도 삼송장학회 장학생 모집 안내 (~3/3, 15:00)", "삼송장학회 장학생 모집"),
        ("국민권익위원회 2030 자문단 모집", "국민권익위원회 2030 자문단 모집"),
        ("제21기 지방시대 대학생 서포터즈 모집", "지방시대 대학생 서포터즈 모집"),
        ("광운대 학군사관후보생 66·67기 선발 안내", "광운대 학군사관후보생 선발"),
        ("2025년 외국인 창업대학(1기, 2기) 모집 안내", "외국인 창업대학 모집"),
        ("2030 청렴인재 아카데미 교육생 모집", "2030 청렴인재 아카데미 교육생 모집"),
        ("2026년 1분기 운동건강센터 회원모집", "1분기 운동건강센터 회원모집"),
    ],
)
def test_last_years_dates_are_removed_from_names(title: str, name: str) -> None:
    assert display_name(title) == name


def test_the_gap_survives_a_restart_and_is_shared_with_live_reading(tmp_path: Path) -> None:
    db, clock, asked = _db(tmp_path), [1_800_000_000.0], []

    def fetch(url: str) -> StreamFetchResult:
        asked.append(url)
        return StreamFetchResult(status="ok", content=_page(len(asked), "2025-03-01"))

    live = ServerPolitenessGate(db, time_fn=lambda: clock[0])
    assert live.try_acquire("www") == (True, "ok")
    clock[0] += 5
    _job(db, clock, fetch).run_round()
    assert not any("www.kw.ac.kr" in u for u in asked)
    first = len(asked)
    clock[0] += 2
    _job(db, clock, fetch).run_round()  # 다시 띄운 직후
    assert len(asked) == first


def test_a_refused_backfill_also_rests_live_reading(tmp_path: Path) -> None:
    db, clock = _db(tmp_path), [1_800_000_000.0]
    _job(db, clock, lambda url: StreamFetchResult(status="http_403", reason="http_403")).run_round()
    clock[0] += 120
    live = ServerPolitenessGate(db, time_fn=lambda: clock[0])
    assert live.try_acquire("www") == (False, "cooldown")


def test_an_outage_never_ends_a_board(tmp_path: Path) -> None:
    db, clock = _db(tmp_path), [1_800_000_000.0]
    job = _job(db, clock, lambda url: StreamFetchResult(status="broken", reason="http_error"))
    for _ in range(300):
        job.run_round()
        clock[0] += 60
    state = SqlitePastNoticeRepository(db).progress()
    assert not any(row["done_reason"] for row in state.values())


def test_the_same_page_once_is_not_the_end(tmp_path: Path) -> None:
    db, clock = _db(tmp_path), [1_800_000_000.0]
    pages = iter([1, 1, 2, 3, 3, 3])
    seen: list[int] = []

    def fetch(url: str) -> StreamFetchResult:
        if "www.kw.ac.kr" not in url and "chem.kw.ac.kr" not in url:
            return StreamFetchResult(status="broken", reason="http_404")
        if "www.kw.ac.kr" in url:
            return StreamFetchResult(status="broken", reason="http_404")
        seen.append(next(pages))
        html = _page(seen[-1], "2025-03-01").replace(b"board_table", b"list_tbl")
        return StreamFetchResult(status="ok", content=html.replace(b"BoardMode=view&UID=", b"idx="))

    job = _job(db, clock, fetch)
    for _ in range(8):
        job.run_round()
        clock[0] += PAGE_GAP_S
    assert seen == [1, 1, 2, 3, 3, 3]
    assert SqlitePastNoticeRepository(db).progress()["chem"]["done_reason"] == "end"


class _Analyzer:
    def __init__(self, source: str) -> None:
        self.calls, self.source = 0, source

    def analyze(self, **_: object) -> AnalysisResult:
        self.calls += 1
        return AnalysisResult(
            purpose=NoticePurpose.MONEY,
            summary="",
            benefit_text="100만원",
            apply_method="",
            apply_url="",
            eligibility=EligibilityCriteria(),
            deadlines=(),
            confidence=0.9,
            source=self.source,
        )


@pytest.mark.parametrize(("source", "calls"), [("anthropic", FACTS_A_DAY), ("rule", FACTS_A_DAY)])
def test_last_years_facts_never_use_up_the_ai_budget(
    tmp_path: Path, source: str, calls: int
) -> None:
    db, clock, asked = _db(tmp_path), [1_800_000_000.0], []
    repo = SqlitePastNoticeRepository(db)
    url = "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID="
    names = [chr(0xAC00 + 588 * (i % 19)) + chr(0xAC00 + 28 * i) for i in range(40)]
    repo.add_all(
        (
            "kw-notice",
            PastNotice(
                f"{year}{i}",
                f"{year}년 {name}나눔재단 장학생 모집",
                "학생복지팀",
                f"{url}{year}{i}",
                f"{year}-01-{10 + i % 15}",
                series_key(f"{name}나눔재단 장학생 모집"),
            ),
        )
        for i, name in enumerate(names)
        for year in (2024, 2025, 2026)
    )

    def fetch(target: str) -> StreamFetchResult:
        asked.append(target)
        return StreamFetchResult(status="ok", content="<div class='contents'>본문</div>".encode())

    analyzer = _Analyzer(source)
    job = _job(db, clock, fetch)
    job.read_body = lambda notice_id, target: asked.append(target) or "본문"  # type: ignore
    service = PastNoticeService(
        repo, SqliteNoticeRepository(db), job, analyzer, SqliteDailyCounter(db)
    )
    for _ in range(600):
        service.read_one_fact(date(2026, 12, 26))
    assert analyzer.calls == calls
    assert len(asked) == len(set(asked)) == calls


def test_older_years_are_read_after_last_year(tmp_path: Path) -> None:
    db, clock = _db(tmp_path), [1_800_000_000.0]
    repo, asked = SqlitePastNoticeRepository(db), []
    repo.add_all(
        (
            "kw-notice",
            _past(f"{year}-{name}", f"{year}년 {name}재단 장학생 모집", f"{year}-01-{day}"),
        )
        for name, day in (("가나다", 12), ("라마바", 20))
        for year in (2024, 2025, 2026)
    )
    job = _job(db, clock, lambda _: StreamFetchResult(status="ok"))
    job.read_body = lambda notice_id, _: asked.append(notice_id) or "본문"  # type: ignore
    service = PastNoticeService(
        repo, SqliteNoticeRepository(db), job, _Analyzer("anthropic"), SqliteDailyCounter(db)
    )
    for _ in range(9):
        service.read_one_fact(date(2026, 12, 26))
    assert [i[:4] for i in asked] == ["2026", "2026", "2025", "2025", "2024", "2024"]


def test_import_keeps_what_this_server_already_knows(tmp_path: Path) -> None:
    db = _db(tmp_path)
    repo = SqlitePastNoticeRepository(db)
    repo.add_all([("kw-notice", _past("1", "2026년 문주장학재단 장학생 선발", "2026-01-20"))])
    repo.set_facts("1", "200만원", "2026-01-28")
    repo.save_progress("kw-notice", next_page=300)
    repo.save_progress("server:E1", paused_until=9e9)
    row = {
        "source_board": "kw-notice",
        "title": "x",
        "source_url": "https://x",
        "posted_at": "2026-01-20",
    }
    import_rows(
        db,
        {
            "past_notices": [{"id": "1", **row}, {"id": "2", **row}],
            "past_progress": [
                {"board": "kw-notice", "next_page": 5},
                {"board": "server:E1", "paused_until": 0},
            ],
        },
    )
    assert repo.count() == 2
    assert repo.same_series(series_key("문주장학재단 장학생"))[0].benefit_text == "200만원"
    state = repo.progress()
    assert state["kw-notice"]["next_page"] == 300
    assert state["server:E1"]["paused_until"] == 9e9


def test_one_unreadable_row_cancels_the_import(tmp_path: Path) -> None:
    db = _db(tmp_path)
    bad = {
        "id": "9",
        "source_board": "kw-notice",
        "board_label": "",
        "title": "t",
        "source_url": "https://x",
        "posted_at": "2026-12-01",
        "updated_at": "2026-12-01",
        "deadlines_json": "[{broken",
    }
    with pytest.raises(ValueError):
        import_rows(db, {"notices": [bad]})
    assert SqliteNoticeRepository(db).get_by_id("9") is None


def test_search_finds_older_posts_behind_many_recent_ones(tmp_path: Path) -> None:
    repo = SqlitePastNoticeRepository(_db(tmp_path))
    rows = [_past(f"n{i}", f"장학 새 글 {i}", "2026-12-20") for i in range(80)]
    repo.add_all(("kw-notice", n) for n in [*rows, _past("old", "장학 옛 글", "2025-03-24")])
    assert [n.id for n in repo.search(["장학"], "2026-10-27")] == ["old"]


def test_a_forecast_disappears_when_its_time_has_passed() -> None:
    from app.domain.series import part_of_month_end

    ends = [part_of_month_end(date(2026, 12, d)).day for d in (1, 10, 11, 20, 21, 31)]
    assert ends == [10, 10, 20, 20, 31, 31]
    assert part_of_month_end(date(2027, 2, 21)) == date(2027, 2, 28)
    title = "포천시립박물관 서포터즈 모집"
    past = [
        PastNotice(str(y), title, "학생복지팀", "", f"{y}-12-17", series_key(title))
        for y in (2023, 2024, 2025)
    ]
    assert len(forecast(past, [], date(2026, 12, 20))) == 1  # `12월 중순`의 마지막 날
    assert forecast(past, [], date(2026, 12, 21)) == []


def test_facts_read_beforehand_replace_what_the_server_guessed(tmp_path: Path) -> None:
    repo = SqlitePastNoticeRepository(_db(tmp_path))
    repo.add_all(
        ("kw-notice", _past(str(i), f"2026년 {i}기 장학생 선발", f"2026-01-2{i}"))
        for i in (1, 2, 3)
    )
    repo.set_facts("1", "200만원", "2026-03-22")  # 결과물을 내는 날이다
    repo.set_facts("2", "", "")
    ready = {
        "1": ("2026-02-05", ""),
        "2": ("2026-01-30", "50만원"),
        "3": ("", ""),
        "없는 번호": ("2026-01-01", ""),
    }
    assert repo.fill_facts(ready) == 3
    found = {n.id: n for n in repo.search([("장학생",)], "2026-12-01", limit=5)}
    assert (found["1"].ends_at, found["1"].benefit_text) == ("2026-02-05", "200만원")
    assert (found["2"].ends_at, found["2"].benefit_text) == ("2026-01-30", "50만원")
    assert repo.fill_facts(ready) == 0  # 켤 때마다 다시 쓰지 않는다


def test_the_past_list_is_handed_out_in_parts(tmp_path: Path) -> None:
    repo = SqlitePastNoticeRepository(_db(tmp_path))
    repo.add_all(
        ("kw-notice", _past(str(i), f"2026년 {i}기 모집", "2026-01-20")) for i in range(100, 105)
    )
    first = repo.listed("", 3)
    assert [r["id"] for r in first] == ["100", "101", "102"]
    assert set(first[0]) == {
        "id",
        "source_board",
        "title",
        "department",
        "source_url",
        "posted_at",
        "ends_at",
    }
    assert [r["id"] for r in repo.listed("102", 3)] == ["103", "104"]


def test_past_facts_hold_only_days_and_amounts() -> None:
    facts = past_facts()
    assert facts
    assert all(not day or day[:2] == "20" for day, _ in facts.values())
    assert all(len(amount) <= 60 for _, amount in facts.values())


@pytest.mark.parametrize(
    ("title", "department", "purpose"),
    [
        ("2026학년도 문주장학재단 장학생 선발 안내", "학생복지팀", "money"),
        ("2026학년도 2학기 교환학생 파견 모집 안내", "글로벌전략팀", "global"),
        ("2026학년도 2학기 입사자 모집 공고", "빛솔재", "life"),
        ("2026학년도 동계 현장실습 참여학생 모집", "현장실습지원팀", "career"),
        ("2026학년도 전기 졸업사정 안내", "교육지원팀", "academic"),
        ("2026학년도 홍보대사 서포터즈 모집", "홍보기획실", "experience"),
    ],
)
def test_upcoming_notices_carry_their_own_purpose(
    title: str, department: str, purpose: str
) -> None:
    assert _upcoming_purpose(title, department) == purpose


def test_server_rest_separates_archive_block_from_trouble_pause(tmp_path: Path) -> None:
    db = _db(tmp_path)
    clock = [1_800_000_000.0]
    board = next(b for b in BOARDS if b.key == "kw-notice")
    asked: list[str] = []

    def ok(_url: str) -> StreamFetchResult:
        asked.append("ok")
        return StreamFetchResult(status="ok", content=b"<html></html>", content_type="text/html")

    def forbidden(_url: str) -> StreamFetchResult:
        asked.append("403")
        return StreamFetchResult(status="http_403", reason="http_403")

    def outage(_url: str) -> StreamFetchResult:
        asked.append("503")
        return StreamFetchResult(status="broken", reason="http_503")

    job = _job(db, clock, outage)
    assert job.read_first_page(board) == []  # 짧은 휴식 30분(fails=1)
    clock[0] += 60
    assert job.read_first_page(board) is None

    # 이어서 403이 와도 지난 공지 휴식으로만 구분되어 7일 뒤 마지막 6시간에 새 글을 막지 않는다
    clock[0] += 1800
    job._fetch = forbidden
    assert job.read_first_page(board) == []
    clock[0] += 7 * 86400 - 5 * 3600
    job._fetch = ok
    assert job.read_first_page(board) == []
    assert asked[-1] == "ok"


def test_legacy_server_rest_rows_do_not_block_live_reads(tmp_path: Path) -> None:
    db = _db(tmp_path)
    repo = SqlitePastNoticeRepository(db)
    clock = [1_800_000_000.0]
    board = next(b for b in BOARDS if b.key == "kw-notice")
    job = _job(
        db,
        clock,
        lambda _url: StreamFetchResult(
            status="ok", content=b"<html></html>", content_type="text/html"
        ),
    )

    # 종류를 따로 적기 전 403 기록(fails=0, 7일 휴식 중 마지막 3시간)
    repo.save_progress("server:www", fails=0, paused_until=clock[0] + 3 * 3600)
    assert job.read_first_page(board) == []

    # 종류를 따로 적기 전 짧은 장애 기록(fails=1)
    clock[0] += 120
    repo.save_progress("server:www", fails=1, paused_until=clock[0] + 600)
    assert job.read_first_page(board) is None
    clock[0] += 601
    assert job.read_first_page(board) == []


def test_relay_pause_and_recovery_keep_archive_block(tmp_path: Path) -> None:
    db = _db(tmp_path)
    repo = SqlitePastNoticeRepository(db)
    clock = [1_800_000_000.0]
    board = next(b for b in BOARDS if b.key == "kw-notice")
    job = _job(db, clock, lambda _url: StreamFetchResult(status="http_403", reason="http_403"))
    assert job.read_first_page(board) == []
    archive_until = float(repo.progress()["server:www"]["paused_until"])

    clock[0] += 1800
    job._fetch = lambda _url: StreamFetchResult(status="broken", reason="relay")
    assert job.read_first_page(board) == []
    clock[0] += 60
    assert job.read_first_page(board) is None
    clock[0] += 61
    job._fetch = lambda _url: StreamFetchResult(
        status="ok", content=b"<html></html>", content_type="text/html"
    )
    assert job.read_first_page(board) == []
    assert float(repo.progress()["server:www"]["paused_until"]) == archive_until
    assert all(row[0] != "kw-notice" for row in job.run_round())


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("kmooc", {"mooc"}),
        ("26-1 장학금", {"short", "long"}),
        ("2026 2학기 장학금", set()),
        ("26년 장학금", {"short", "long", "day", "two"}),
    ],
)
def test_past_titles_answer_shortened_terms_and_hyphens(
    tmp_path: Path, query: str, found: set[str]
) -> None:
    repo = SqlitePastNoticeRepository(_db(tmp_path))
    titles = {
        "mooc": "K-MOOC 수강생 모집",
        "smooch": "SMOOCH 행사",
        "short": "2026-1 장학금 안내",
        "long": "2026학년도 1학기 장학금 안내",
        "day": "2026-10 장학금 안내",
        "two": "26년 장학금 안내",
    }
    repo.add_all(("kw-notice", _past(k, t, "2026-03-02")) for k, t in titles.items())
    reading = build_search({"a": {"title": "장학금"}}).reader.read(query)
    words = [tuple(t.text for t in same) for same in reading.groups]
    assert {n.id for n in repo.search(words, "2026-10-27")} == found


def test_a_decomposed_title_is_read_composed(tmp_path: Path) -> None:
    """풀어 쓴 한글(NFD)로 올린 글이 있다. 저장한 값은 두고 읽을 때 모아쓴다."""
    title = "2026학년도 1차 국가고시 장학생 선발 결과"
    stored = unicodedata.normalize("NFD", title)
    repo = SqlitePastNoticeRepository(_db(tmp_path))
    repo.add_all([("kw-notice", _past("nfd", stored, "2026-04-14"))])
    read = [
        *repo.named(),
        *(n for _, n in repo.posted_since("0")),
        *repo.same_series(series_key(title)),
    ]
    assert [n.title for n in read] == [title] * 3
    assert repo.listed("", 10)[0]["title"] == title
    assert not is_call(read[0].title)
    assert differs(read[0].title, "2026학년도 2차 국가고시 장학생 선발 안내")
    assert clean_notice_title(stored) == title


def test_the_same_past_posts_are_picked_in_any_order() -> None:
    """같은 날 두 곳에 올라온 글이 있다. 서버를 켤 때마다 다른 글이 보이면 안 된다."""
    name = "졸업연기 및 조기졸업 신청 안내"
    past = [
        _past("dept-ee-2", name, "2025-01-06"),
        _past("dept-biz-1", name, "2025-01-06"),
        _past("last", name, "2026-01-05"),
    ]
    for rows in (past, past[::-1]):
        (found,) = forecast(rows, [], date(2026, 12, 29))
        assert [n.id for n in found.history] == ["last", "dept-biz-1"]
