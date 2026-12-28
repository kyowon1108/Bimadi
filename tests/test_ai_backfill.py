"""AI 한도와 밀린 공지 다시 읽기. 한도 때문에 못 읽은 공지를 실패로 세면 하루를 더 기다린다."""

from __future__ import annotations

import io
import re
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from app.adapters.ai import llm_analyzers
from app.adapters.ai.grounding import GroundingValidator
from app.adapters.ai.image_prep import MAX_PIXELS, fit_image, split_poster
from app.adapters.ai.llm_analyzers import BudgetedNoticeAnalyzer, _to_analysis_result
from app.adapters.ai.rule_analyzer import RuleBasedNoticeAnalyzer
from app.adapters.crawler import asset_reader, politeness_gate
from app.adapters.crawler.board_parsers import RawNoticeListItem
from app.adapters.crawler.politeness_gate import RereadGate
from app.config import AI_BACKFILL_CAP, AppConfig
from app.container import AppContainer
from app.domain.eligibility import READING_EDITION
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice, NoticeAttachment
from app.services import sync_service
from app.services._sync_support import StreamFetchResult
from tests.support.ai import FakeAI

pytestmark = pytest.mark.today("2026-12-28")

URL = "https://biz.kw.ac.kr/community/notice.php?BoardMode=view&UID=9"
POST = """<div class="view_con"><p><span>장학</span><span>생</span></p>
<table><tr><td>신청</td><td>2026.11.24.(화) 9시 ~ 2027.01.07.(목) 18시</td></tr></table></div>"""


@pytest.fixture
def world(config: AppConfig, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sync_service, "AI_REREAD_OLD_EDITION", True)
    container = AppContainer(config)
    clock = [1_798_250_000.0]
    container.politeness._time_fn = lambda: clock[0]
    monkeypatch.setattr(
        sync_service,
        "stream_validated_url",
        lambda **_: StreamFetchResult(status="ok", content=POST.encode(), content_type="text/html"),
    )
    ai = container.sync_service._analyzer = FakeAI()
    today = date.today().isoformat()
    container.sync_service.save_listed(
        [
            RawNoticeListItem(
                notice_id="dept-biz-9",
                source_board="dept-biz",
                board_label="경영학부",
                department="경영학부",
                college="경영대학",
                title="장학생 모집",
                source_url=URL,
                posted_at=today,
                updated_at=today,
            )
        ]
    )

    def step(since: str = "2020-01-01") -> None:
        clock[0] += 60
        container.sync_service.read_waiting(since=since)

    return container, ai, step


def test_a_spent_budget_is_not_counted_as_a_failure(world) -> None:
    container, ai, step = world
    ai.has_budget = False
    step()
    saved = container.notice_repo.get_by_id("dept-biz-9")
    assert saved.detail_fetched and saved.analysis_source == "rule"
    state = container.sync_service._get_sync_state("dept-biz-9")
    assert (state.ai_attempts, state.next_attempt_at) == (0, "")

    ai.has_budget = ai.backfilling = True
    step()
    step()
    assert container.notice_repo.get_by_id("dept-biz-9").analysis_source == "anthropic"
    assert len(ai.read) == 1
    step()
    step()
    assert len(ai.read) == 1


def test_notices_read_from_broken_text_are_read_again_once(world) -> None:
    container, ai, step = world
    step()
    assert ai.read == ["장학생\n\n신청 | 2026.11.24.(화) 9시 ~ 2027.01.07.(목) 18시"]
    ends = [d.ends_at for d in container.notice_repo.get_by_id("dept-biz-9").deadlines]
    assert ends == ["2027-01-07T18:00"]
    with container.db.connection() as conn:
        conn.execute("DELETE FROM notice_bodies")
    for _ in range(4):
        step()
    assert len(ai.read) == 1  # 몰아서 읽는 기간이 아니면 다시 묻지 않는다

    ai.backfilling = True
    with container.db.connection() as conn:
        conn.execute("DELETE FROM notice_bodies")
    for _ in range(6):
        step()
    assert len(ai.read) == 2


def test_an_ai_answer_clears_a_date_the_rules_misread(world) -> None:
    container, ai, step = world
    ai.has_budget = False
    step()
    assert container.notice_repo.get_by_id("dept-biz-9").deadlines
    ai.has_budget = ai.backfilling = True
    ai.finds_nothing = True
    step()
    step()
    saved = container.notice_repo.get_by_id("dept-biz-9")
    assert saved.analysis_source == "anthropic" and saved.deadlines == ()


def test_an_empty_ai_answer_is_a_failure() -> None:
    for payload in ({}, {"summary": "장학생 모집"}, {"deadlines": []}):
        with pytest.raises(ValueError):
            _to_analysis_result(payload, GroundingValidator(), "글")
    assert not _to_analysis_result(
        {"summary": "장학생 모집", "deadlines": []}, GroundingValidator(), "글"
    ).deadlines


def test_numbers_split_across_cells_do_not_reach_the_ai(world) -> None:
    container, _, _ = world

    def read(*rows: list[str]) -> str:
        blocks = [{"rows": [[{"text": c} for c in row] for row in rows]}]
        return container.sync_service._text_for_ai({"blocks": blocks})

    for row in (
        ["수험번호", "20231234"],
        ["학번", "1998123456"],
        ["010", "1234", "5678"],
        ["900101", "-1234567"],
    ):
        assert not re.search(r"\d{4}", read(row)), row
    assert read(["지원금", "300000", "1500000"]) == "지원금 | 300000 | 1500000"


def test_the_larger_cap_ends_on_its_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AI_DAILY_CALL_CAP", "7")
    monkeypatch.delenv("TESTING", raising=False)
    monkeypatch.setattr(llm_analyzers, "AI_BACKFILL_UNTIL", date.max)
    analyzer = BudgetedNoticeAnalyzer(AppConfig.from_env())
    assert analyzer.backfilling and analyzer._daily_cap == AI_BACKFILL_CAP
    monkeypatch.setattr(llm_analyzers, "AI_BACKFILL_UNTIL", date(2020, 1, 1))
    assert not analyzer.backfilling and analyzer._daily_cap == 7


@pytest.mark.parametrize(
    ("line", "dates"),
    [
        ("신청 2026.11.24.(화) 9시 ~ 2027.01.07.(목) 18시", [("2026-11-24", "2027-01-07T18:00")]),
        ("접수 1. 4.(월) ~ 1. 11.(월) 18:00", [("2027-01-04", "2027-01-11T18:00")]),
        ("공모전(~12. 27(일), 총상금)", [(None, "2026-12-27")]),
        ("신청: 12월 1일부터", []),
        ("2. 2차 신청자는 감면이 안 된다", []),
        ("신청 시간 10:00 ~ 12:00", []),
        ("행사 12/1 10:00~12:00", [(None, "2026-12-01T10:00")]),
        ("신청 12/2 14:00 ~ 20:00", [(None, "2026-12-02T20:00")]),
        ("신청 마감 2026.12.24 기한 엄수", [(None, "2026-12-24")]),
        ("결과 발표 12.24 명단 게시", [(None, "2026-12-24")]),
        ("결과 발표 12/24 개별 통보", [(None, "2026-12-24")]),
        ("행사 12/24 회의실", [(None, "2026-12-24")]),
        ("신청 12월 24일 5시까지", [(None, "2026-12-24")]),
        ("신청 12월 24일 오후 5시까지", [(None, "2026-12-24T17:00")]),
        ("행사 12월 24일 3시간 진행", [(None, "2026-12-24")]),
        ("신청 12.24(목) 24:00까지", [(None, "2026-12-24T23:59")]),
        ("신청 기간(11/16~23)", [("2026-11-16", "2026-11-23")]),
        ("모집 12/1~15까지", [("2026-12-01", "2026-12-15")]),
        ("접수 12/20 ~ 24", [("2026-12-20", "2026-12-24")]),
        ("모집 12/1 ~ 3주간", []),
        ("신청 12월 7일 ~ 14주 과정", []),
        ("신청 12/5 ~ 10명 선착순", []),
        ("신청 12/1 ~ 2차 마감 시", []),
        ("모집 12/1 ~ 3학년 대상", []),
        ("모집 12/1 ~ 10일간", []),
        ("접수 12/24 10시 ~ 5시", [(None, "2026-12-24")]),
        ("접수 12/24 10시부터 5시까지", [(None, "2026-12-24")]),
        ("접수 12/24 오후 2시-4시", [(None, "2026-12-24")]),
        ("12. 24 기준 재학생 신청 가능", [(None, "2026-12-24")]),
        ("신청 | 12. 24 개강일까지", [(None, "2026-12-24")]),
    ],
)
def test_rules_read_hours_and_ignore_numbering(line: str, dates: list) -> None:
    found = RuleBasedNoticeAnalyzer().analyze(
        title="", body_text=line, board_label="", department="", posted_at="2026-11-20"
    )
    assert [(d.starts_at, d.ends_at) for d in found.deadlines] == dates


def test_notices_only_the_rules_read_go_first(world) -> None:
    """이미 AI 요약이 있는 최근 글이 앞을 막으면 마감이 빈 글이 한참 기다린다."""
    container, ai, step = world
    step()
    old = container.notice_repo.get_by_id("dept-biz-9")
    container.notice_repo.upsert_many([replace(old, id="a-rule", analysis_source="rule")])
    newer = replace(old, id="b-ai", posted_at="2030-01-01", analysis_source="anthropic")
    container.notice_repo.upsert_many([newer])
    with container.db.connection() as conn:
        conn.execute(
            "INSERT INTO notice_sync_state (notice_id, ai_attempt_hash, ai_succeeded) "
            "VALUES ('b-ai', ?, 0)",
            (old.content_hash,),
        )
    found = container.notice_repo.list_ai_retry_candidates(now_iso="2030-01-02T00:00:00+00:00")
    assert [n.id for n in found] == ["a-rule", "b-ai"]
    recent = container.notice_repo.list_ai_retry_candidates(
        now_iso="2030-01-02T00:00:00+00:00", since="2029-12-01"
    )
    assert [n.id for n in recent] == ["b-ai"]  # 오래된 글이 줄을 다 차지하지 않는다


def test_reading_a_body_in_a_new_way_does_not_ask_the_ai_again(world) -> None:
    container, ai, step = world
    ai.backfilling = True
    step()
    with container.db.connection() as conn:
        conn.execute("UPDATE notice_bodies SET version=0")
    for _ in range(4):
        step()
    assert len(ai.read) == 1
    assert container.notice_repo.list_without_body() == []


def _picture(size: tuple[int, int], kind: str, **how) -> bytes:
    noise = Image.effect_noise((size[0] // 4, size[1] // 4), 90).resize(size)
    out = io.BytesIO()
    noise.convert(how.pop("mode", "RGB")).save(out, kind, **how)
    return out.getvalue()


def test_a_big_poster_is_shrunk_instead_of_dropped() -> None:
    big = _picture((2425, 7680), "JPEG", quality=95)
    kept = fit_image(big, 3 * 1024 * 1024)
    assert len(big) > 3 * 1024 * 1024 >= len(kept or b"") > 0
    with Image.open(io.BytesIO(kept)) as image:
        assert 1100 <= image.width <= 1200 and image.height / image.width == pytest.approx(
            7680 / 2425, rel=0.01
        )
    assert len(split_poster(kept)) == 3
    assert fit_image(b"small", 10) == b"small"
    assert fit_image(b"\x89PNG\r\n\x1a\n" + b"x" * 100, 10) is None


def test_a_see_through_picture_gets_a_white_ground_and_a_huge_one_is_refused() -> None:
    clear = Image.new("RGBA", (1600, 400), (0, 0, 0, 0))
    out = io.BytesIO()
    clear.save(out, "PNG", compress_level=0)
    with Image.open(io.BytesIO(fit_image(out.getvalue(), 100_000))) as image:
        assert image.mode == "RGB" and image.getpixel((5, 5)) == (255, 255, 255)
    huge = io.BytesIO()
    Image.new("L", (4000, MAX_PIXELS // 4000 + 10)).save(huge, "PNG", compress_level=0)
    assert fit_image(huge.getvalue(), 1000) is None
    # 프로그레시브 JPEG와 WebP는 줄여서 펼칠 수 없어 원래 크기로 거른다
    plain = _picture((4300, 4300), "JPEG", quality=95)
    slow = _picture((4700, 4700), "JPEG", quality=95, progressive=True)
    assert min(len(plain), len(slow)) > 1_000_000
    assert fit_image(plain, 1_000_000) and fit_image(slow, 1_000_000) is None
    assert split_poster(_picture((4700, 4700), "JPEG", quality=60, progressive=True)) == []
    assert fit_image(_picture((2600, 2600), "WEBP", quality=30), 1000) is None
    tall = _picture((1500, 10158), "PNG", mode="RGBA", compress_level=1)
    assert len(tall) > 3_000_000
    with Image.open(io.BytesIO(fit_image(tall, 3_000_000))) as image:
        assert image.mode == "RGB" and image.size == (1200, 8126)
    assert len(split_poster(tall)) == 6
    ink = _picture((4100, 4100), "JPEG", quality=95, progressive=True, mode="CMYK")
    assert fit_image(ink, 1_000_000) is None


def test_a_picture_is_not_shrunk_when_the_mark_cannot_be_written(tmp_path) -> None:
    (tmp_path / "images").write_text("폴더가 아니다")
    cache = asset_reader.SafeImageCache(tmp_path / "images")
    assert cache.shrink("https://a.kw.ac.kr/1.jpg", b"x" * 4_000_000) is None


def test_a_picture_that_stopped_the_server_is_left_alone_for_a_day(tmp_path, monkeypatch) -> None:
    cache = asset_reader.SafeImageCache(tmp_path / "images")
    big, tried = b"x" * (asset_reader.MAX_IMAGE_BYTES + 1), []

    def killed(data: bytes, limit: int) -> bytes:
        tried.append(len(data))
        raise SystemExit

    monkeypatch.setattr(asset_reader, "fit_image", killed)
    monkeypatch.setattr(asset_reader.Path, "unlink", lambda *_, **__: None)  # 정리할 틈 없이 꺼졌다
    with pytest.raises(SystemExit):
        cache.shrink("https://a.kw.ac.kr/1.jpg", big)
    monkeypatch.undo()
    monkeypatch.setattr(asset_reader, "fit_image", lambda data, limit: b"small")
    again = asset_reader.SafeImageCache(tmp_path / "images")
    assert again.shrink("https://a.kw.ac.kr/1.jpg", big) is None
    assert again.shrink("https://a.kw.ac.kr/2.jpg", big) == b"small"
    now = asset_reader.time.time()
    monkeypatch.setattr(asset_reader.time, "time", lambda: now + 90_000)
    assert again.shrink("https://a.kw.ac.kr/1.jpg", big) == b"small"
    assert not list((tmp_path / "images").glob("*.shrinking")) and tried == [len(big)]


def test_open_notices_are_read_once_more_by_the_new_edition(world) -> None:
    """지시문이 크게 바뀌면 열려 있는 공지만 한 번 다시 읽는다."""
    container, ai, step = world
    ai.quoted = False
    step()
    assert len(ai.read) == 1
    ai.backfilling = True
    for _ in range(4):
        step()
    assert len(ai.read) == 2
    container.sync_service._lined_up = False  # 서버가 다시 켜진 셈
    for _ in range(4):
        step()
    assert len(ai.read) == 2


def test_ended_or_newly_read_notices_are_not_read_again(world) -> None:
    container, ai, step = world
    ai.quoted = False
    step()
    [notice] = container.notice_repo.list_all(include_sample=False)
    service, now = container.sync_service, sync_service.datetime.now(sync_service.UTC)
    waiting = lambda: service._read_by_old_edition("2026-01-01", now)  # noqa: E731
    assert waiting() == [notice.id]
    read = replace(notice.eligibility, edition=READING_EDITION)
    ended = replace(notice.eligibility, ended_quote="모집이 종료되었습니다")
    for eligibility in (read, ended):
        container.notice_repo.upsert_many([replace(notice, eligibility=eligibility)])
        assert waiting() == []


def test_cards_get_a_small_picture_made_once_and_remade_with_the_original(tmp_path: Path) -> None:
    from app.adapters.crawler.asset_reader import SafeImageCache

    cache, url = SafeImageCache(tmp_path), "https://www.kw.ac.kr/a.jpg"
    assert cache.card_for(url) is None
    cache.put(url, _picture((1200, 1700), "JPEG", quality=95))
    card = cache.card_for(url)
    made = card.stat().st_mtime_ns
    with Image.open(card) as image:
        assert (image.format, image.size) == ("WEBP", (480, 680))
    assert card.stat().st_size < cache.file_for(url)[0].stat().st_size / 5
    assert cache.card_for(url).stat().st_mtime_ns == made
    cache.put(url, _picture((300, 200), "JPEG", quality=95))
    with Image.open(cache.card_for(url)) as image:
        assert image.size == (300, 200)
    cache.put(url, b"\xff\xd8\xff\xe0broken")
    assert cache.card_for(url) is None


def test_the_soonest_deadline_is_read_first(world) -> None:
    container, ai, step = world
    ai.quoted = False
    step()
    repo = container.notice_repo
    [notice] = repo.list_all(include_sample=False)
    day = notice.deadlines[0] if notice.deadlines else None
    rows = {"far": "2099-03-01", "past": "2020-01-01", "near": "2099-01-02", "none": ""}
    for name, ends_at in rows.items():
        spec = DeadlineSpec("신청", DeadlineKind.APPLY, ends_at) if ends_at else day
        made = replace(notice, id=name, deadlines=(spec,) if ends_at else notice.deadlines)
        repo.upsert_many([made])
        container.sync_service._save_sync_state(
            replace(container.sync_service._get_sync_state(notice.id), notice_id=name), "2026-01-01"
        )
    repo.read_again_once("again", ["far", "past", "near"])
    found = repo.list_ai_retry_candidates(now_iso="2026-12-27T00:00:00+00:00")
    assert [n.id for n in found if n.id in rows][:3] == ["near", "far", "past"]


def test_open_notices_without_a_reading_record_start_from_the_page(world) -> None:
    """내용 표시가 비어 있으면 AI가 다시 읽을 줄에 들지 못한다. 막힌 글은 다시 묻지 않는다."""
    container, ai, step = world
    ai.quoted = False
    step()
    repo = container.notice_repo
    [notice] = repo.list_all(include_sample=False)
    with container.db.connection() as conn:
        conn.execute("UPDATE notices SET content_hash='' WHERE id=?", (notice.id,))
    assert repo.lacks_ai_mark(notice.id)
    with container.db.connection() as conn:
        conn.execute("UPDATE notice_sync_state SET last_error='http_403'")
    assert not repo.lacks_ai_mark(notice.id)
    with container.db.connection() as conn:
        conn.execute("UPDATE notice_sync_state SET last_error=''")
    ai.backfilling = ai.quoted = True
    for _ in range(6):
        step()
    assert len(ai.read) == 2
    [again] = repo.list_all(include_sample=False)
    assert again.eligibility.edition == READING_EDITION and again.content_hash


def test_nothing_is_read_again_until_it_is_turned_on(world, monkeypatch) -> None:
    container, ai, step = world
    ai.quoted = False
    step()
    monkeypatch.setattr(sync_service, "AI_REREAD_OLD_EDITION", False)
    ai.backfilling = True
    for _ in range(4):
        step()
    assert len(ai.read) == 1
    # 나중에 켜면 그때 한 번 읽는다
    monkeypatch.setattr(sync_service, "AI_REREAD_OLD_EDITION", True)
    container.sync_service._lined_up = False
    for _ in range(4):
        step()
    assert len(ai.read) == 2


def test_a_restart_reads_nothing_again(config: AppConfig, world) -> None:
    """공지 번호나 날짜를 박아 둔 한 번짜리 다시 읽기가 없다. 전에 한 일의 기록이 없어도 그렇다."""
    container, _, step = world
    step()
    with container.db.connection() as conn:
        conn.execute("DELETE FROM sync_flags")
    again = AppContainer(config)
    ai = again.sync_service._analyzer = FakeAI(backfilling=True)
    clock = [1_798_260_000.0]
    again.politeness._time_fn = lambda: clock[0]
    before = again.notice_repo.get_sync_state("dept-biz-9")
    for _ in range(6):
        clock[0] += 60
        again.sync_service.read_waiting(since="2020-01-01")
    assert ai.read == []
    assert again.notice_repo.get_sync_state("dept-biz-9") == before


def test_ready_answers_are_put_in_line_once(world) -> None:
    container, ai, step = world
    step()
    assert len(ai.read) == 1
    ai.backfilling, ai.ready_edition = True, "abc"
    ai.has_ready = lambda title, posted_at, mark: len(mark) == 16
    for _ in range(2):
        container.sync_service._lined_up = False  # 서버가 다시 켜진 셈
        for _ in range(4):
            step()
        assert len(ai.read) == 2


def test_ready_answers_at_hand_go_in_together(world) -> None:
    """답과 자료가 우리에게 있으면 학교 서버를 기다리지 않고 한 번에 넣는다."""
    container, ai, step = world
    step()
    [notice] = container.notice_repo.list_all(include_sample=False)
    sync = container.sync_service
    copies = [replace(notice, id=f"copy-{n}", images=(), attachments=()) for n in range(3)]
    done: list[str] = []
    sync._lined_up = True
    ai.backfilling, ai.has_ready = True, lambda *_: True
    sync._list_ai_reanalysis_candidates = lambda *_: copies
    sync._reanalyze_notice_with_ai = lambda n, **_: done.append(n.id) or "ok"
    sync._is_free = lambda server: False
    now = datetime.now(UTC)
    assert sync._reanalyze_one(set(), "", now, now.isoformat()) == 3
    assert done == ["copy-0", "copy-1", "copy-2"]
    # 답이 없으면 학교 서버의 차례를 기다린다
    ai.has_ready = lambda *_: False
    assert sync._reanalyze_one(set(), "", now, now.isoformat()) == 0


def test_only_notices_already_read_wait_for_tomorrow_when_the_day_is_spent(
    world, monkeypatch
) -> None:
    """다시 읽느라 받는 파일은 하루 한도에 센다. 아직 못 읽은 새 글은 한도가 차도 읽는다."""
    container, _, step = world
    step()
    sync, gate = container.sync_service, container.politeness
    [notice] = container.notice_repo.list_all(include_sample=False)
    page = "https://biz.kw.ac.kr/community/notice.php?BoardMode=view&UID=9"
    files = tuple(
        NoticeAttachment(f"att-{n}", f"요강{n}.pdf", "pdf", f"https://biz.kw.ac.kr/f/{n}.pdf", page)
        for n in range(3)
    )
    read = replace(notice, id="read", attachments=files, analysis_source="anthropic")
    fresh = replace(read, id="fresh", analysis_source="rule")
    server = sync._guard.server_group(page)
    monkeypatch.setitem(politeness_gate.LISTS_A_DAY, server, 0)
    assert sync._still_to_fetch(read) == {server: 3}
    gates: list[tuple[str, type]] = []
    sync._reanalyze_notice_with_ai = lambda n, **_: (
        gates.append((n.id, type(sync._reading_gate))) or "ok"
    )
    sync._lined_up, sync._is_free = True, lambda server: True
    now = datetime.now(UTC)

    def turn(*waiting: Notice) -> int:
        sync._list_ai_reanalysis_candidates = lambda *_: list(waiting)
        return sync._reanalyze_one(set(), "", now, now.isoformat())

    assert turn(read) == 1
    while gate.has_reread_room({server: 3}):
        gate.count_reread(server)
    assert turn(read) == 0
    assert turn(read, fresh) == 1
    assert [notice_id for notice_id, _ in gates] == ["read", "fresh"]
    assert gates[0][1] is RereadGate and gates[1][1] is not RereadGate


def test_the_nearest_deadline_is_read_again_first(world) -> None:
    container, _, step = world
    step()
    sync = container.sync_service
    [notice] = container.notice_repo.list_all(include_sample=False)

    def ends(uid: str, day: str, source: str = "anthropic") -> Notice:
        due = (DeadlineSpec("신청", DeadlineKind.APPLY, day),) if day else ()
        return replace(notice, id=uid, deadlines=due, analysis_source=source)

    waiting = [
        ends("없음", ""),
        ends("지남", "2026-12-20"),
        ends("먼 마감", "2027-02-01"),
        ends("내일", "2026-12-29"),
        ends("새 글", "", "rule"),
    ]
    order: list[str] = []
    sync._lined_up, sync._is_free = True, lambda server: True
    sync._list_ai_reanalysis_candidates = lambda *_: list(waiting)
    sync._reanalyze_notice_with_ai = lambda n, **_: order.append(n.id) or "ok"
    now = datetime(2026, 12, 28, 3, tzinfo=UTC)
    while waiting:
        sync._reanalyze_one(set(), "", now, now.isoformat())
        waiting = [n for n in waiting if n.id not in order]
    assert order == ["새 글", "내일", "먼 마감", "없음", "지남"]


def test_a_ready_answer_reaches_a_notice_posted_long_ago(world) -> None:
    container, ai, step = world
    step()
    recent = (date.today() - timedelta(days=45)).isoformat()  # 운영이 보는 만큼
    [notice] = container.notice_repo.list_all(include_sample=False)
    long_ago = (date.today() - timedelta(days=100)).isoformat()
    container.notice_repo.upsert_many([replace(notice, posted_at=long_ago)])
    ai.backfilling = True
    for edition, found, read in (("none", False, 1), ("abc", True, 2), ("abc", True, 2)):
        ai.ready_edition, ai.has_ready = edition, lambda *_, found=found: found
        container.sync_service._lined_up = False
        for _ in range(4):
            step(recent)
        assert len(ai.read) == read


@pytest.mark.parametrize(("checked", "left"), [(True, ""), (False, "KLAS 로그인 후 신청")])
def test_only_a_checked_answer_clears_an_old_method(world, checked: bool, left: str) -> None:
    container, ai, step = world
    step()
    [notice] = container.notice_repo.list_all(include_sample=False)
    container.notice_repo.upsert_many([replace(notice, apply_method="KLAS 로그인 후 신청")])
    ask = ai.analyze
    ai.analyze = lambda **kw: replace(ask(**kw), apply_method="", checked=checked)
    ai.backfilling, ai.ready_edition, ai.has_ready = True, "abc", lambda *_: True
    for _ in range(4):
        step()
    assert len(ai.read) == 2
    assert container.notice_repo.get_by_id(notice.id).apply_method == left


def test_only_an_unchanged_page_carries_its_mark(world, monkeypatch) -> None:
    container, ai, step = world
    marks = []
    ask = ai.analyze
    ai.analyze = lambda **kw: marks.append(kw["mark"]) or ask(**kw)
    step()
    [notice] = container.notice_repo.list_all(include_sample=False)
    stored = container.sync_service.stored_mark(notice)
    assert marks == [stored]  # 처음 읽는 글은 견줄 수 있다
    ai.backfilling = True
    ai.ready_edition, ai.has_ready = "abc", lambda *_: True
    for _ in range(4):
        step()
    assert marks == [stored, stored]
