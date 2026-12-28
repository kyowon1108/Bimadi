"""공지 동기화·예시 정리·이미지 전달·변경 감지 분석·KW Campus 호환 오프라인 시험."""

from __future__ import annotations

import io
import zipfile
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.crawler.asset_reader import SafeImageCache
from app.adapters.crawler.politeness_gate import (
    DEFAULT_DAILY_CAPS,
    DEFAULT_MIN_INTERVAL_S,
    ServerPolitenessGate,
)
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.adapters.db.connection import SqliteManager
from app.adapters.db.repositories import (
    SqliteCampusInfoRepository,
    SqliteNoticeRepository,
)
from app.adapters.documents import DocumentReader
from app.config import AppConfig
from app.container import AppContainer
from app.domain.campus import AcademicEvent, DailyCafeteriaMenu, MealCorner
from app.domain.notice import (
    CARD_EDITION,
    DeadlineKind,
    DeadlineSpec,
    EligibilityCriteria,
    Notice,
    NoticePurpose,
)
from app.ports.gateways import AnalysisResult, NoticeAIAnalyzer
from app.scheduler.sync_scheduler import SyncScheduler
from app.services._sync_support import StreamFetchResult
from app.services.sync_service import CampusSyncService
from tests.fixtures import build_sample_calendar, build_sample_meals, build_sample_notices

PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR-fake-png-payload"
JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF-fake-jpeg-payload"


def _make_config(tmp_path: Path) -> AppConfig:
    return replace(
        AppConfig.from_env(),
        data_dir=tmp_path,
        static_dir=tmp_path / "static",
        session_secret="test-secret-01234567890123456789012345",
        sync_enabled=False,
        anthropic_api_key="",
        testing=True,
    )


def _make_hwpx(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Contents/section0.xml", f"<hp:p><hp:t>{text}</hp:t></hp:p>")
    return buf.getvalue()


def _http_response(
    url: str,
    body: str | bytes,
    *,
    status_code: int = 200,
    content_type: str = "text/html; charset=utf-8",
    extra_headers: dict[str, str] | None = None,
) -> httpx.Response:
    content = body.encode("utf-8") if isinstance(body, str) else body
    headers = {"content-type": content_type}
    if extra_headers:
        headers.update(extra_headers)
    return httpx.Response(
        status_code=status_code,
        content=content,
        headers=headers,
        request=httpx.Request("GET", url),
    )


def _mock_http_get(monkeypatch, handler) -> None:
    def _fake_send(self, request: httpx.Request, **kwargs) -> httpx.Response:
        url = str(request.url)
        resp = handler(self, url)
        resp.request = request
        return resp

    monkeypatch.setattr(httpx.Client, "send", _fake_send)


class RecordingAnalyzer(NoticeAIAnalyzer):
    def __init__(self, *, ai_enabled: bool = False) -> None:
        self.ai_enabled = ai_enabled
        self.calls: list[dict[str, object]] = []
        self.next_result: AnalysisResult | None = None
        self.result_fn = None

    def analyze(
        self,
        *,
        title: str,
        body_text: str,
        board_label: str,
        department: str,
        posted_at: str,
        attachment_texts: list[tuple[str, str]] | None = None,
        images: list[tuple[str, bytes]] | None = None,
        earlier: object = None,
        mark: str = "",
    ) -> AnalysisResult:
        call = {
            "title": title,
            "body_text": body_text,
            "board_label": board_label,
            "department": department,
            "posted_at": posted_at,
            "attachment_texts": list(attachment_texts or []),
            "images": list(images or []),
        }
        self.calls.append(call)
        if self.result_fn is not None:
            return self.result_fn(call)
        if self.next_result is not None:
            return self.next_result
        return AnalysisResult(
            purpose=NoticePurpose.MONEY,
            summary="장학금 신청 요약",
            benefit_text="150만원",
            apply_method="KLAS 신청",
            apply_url="",
            eligibility=EligibilityCriteria(grades=(2, 3), summary_text="2~3학년"),
            deadlines=(
                DeadlineSpec(
                    label="신청 마감",
                    kind=DeadlineKind.APPLY,
                    ends_at="2027-01-15T17:00",
                    evidence_quote="신청 마감 2027-01-15 17:00",
                ),
            ),
            confidence=0.9,
            source="anthropic" if self.ai_enabled else "rule",
        )


def test_startup_purges_legacy_sample_data_while_preserving_real_data(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)

    real_notice = Notice(
        id="59001",
        source_board="kw-notice",
        board_label="광운대 메인 공지",
        department="학사지원팀",
        college="",
        title="실제 수집된 학사 공지",
        summary="",
        body_text="본문",
        source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=59001",
        posted_at="2026-12-24",
        updated_at="2026-12-24",
        purpose=NoticePurpose.ACADEMIC,
        is_sample=False,
        analysis_source="rule",
        detail_fetched=True,
    )
    notice_repo.upsert_many([*build_sample_notices(is_sample=True), real_notice])

    # 예시 식단 + 이번 주 실제 식단
    today_kst = datetime.now(ZoneInfo("Asia/Seoul")).date()
    this_monday = (today_kst - timedelta(days=today_kst.weekday())).isoformat()
    campus_repo.replace_meals("2026-12-21", build_sample_meals())
    campus_repo.replace_meals(
        this_monday,
        [
            DailyCafeteriaMenu(
                date=this_monday,
                weekday="월",
                corners=(
                    MealCorner(
                        name="한식",
                        price="5,500원",
                        operating_time="11:30~14:00",
                        items=("된장찌개", "불고기"),
                    ),
                ),
            )
        ],
    )
    # 예시 학사일정(2027) + 실제 학사일정(2026)
    campus_repo.replace_calendar(2027, build_sample_calendar())
    campus_repo.replace_calendar(
        2026,
        [AcademicEvent(start="2026-12-21", end="2026-12-24", title="동계 계절학기 수강신청")],
    )

    container = AppContainer(cfg)
    remaining_notices = container.notice_repo.list_all(include_sample=True)
    assert [n.id for n in remaining_notices] == ["59001"]

    meals, _, _ = container.campus_repo.list_meals()
    assert len(meals) == 1
    assert meals[0].date == this_monday

    cal_events = container.campus_repo.list_calendar()
    assert [e.title for e in cal_events] == ["동계 계절학기 수강신청"]


@pytest.mark.today("2026-12-28")
def test_sync_passes_up_to_four_verified_images_and_caches_them_and_fills_empty_calendar(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    slept: list[float] = []

    def fake_sleep(sec: float) -> None:
        slept.append(sec)
        now_ts[0] += sec

    politeness = ServerPolitenessGate(db, time_fn=lambda: now_ts[0], sleep_fn=fake_sleep)
    assert DEFAULT_MIN_INTERVAL_S == 60.0
    assert DEFAULT_DAILY_CAPS["www"] == 72

    analyzer = RecordingAnalyzer(ai_enabled=True)
    image_cache = SafeImageCache(cfg.image_cache_dir)
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)

    main_html = """
    <div class="board-list-box"><ul>
      <li>
        <div class="board-text">
          <strong class="category">[등록/장학]</strong>
          <a href="?BoardMode=view&amp;DUID=60001">2027 우양재단 장학생 모집</a>
        </div>
        <p class="info">조회수 15 | 작성일 2026-12-24 | 수정일 2026-12-24 | 학생복지팀</p>
      </li>
    </ul></div>
    """
    detail_html = """
    <div class="board-view-box"><ul>
      <li class="attachment">
        <a href="/files/guide.hwpx">모집요강.hwpx</a>
        <a href="https://evil.example.com/bad.pdf">외부차단첨부.pdf</a>
      </li>
      <li class="contents">
        <p>포스터 및 첨부파일 참조</p>
        <img src="https://evil.example.com/blocked.png" alt="차단" />
        <img src="/uploads/corrupt.png" alt="깨진파일" />
        <img src="/uploads/p1.png" alt="포스터1" />
        <img src="/uploads/p2.jpg" alt="포스터2" />
        <img src="/uploads/p3.png" alt="포스터3" />
        <img src="/uploads/p4.jpg" alt="포스터4" />
        <img src="/uploads/p5.png" alt="포스터5" />
      </li>
    </ul></div>
    """
    cal_html = """
    <div class="schedule-this-yearlist"><ul class="list">
      <li><strong>03.02</strong><p>1학기 개강</p></li>
    </ul></div>
    """
    main_list_url = (
        "https://www.kw.ac.kr/ko/life/notice.jsp"
        "?srCategoryId=&mode=list&searchKey=1&searchVal=&tpage=1"
    )
    routes: dict[str, tuple[int, str | bytes]] = {
        main_list_url: (
            200,
            main_html,
        ),
        "https://www.kw.ac.kr/KWBoard/list5_detail.jsp?sy=2026&sm=": (200, cal_html),
        "https://www.kw.ac.kr/KWBoard/list5_detail.jsp?sy=2027&sm=": (200, "<div></div>"),
        "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=60001": (200, detail_html),
        "https://www.kw.ac.kr/files/guide.hwpx": (
            200,
            _make_hwpx("신청 마감 2027-01-15 17:00"),
        ),
        "https://www.kw.ac.kr/uploads/corrupt.png": (200, b"<html>not an image</html>"),
        "https://www.kw.ac.kr/uploads/p1.png": (200, PNG_BYTES),
        "https://www.kw.ac.kr/uploads/p2.jpg": (200, JPEG_BYTES),
        "https://www.kw.ac.kr/uploads/p3.png": (200, PNG_BYTES),
        "https://www.kw.ac.kr/uploads/p4.jpg": (200, JPEG_BYTES),
        "https://www.kw.ac.kr/uploads/p5.png": (200, PNG_BYTES),
    }

    def fake_client_get(self, url: str):
        status, payload = routes.get(url, (500, "missing"))
        return _http_response(url, payload, status_code=status)

    _mock_http_get(monkeypatch, fake_client_get)

    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=image_cache,
    )

    # include_campus_portal=False 여도 학사일정이 비어 있으면 첫 수집이 채운다.
    # 또한 aicon / 학과 게시판 실패는 board_errors에 기록되고 메인 공지 수집은 계속된다.
    res = service.sync_once(include_campus_portal=False, max_details=2)
    assert res["status"] == "ok"
    assert res["calendar_updated"] is True
    assert len(campus_repo.list_calendar()) == 1
    assert "aicon" in res["board_errors"]

    # 첫 자산이 2초 간격 제한에 걸려도 기다렸다 받으므로 첨부와 이미지가 빠지지 않는다.
    assert any(2.9 <= s <= 3.1 for s in slept)
    assert len(analyzer.calls) == 1
    call = analyzer.calls[0]
    assert len(call["attachment_texts"]) == 1
    assert "2027-01-15" in call["attachment_texts"][0][1]

    # 깨지거나 허용되지 않은 이미지는 건너뛰고 유효한 이미지 최대 4장만 (mime, bytes)로 전달한다.
    passed_images = call["images"]
    assert len(passed_images) == 4
    assert [m for m, _ in passed_images] == [
        "image/png",
        "image/jpeg",
        "image/png",
        "image/jpeg",
    ]
    assert image_cache.get("https://www.kw.ac.kr/uploads/p1.png") == (PNG_BYTES, "image/png")
    assert image_cache.get("https://www.kw.ac.kr/uploads/p4.jpg") == (JPEG_BYTES, "image/jpeg")


def test_sync_analyzes_only_changed_notices_saves_pending_and_caps_ai_retry_once_per_day(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    current_utc = [datetime(2026, 12, 26, 1, 0, tzinfo=UTC)]

    politeness = ServerPolitenessGate(
        db,
        min_interval_s=60.0,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    analyzer = RecordingAnalyzer(ai_enabled=False)
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="기존 일정")]
    )

    # 상단 고정 옛 공지(2024년)가 먼저 나와도 최근 공지(2026-12-25 -> 12-23)부터 상세를 채운다.
    list_html = """
    <div class="board-list-box"><ul>
      <li class="top-notice">
        <div class="board-text">
          <a href="?BoardMode=view&amp;DUID=100">오래된 상단 고정 공지</a>
        </div>
        <p class="info">조회수 900 | 작성일 2024-03-02 | 수정일 2024-03-02 | 학사지원팀</p>
      </li>
      <li>
        <div class="board-text"><a href="?BoardMode=view&amp;DUID=201">둘째 최근 공지</a></div>
        <p class="info">조회수 20 | 작성일 2026-12-23 | 수정일 2026-12-23 | 학생복지팀</p>
      </li>
      <li>
        <div class="board-text"><a href="?BoardMode=view&amp;DUID=202">가장 최근 공지</a></div>
        <p class="info">조회수 10 | 작성일 2026-12-25 | 수정일 2026-12-25 | 학생복지팀</p>
      </li>
    </ul></div>
    """

    def fake_get(self, url: str):
        if "mode=list" in url:
            return _http_response(url, list_html)
        if "DUID=" in url:
            return _http_response(
                url,
                "<div class='board-view-box'><li class='contents'>신청 마감 2027-01-15</li></div>",
            )
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)

    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
        clock=lambda: current_utc[0],
    )

    # 1회차(max_details=1): 가장 최근 공지 202만 상세 분석하고 나머지 2건은 pending으로 저장한다.
    service.sync_once(max_details=1)
    assert len(analyzer.calls) == 1
    assert analyzer.calls[0]["title"] == "가장 최근 공지"
    n_202 = notice_repo.get_by_id("202")
    n_201 = notice_repo.get_by_id("201")
    n_100 = notice_repo.get_by_id("100")
    assert n_202 is not None and n_202.detail_fetched is True and n_202.analysis_source == "rule"
    assert (
        n_201 is not None and n_201.detail_fetched is False and n_201.analysis_source == "pending"
    )
    assert (
        n_100 is not None and n_100.detail_fetched is False and n_100.analysis_source == "pending"
    )

    # 2회차(max_details=2): 이미 분석된 202는 건너뛰고 201 -> 100 순으로 상세를 채운다.
    now_ts[0] += 120.0
    service.sync_once(max_details=2)
    assert [c["title"] for c in analyzer.calls] == [
        "가장 최근 공지",
        "둘째 최근 공지",
        "오래된 상단 고정 공지",
    ]

    # 3회차: 모두 상세를 읽었고 content_hash도 같으며 AI가 꺼져 있으므로 분석기를 0번 부른다.
    now_ts[0] += 120.0
    service.sync_once(max_details=3)
    assert len(analyzer.calls) == 3

    # AI 장애 시 연속 2번 실패에서 그 회차를 멈추고 하루 동안 재호출하지 않는다.
    analyzer.ai_enabled = True
    analyzer.result_fn = lambda _call: AnalysisResult(
        purpose=NoticePurpose.MONEY,
        summary="폴백 요약",
        benefit_text="150만원",
        apply_method="",
        apply_url="",
        eligibility=EligibilityCriteria(),
        deadlines=(DeadlineSpec(label="신청 마감", kind=DeadlineKind.APPLY, ends_at="2027-01-15"),),
        confidence=0.7,
        source="rule",
    )
    now_ts[0] += 120.0
    service.sync_once(max_details=3)
    assert len(analyzer.calls) == 5

    # 10분 뒤: 이미 실패한 2건은 하루 제한으로 건너뛰고 미시도였던 1건만 시도한다.
    now_ts[0] += 600.0
    current_utc[0] += timedelta(minutes=10)
    service.sync_once(max_details=3)
    assert len(analyzer.calls) == 6

    now_ts[0] += 43200.0
    current_utc[0] += timedelta(hours=12)
    service.sync_once(max_details=3)
    assert len(analyzer.calls) == 6

    # 하루(24시간)가 지난 뒤 AI가 정상 응답하면 재분석해 AI 결과로 승격되고 이후 더 부르지 않는다.
    analyzer.result_fn = lambda _call: AnalysisResult(
        purpose=NoticePurpose.MONEY,
        summary="AI 분석 완료",
        benefit_text="200만원",
        apply_method="온라인 접수",
        apply_url="",
        eligibility=EligibilityCriteria(),
        deadlines=(DeadlineSpec(label="신청 마감", kind=DeadlineKind.APPLY, ends_at="2027-01-15"),),
        confidence=0.95,
        source="anthropic",
    )
    now_ts[0] += 50000.0
    current_utc[0] += timedelta(hours=13)
    service.sync_once(max_details=3)
    assert len(analyzer.calls) == 9
    upgraded = notice_repo.get_by_id("202")
    assert upgraded is not None and upgraded.analysis_source == "anthropic"

    now_ts[0] += 90000.0
    current_utc[0] += timedelta(days=2)
    service.sync_once(max_details=3)
    assert len(analyzer.calls) == 9


def test_sync_never_overwrites_existing_deadlines_or_amount_on_empty_or_failed_asset(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    politeness = ServerPolitenessGate(
        db,
        min_interval_s=60.0,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    analyzer = RecordingAnalyzer(ai_enabled=True)
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="일정")]
    )

    state = {
        "updated": "2026-12-20",
        "body": "초기 본문",
        "img_status": 200,
    }

    def fake_get(self, url: str):
        if "mode=list" in url:
            upd = state["updated"]
            html = f"""
            <div class="board-list-box"><ul><li>
              <div class="board-text"><a href="?BoardMode=view&amp;DUID=700">장학 공지</a></div>
              <p class="info">조회수 1 | 작성일 2026-12-20 | 수정일 {upd} | 학생복지팀</p>
            </li></ul></div>
            """
            return _http_response(url, html)
        if "DUID=700" in url:
            html = f"""
            <div class="board-view-box"><ul>
              <li class="contents"><p>{state["body"]}</p><img src="/uploads/poster.png" /></li>
            </ul></div>
            """
            return _http_response(url, html)
        if "poster.png" in url:
            return _http_response(url, PNG_BYTES, status_code=state["img_status"])
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)

    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
    )

    # 초기 수집: 마감 2027-01-15, 금액 150만원 저장
    service.sync_once(max_details=2)
    saved = notice_repo.get_by_id("700")
    assert saved is not None
    assert saved.benefit_text == "150만원"
    assert saved.deadlines[0].ends_at == "2027-01-15T17:00"

    # 1) 원문에 마감과 금액이 그대로 있는데 새 분석 결과가 비었으면 기존 마감과 금액을 유지한다.
    state["updated"] = "2026-12-21"
    state["body"] = "1월 15일 17시까지 신청, 150만원 지급. 문의처가 바뀌었습니다"
    analyzer.next_result = AnalysisResult(
        purpose=NoticePurpose.MONEY,
        summary="빈 마감 결과",
        benefit_text="",
        apply_method="",
        apply_url="",
        eligibility=EligibilityCriteria(),
        deadlines=(),
        confidence=0.5,
        source="anthropic",
    )
    now_ts[0] += 120.0
    service.sync_once(max_details=2)
    after_empty = notice_repo.get_by_id("700")
    assert after_empty is not None
    assert after_empty.benefit_text == "150만원"
    assert after_empty.deadlines[0].ends_at == "2027-01-15T17:00"

    # 2) 내용이 바뀌고 다른 마감이 있어도 이미지 읽기에 실패했으면 기존 마감과 금액을 유지한다.
    #    (캐시되지 않은 새 포스터 주소로 이미지 읽기 실패 재현)
    def fake_get_broken_new_img(self, url: str):
        if "DUID=700" in url:
            html = """
            <div class="board-view-box"><ul>
              <li class="contents"><p>수정 본문 2</p><img src="/uploads/poster_v2.png" /></li>
            </ul></div>
            """
            return _http_response(url, html)
        if "poster_v2.png" in url:
            return _http_response(url, b"error", status_code=500)
        return fake_get(self, url)

    _mock_http_get(monkeypatch, fake_get_broken_new_img)
    state["updated"] = "2026-12-22"
    analyzer.next_result = AnalysisResult(
        purpose=NoticePurpose.MONEY,
        summary="불완전 결과",
        benefit_text="50만원",
        apply_method="",
        apply_url="",
        eligibility=EligibilityCriteria(),
        deadlines=(
            DeadlineSpec(label="불완전 마감", kind=DeadlineKind.APPLY, ends_at="2027-02-01"),
        ),
        confidence=0.8,
        source="anthropic",
    )
    now_ts[0] += 120.0
    service.sync_once(max_details=2)
    after_broken_asset = notice_repo.get_by_id("700")
    assert after_broken_asset is not None
    assert after_broken_asset.benefit_text == "150만원"
    assert after_broken_asset.deadlines[0].ends_at == "2027-01-15T17:00"

    # 3) 내용이 실제로 바뀌었고 모든 자료(새 포스터)까지 읽었으면 새 마감과 금액으로 갱신한다.
    def fake_get_valid_new_img(self, url: str):
        if "DUID=700" in url:
            html = """
            <div class="board-view-box"><ul>
              <li class="contents"><p>수정 본문 3</p><img src="/uploads/poster_v3.png" /></li>
            </ul></div>
            """
            return _http_response(url, html)
        if "poster_v3.png" in url:
            return _http_response(url, PNG_BYTES, status_code=200)
        return fake_get(self, url)

    _mock_http_get(monkeypatch, fake_get_valid_new_img)
    state["updated"] = "2026-12-23"
    analyzer.next_result = AnalysisResult(
        purpose=NoticePurpose.MONEY,
        summary="연장된 마감",
        benefit_text="250만원",
        apply_method="",
        apply_url="",
        eligibility=EligibilityCriteria(),
        deadlines=(
            DeadlineSpec(label="연장 마감", kind=DeadlineKind.APPLY, ends_at="2027-02-10T18:00"),
        ),
        confidence=0.95,
        source="anthropic",
    )
    now_ts[0] += 120.0
    service.sync_once(max_details=2)
    after_valid_change = notice_repo.get_by_id("700")
    assert after_valid_change is not None
    assert after_valid_change.benefit_text == "250만원"
    assert after_valid_change.deadlines[0].ends_at == "2027-02-10T18:00"


def test_scheduler_keeps_late_night_pause_but_runs_startup_when_zero_detailed(
    tmp_path: Path,
) -> None:
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    sync_service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=ServerPolitenessGate(db),
        analyzer=RecordingAnalyzer(),
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
    )

    # 심야 중지 규칙 확인 (평일 02:10, 주말 03:00 모두 빈 슬롯)
    assert SyncScheduler._decide_slot(datetime(2026, 12, 24, 2, 10)) == ("", False)
    assert SyncScheduler._decide_slot(datetime(2026, 12, 27, 3, 0)) == ("", False)

    # 상세 읽은 공지가 0건이면 심야(02:10)든 run_startup_sync=False여도 초기 1회 실행한다.
    pending_only = replace(
        build_sample_notices()[0],
        id="88001",
        detail_fetched=False,
        analysis_source="pending",
    )
    notice_repo.upsert_many([pending_only])
    sched_zero_detail = SyncScheduler(sync_service, run_startup_sync=False)
    assert sched_zero_detail.should_run_startup_sync(datetime(2026, 12, 24, 2, 10)) is True

    # 상세 읽은 공지가 1건 이상이면 심야 재시작 시 run_startup_sync=True여도 중지 규칙을 지킨다.
    detailed_one = replace(pending_only, detail_fetched=True, analysis_source="rule")
    notice_repo.upsert_many([detailed_one])
    sched_has_detail = SyncScheduler(sync_service, run_startup_sync=False)
    assert sched_has_detail.should_run_startup_sync(datetime(2026, 12, 24, 2, 10)) is False
    sched_night_default = SyncScheduler(sync_service, run_startup_sync=True)
    assert sched_night_default.should_run_startup_sync(datetime(2026, 12, 24, 2, 10)) is False
    assert sched_night_default.should_run_startup_sync(datetime(2026, 12, 24, 10, 0)) is True


def test_politeness_gate_waits_for_short_interval_without_busy_spin(
    tmp_path: Path, monkeypatch
) -> None:
    import time

    db = SqliteManager(tmp_path / "gate.db")
    db.initialize()
    slept: list[float] = []
    monkeypatch.setattr(time, "sleep", lambda s: slept.append(s))

    gate = ServerPolitenessGate(db)
    assert gate.try_acquire("www") == (True, "ok")
    assert gate.try_acquire("www", asset=True, min_interval_override=2.0, max_wait_s=4.0) == (
        True,
        "ok",
    )
    assert len(slept) == 1
    assert 1.5 <= slept[0] <= 2.1
    # 60초 기본 간격은 max_wait_s=4.0 범위를 넘으므로 기다리지 않고 즉시 거절한다.
    assert gate.try_acquire("www", max_wait_s=4.0) == (False, "interval")


def test_pii_redacted_before_db_save_and_on_startup_while_keeping_raw_content_hash(
    tmp_path: Path, monkeypatch
) -> None:
    from app.services.sync_service import compute_notice_content_hash

    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()

    # 시작 전 DB에 이미 개인정보가 섞인 본문과 제목 꼬리표가 저장되어 있던 상황 재현
    raw_legacy_body = (
        "담당자 개인 연락처 010-0000-2222, 개인메일 xxxx@gmail.com, "
        "학번: 2021000111, 문의처 02-940-5061 / aaaa@kw.ac.kr"
    )
    legacy_hash = compute_notice_content_hash("기존 장학 안내", raw_legacy_body, ())
    with db.connection() as conn:
        conn.execute(
            """
            INSERT INTO notices (
                id, source_board, board_label, department, college, title, summary,
                body_text, source_url, posted_at, updated_at, purpose, deadlines_json,
                attachments_json, content_hash, analysis_source, detail_fetched
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "legacy-1",
                "kw-notice",
                "광운대 메인 공지",
                "학생복지팀",
                "",
                "기존 장학 안내 신규게시글 Attachment",
                "문의 010-0000-2222",
                raw_legacy_body,
                "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=1",
                "2026-12-20",
                "2026-12-20",
                "money",
                '[{"label":"신청","kind":"apply","ends_at":"2027-01-10",'
                '"evidence_quote":"제출 yyyy@naver.com 2027-01-10"}]',
                '[{"id":"a1","filename":"f.pdf","file_ext":"pdf",'
                '"source_url":"https://www.kw.ac.kr/f.pdf",'
                '"page_url":"https://www.kw.ac.kr/f.pdf",'
                '"extracted_preview":"주민번호 010203-3456789"}]',
                legacy_hash,
                "rule",
                1,
            ),
        )

    container = AppContainer(cfg)
    cleaned_legacy = container.notice_repo.get_by_id("legacy-1")
    assert cleaned_legacy is not None
    assert cleaned_legacy.title == "기존 장학 안내"
    assert "010-0000-2222" not in cleaned_legacy.body_text
    assert "xxxx@gmail.com" not in cleaned_legacy.body_text
    assert "2021000111" not in cleaned_legacy.body_text
    assert "[연락처]" in cleaned_legacy.body_text
    assert "[이메일]" in cleaned_legacy.body_text
    assert "02-940-5061" in cleaned_legacy.body_text
    assert "aaaa@kw.ac.kr" in cleaned_legacy.body_text
    assert "yyyy@naver.com" not in cleaned_legacy.deadlines[0].evidence_quote
    assert "010203-3456789" not in cleaned_legacy.attachments[0].extracted_preview
    assert cleaned_legacy.content_hash == legacy_hash

    # 신규 수집 시에도 content_hash는 마스킹 전 원문으로 계산되고 DB에는 마스킹 본문만 저장된다.
    now_ts = [1000.0]
    politeness = ServerPolitenessGate(
        container.db,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    analyzer = RecordingAnalyzer(ai_enabled=True)
    raw_new_body = "조교 신청 문의: 010-0000-9999 또는 bbbb@kw.ac.kr, 개인메일 zzzz@daum.net"
    long_att_text = (
        "첨부 상세 안내 문장입니다. " * 400
    ) + "문의 010-0000-7777 마감 2027-01-25 18:00"
    analyzer.next_result = AnalysisResult(
        purpose=NoticePurpose.CAREER,
        summary="문의 010-0000-9999 조교 모집",
        benefit_text="월 80만원",
        apply_method="메일 제출 zzzz@daum.net / bbbb@kw.ac.kr",
        apply_url="",
        eligibility=EligibilityCriteria(summary_text="학부생"),
        deadlines=(
            DeadlineSpec(
                label="서류 제출",
                kind=DeadlineKind.APPLY,
                ends_at="2027-01-25T18:00",
                evidence_quote="010-0000-9999 로 2027-01-25 18:00 까지",
            ),
        ),
        confidence=0.92,
        source="anthropic",
    )
    container.campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="일정")]
    )

    def fake_get(self, url: str):
        if "mode=list" in url:
            return _http_response(
                url,
                """
                <div class="board-list-box"><ul><li>
                  <div class="board-text">
                    <a href="?BoardMode=view&amp;DUID=61000">
                      행정조교 모집 공고 신규게시글 Attachment
                    </a>
                  </div>
                  <p class="info">조회수 5 | 작성일 2026-12-25 | 교육지원팀</p>
                </li></ul></div>
                """,
            )
        if "DUID=61000" in url:
            return _http_response(
                url,
                f"""
                <div class="board-view-box"><ul>
                  <li class="attachment"><a href="/files/long.hwpx">모집요강.hwpx</a></li>
                  <li class="contents"><p>{raw_new_body}</p></li>
                </ul></div>
                """,
            )
        if "long.hwpx" in url:
            return _http_response(url, _make_hwpx(long_att_text))
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)
    service = CampusSyncService(
        config=cfg,
        notice_repo=container.notice_repo,
        campus_repo=container.campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
    )
    service.sync_once(max_details=2)

    # 분석기에는 첨부 전문(최대 20000자)이 전달되고 DB 미리보기는 320자 이내로 저장된다.
    assert len(analyzer.calls) == 1
    passed_att_text = analyzer.calls[0]["attachment_texts"][0][1]
    assert len(passed_att_text) > 4500
    assert "2027-01-25 18:00" in passed_att_text

    saved = container.notice_repo.get_by_id("61000")
    assert saved is not None
    assert saved.title == "행정조교 모집 공고"
    expected_raw_hash = compute_notice_content_hash(
        "행정조교 모집 공고", raw_new_body, saved.attachments
    )
    assert saved.content_hash == expected_raw_hash
    assert "010-0000-9999" not in saved.body_text
    assert "zzzz@daum.net" not in saved.body_text
    assert "bbbb@kw.ac.kr" in saved.body_text
    assert "010-0000-9999" not in saved.deadlines[0].evidence_quote
    assert len(saved.attachments[0].extracted_preview) <= 320


def test_spam_ads_are_skipped_or_scrubbed_and_ai_is_spam_never_reanalyzed(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    politeness = ServerPolitenessGate(
        db,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    analyzer = RecordingAnalyzer(ai_enabled=True)
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="일정")]
    )

    # 이미 DB에 저장되어 있던 광고 글 + 꼬리표가 붙은 기존 정상 공지
    already_saved_ad = replace(
        build_sample_notices()[0],
        id="aicon-9901",
        source_board="aicon",
        title="【라인HNK5577】 스웨디시 방문 마사지",
        body_text="광고 본문",
        analysis_source="rule",
        detail_fetched=True,
    )
    already_saved_dirty_title = replace(
        build_sample_notices()[1],
        id="54001",
        source_board="kw-notice",
        title="네트워크 및 정보시스템 일시 중단 안내 신규게시글 Attachment",
        source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=54001",
        updated_at="2026-12-22",
        analysis_source="anthropic",
        detail_fetched=True,
    )
    notice_repo.upsert_many([already_saved_ad, already_saved_dirty_title])

    detail_requests: list[str] = []

    def fake_get(self, url: str):
        if "mode=list" in url:
            return _http_response(
                url,
                """
                <div class="board-list-box"><ul>
                  <li>
                    <div class="board-text">
                      <a href="?BoardMode=view&amp;DUID=54001">
                        네트워크 및 정보시스템 일시 중단 안내 신규게시글 Attachment
                      </a>
                    </div>
                    <p class="info">
                      조회수 10 | 작성일 2026-12-22 | 수정일 2026-12-22 | 정보통신처
                    </p>
                  </li>
                  <li>
                    <div class="board-text">
                      <a href="?BoardMode=view&amp;DUID=54002">특별 이벤트 안내</a>
                    </div>
                    <p class="info">조회수 3 | 작성일 2026-12-25 | 수정일 2026-12-25 | 외부</p>
                  </li>
                </ul></div>
                """,
            )
        if "aicon.kw.ac.kr/main/main.php" in url:
            return _http_response(
                url,
                """
                <ul>
                  <li>
                    <a href="../administration/notice.php?admin_mode=read&amp;no=9901">
                      【라인HNK5577】 스웨디시 방문 마사지 2026.12.25
                    </a>
                  </li>
                  <li>
                    <a href="../administration/notice.php?admin_mode=read&amp;no=9902">
                      【카톡AB1234】 출장 케어 안내 2026.12.25
                    </a>
                  </li>
                </ul>
                """,
            )
        detail_requests.append(url)
        if "DUID=54002" in url:
            return _http_response(
                url,
                "<div class='board-view-box'><li class='contents'>외부 도박 광고 본문</li></div>",
            )
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)

    # 54002는 제목만으로는 애매하나 AI가 is_spam=True로 판별하는 경우
    analyzer.next_result = AnalysisResult(
        purpose=NoticePurpose.LIFE,
        summary="광고",
        benefit_text="100만원",
        apply_method="",
        apply_url="",
        eligibility=EligibilityCriteria(),
        deadlines=(DeadlineSpec(label="가짜", kind=DeadlineKind.APPLY, ends_at="2027-01-10"),),
        confidence=0.99,
        source="anthropic",
        is_spam=True,
    )

    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
    )

    service.sync_once(max_details=3)

    # 1) 새 광고(aicon-9902)는 상세도 읽지 않고 AI도 부르지 않으며 DB에 저장하지 않는다.
    assert notice_repo.get_by_id("aicon-9902") is None
    assert not any("no=9901" in u or "no=9902" in u for u in detail_requests)

    # 2) 이미 저장된 광고(aicon-9901)는 spam으로 바뀌고 본문·이미지·첨부·마감이 비워진다.
    scrubbed_ad = notice_repo.get_by_id("aicon-9901")
    assert scrubbed_ad is not None
    assert scrubbed_ad.analysis_source == "spam"
    assert scrubbed_ad.body_text == ""
    assert scrubbed_ad.deadlines == ()
    assert scrubbed_ad.attachments == ()
    assert scrubbed_ad.images == ()

    # 3) 이미 저장된 제목 꼬리표(54001)는 재분석 없이 다음 수집 때 곧바로 깨끗한 제목으로 고쳐진다.
    fixed_54001 = notice_repo.get_by_id("54001")
    assert fixed_54001 is not None
    assert fixed_54001.title == "네트워크 및 정보시스템 일시 중단 안내"
    assert not any("DUID=54001" in u for u in detail_requests)

    # 4) AI가 is_spam=True로 판별한 54002도 spam으로 비워 저장되고 다음 회차에 다시 분석하지 않는다.
    ai_spam = notice_repo.get_by_id("54002")
    assert ai_spam is not None
    assert ai_spam.analysis_source == "spam"
    assert ai_spam.body_text == ""
    assert ai_spam.deadlines == ()
    assert len(analyzer.calls) == 1

    now_ts[0] += 120.0
    service.sync_once(max_details=3)
    assert len(analyzer.calls) == 1


def test_empty_detail_retries_next_day_with_6mb_image_cap_and_dec_jan_calendar(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    slept: list[float] = []

    def fake_sleep(sec: float) -> None:
        slept.append(sec)
        now_ts[0] += sec

    current_utc = [datetime(2026, 12, 26, 2, 0, tzinfo=UTC)]  # KST 2026-12-26 11:00 (12월)
    politeness = ServerPolitenessGate(db, time_fn=lambda: now_ts[0], sleep_fn=fake_sleep)
    analyzer = RecordingAnalyzer(ai_enabled=True)
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)

    # 기존 2027 학사일정이 있을 때 2027 응답이 비어 오면 기존 것을 지우지 않아야 한다.
    campus_repo.replace_calendar(
        2027, [AcademicEvent(start="2027-03-02", end="2027-03-02", title="기존 2027 개강")]
    )

    detail_ready = [False]
    # 2.5MB PNG 3장 -> 첫 2장(5.0MB)까지만 받고 3번째(합 7.5MB > 6MB)부터는 더 받지 않아야 한다.
    big_png_2_5mb = PNG_BYTES + (b"x" * (2_500_000 - len(PNG_BYTES)))
    fetched_urls: list[str] = []

    def fake_get(self, url: str):
        fetched_urls.append(url)
        if "mode=list" in url:
            return _http_response(
                url,
                """
                <div class="board-list-box"><ul><li>
                  <div class="board-text">
                    <a href="?BoardMode=view&amp;DUID=62000">포스터 지연 게시 공지</a>
                  </div>
                  <p class="info">조회수 1 | 작성일 2026-12-26 | 학생복지팀</p>
                </li></ul></div>
                """,
            )
        if "list5_detail.jsp?sy=2026&sm=" in url:
            return _http_response(
                url,
                "<div class='schedule-this-yearlist'><ul class='list'>"
                "<li><strong>12.28</strong><p>동계 계절학기 개강</p></li></ul></div>",
            )
        if "list5_detail.jsp?sy=2027&sm=" in url:
            if not detail_ready[0]:
                # 아직 미게시(빈 목록)
                return _http_response(url, "<div class='schedule-this-yearlist'></div>")
            return _http_response(
                url,
                "<div class='schedule-this-yearlist'><ul class='list'>"
                "<li><strong>02.18 ~ 02.19</strong><p>2027-1학기 수강신청</p></li></ul></div>",
            )
        if "DUID=62000" in url:
            if not detail_ready[0]:
                # 본문도 비고 이미지·첨부도 없는 빈 상세
                return _http_response(
                    url, "<div class='board-view-box'><li class='contents'>   </li></div>"
                )
            return _http_response(
                url,
                """
                <div class='board-view-box'><ul><li class='contents'>
                  <img src='/uploads/big1.png' />
                  <img src='/uploads/big2.png' />
                  <img src='/uploads/big3.png' />
                  <img src='/uploads/big4.png' />
                </li></ul></div>
                """,
            )
        if "/uploads/big" in url:
            return _http_response(url, big_png_2_5mb)
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)

    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
        clock=lambda: current_utc[0],
    )

    # 1일차(12월 26일): 2026·2027 두 해 학사일정을 요청하고 빈 2027은 기존 일정을 보존한다.
    service.sync_once(include_campus_portal=True, max_details=2)
    assert "https://www.kw.ac.kr/KWBoard/list5_detail.jsp?sy=2026&sm=" in fetched_urls
    assert "https://www.kw.ac.kr/KWBoard/list5_detail.jsp?sy=2027&sm=" in fetched_urls
    cal_titles = [e.title for e in campus_repo.list_calendar()]
    assert "동계 계절학기 개강" in cal_titles
    assert "기존 2027 개강" in cal_titles

    # 빈 상세 공지는 pending으로 남고 분석기를 부르지 않으며 같은 날 재요청하지 않는다.
    pending = notice_repo.get_by_id("62000")
    assert pending is not None
    assert pending.detail_fetched is False
    assert pending.analysis_source == "pending"
    assert len(analyzer.calls) == 0

    fetched_urls.clear()
    now_ts[0] += 3600.0
    current_utc[0] += timedelta(hours=3)  # 여전히 KST 12월 26일
    service.sync_once(include_campus_portal=False, max_details=2)
    assert not any("DUID=62000" in u for u in fetched_urls)

    # 다음 날 + 2027 학사일정 게시 & 포스터 게시: 다시 읽고 이미지 합 6MB 한도를 지킨다.
    detail_ready[0] = True
    fetched_urls.clear()
    now_ts[0] += 86400.0
    current_utc[0] = datetime(2027, 1, 5, 2, 0, tzinfo=UTC)  # 다음 해 1월에도 2027·2026 함께 확인
    service.sync_once(include_campus_portal=True, max_details=2)

    assert "https://www.kw.ac.kr/KWBoard/list5_detail.jsp?sy=2027&sm=" in fetched_urls
    assert "https://www.kw.ac.kr/KWBoard/list5_detail.jsp?sy=2026&sm=" in fetched_urls
    assert any(e.title == "2027-1학기 수강신청" for e in campus_repo.list_calendar())

    done = notice_repo.get_by_id("62000")
    assert done is not None and done.detail_fetched is True
    assert len(analyzer.calls) == 1
    # 2.5MB 이미지 2장(5.0MB)까지만 분석기에 전달되고 4번째 이미지는 요청조차 하지 않는다.
    assert len(analyzer.calls[0]["images"]) == 2
    assert sum(len(b) for _, b in analyzer.calls[0]["images"]) <= 6 * 1024 * 1024
    assert not any("big4.png" in u for u in fetched_urls)


def test_review_skeleton_a_b_c_prewrite_crash_guard_and_incomplete_asset_retries(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    current_utc = [datetime(2026, 12, 26, 3, 0, tzinfo=UTC)]
    politeness = ServerPolitenessGate(
        db,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="일정")]
    )
    analyzer = RecordingAnalyzer(ai_enabled=True)

    poster_ok = [False]
    crash_on_701 = [True]

    def call_or_crash(call):
        if "폭탄공지" in str(call["title"]) and crash_on_701[0]:
            raise RuntimeError("simulated mid-analysis crash")
        return AnalysisResult(
            purpose=NoticePurpose.MONEY,
            summary="정상 분석",
            benefit_text="100만원",
            apply_method="온라인",
            apply_url="",
            eligibility=EligibilityCriteria(grades=(1, 2), summary_text="1~2학년"),
            deadlines=(DeadlineSpec(label="신청", kind=DeadlineKind.APPLY, ends_at="2027-01-20"),),
            confidence=0.9,
            source="anthropic",
        )

    analyzer.result_fn = call_or_crash

    def fake_get(self, url: str):
        if "mode=list" in url:
            return _http_response(
                url,
                """
                <div class="board-list-box"><ul>
                  <li>
                    <div class="board-text">
                      <a href="?BoardMode=view&amp;DUID=702">먼저성공공지</a>
                    </div>
                    <p class="info">조회수 1 | 작성일 2026-12-26 | 학생복지팀</p>
                  </li>
                  <li>
                    <div class="board-text">
                      <a href="?BoardMode=view&amp;DUID=701">폭탄공지</a>
                    </div>
                    <p class="info">조회수 1 | 작성일 2026-12-25 | 학생복지팀</p>
                  </li>
                  <li>
                    <div class="board-text">
                      <a href="?BoardMode=view&amp;DUID=703">포스터복구공지</a>
                    </div>
                    <p class="info">조회수 1 | 작성일 2026-12-24 | 학생복지팀</p>
                  </li>
                </ul></div>
                """,
            )
        if "DUID=702" in url:
            return _http_response(
                url,
                "<div class='board-view-box'><li class='contents'>"
                "<a href='http://[신청서]/a.hwp'>깨진</a>본문 702</li></div>",
            )
        if "DUID=701" in url:
            return _http_response(
                url, "<div class='board-view-box'><li class='contents'>본문 701</li></div>"
            )
        if "DUID=703" in url:
            return _http_response(
                url,
                "<div class='board-view-box'><li class='contents'>본문 703"
                "<img src='/uploads/late.png' /></li></div>",
            )
        if "late.png" in url:
            if not poster_ok[0]:
                return _http_response(url, b"err", status_code=500)
            return _http_response(url, PNG_BYTES, status_code=200)
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)
    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
        clock=lambda: current_utc[0],
    )

    # A & 뼈대: 701 분석 중 예외가 터져도 이미 분석한 702는 즉시 DB에 저장되고,
    # 701도 처리 전에 시도 기록이 남아 같은 시간대 재호출을 막으며, 703까지 계속 진행한다.
    service.sync_once(max_details=3)
    n702 = notice_repo.get_by_id("702")
    assert n702 is not None and n702.detail_fetched is True and n702.benefit_text == "100만원"

    st701 = notice_repo.get_sync_state("701")
    assert st701 is not None and st701.attempt_count == 1
    assert st701.ai_attempts == 1
    assert st701.next_attempt_at > current_utc[0].isoformat(timespec="seconds")

    # C: 새 공지 703의 포스터가 첫 시도에 실패했으므로 assets_complete=False로 남고,
    # 다음 시도 시각이 되면 다시 읽어 포스터 이미지를 분석기에 넘긴다.
    st703 = notice_repo.get_sync_state("703")
    assert st703 is not None and st703.assets_complete is False

    poster_ok[0] = True
    now_ts[0] += 36000.0
    current_utc[0] += timedelta(hours=7)
    service.sync_once(max_details=3)
    st703_after = notice_repo.get_sync_state("703")
    assert st703_after is not None and st703_after.assets_complete is True
    assert any(c["title"] == "포스터복구공지" and len(c["images"]) == 1 for c in analyzer.calls)


@pytest.mark.parametrize(("asset_status", "retries"), [(500, 2), (404, 0)])
def test_review_b_c_politeness_leaves_pending_and_broken_edited_asset_stops_retrying(
    tmp_path: Path, monkeypatch, asset_status: int, retries: int
) -> None:
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    current_utc = [datetime(2026, 12, 26, 4, 0, tzinfo=UTC)]
    politeness = ServerPolitenessGate(
        db,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="일정")]
    )
    analyzer = RecordingAnalyzer(ai_enabled=True)

    # C-2: 자산 서버가 하루 한도에 걸려 포스터를 못 받으면 AI를 부르지 않고 pending으로 남긴다.
    today_kst = datetime.fromtimestamp(now_ts[0], tz=ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO politeness_state "
            "(server_key, last_request_ts, cooldown_until_ts, day_kst, "
            "day_count, detail_day_count, consecutive_blocks) "
            "VALUES ('wix-arch', 900, 0, ?, 8, 4, 0)",
            (today_kst,),
        )

    def fake_get_throttled(self, url: str):
        if "mode=list" in url:
            return _http_response(
                url,
                """
                <div class="board-list-box"><ul><li>
                  <div class="board-text">
                    <a href="?BoardMode=view&amp;DUID=801">한도제한공지</a>
                  </div>
                  <p class="info">조회수 1 | 작성일 2026-12-26 | 건축학부</p>
                </li></ul></div>
                """,
            )
        if "DUID=801" in url:
            return _http_response(
                url,
                "<div class='board-view-box'><li class='contents'>본문"
                "<img src='https://www.kwuarchitecture.com/p.png' /></li></div>",
            )
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get_throttled)
    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
        clock=lambda: current_utc[0],
    )
    service.sync_once(max_details=2)
    n801 = notice_repo.get_by_id("801")
    assert n801 is not None
    assert n801.detail_fetched is False
    assert n801.analysis_source == "pending"
    assert len(analyzer.calls) == 0

    # B: 깨진 자산이 있으면 새 해시·updated_at을 저장하고 3회까지만 재시도한다.
    notice_repo.upsert_many(
        [
            Notice(
                id="802",
                source_board="kw-notice",
                board_label="광운대 메인 공지",
                department="학생복지팀",
                college="",
                title="수정공지",
                summary="기존 요약",
                body_text="기존 본문",
                source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=802",
                posted_at="2026-12-20",
                updated_at="2026-12-20",
                purpose=NoticePurpose.MONEY,
                benefit_text="150만원",
                deadlines=(
                    DeadlineSpec(label="기존", kind=DeadlineKind.APPLY, ends_at="2027-01-15"),
                ),
                content_hash="oldhash",
                analysis_source="anthropic",
                detail_fetched=True,
            )
        ]
    )

    def fake_get_broken_edit(self, url: str):
        if "mode=list" in url:
            return _http_response(
                url,
                """
                <div class="board-list-box"><ul><li>
                  <div class="board-text"><a href="?BoardMode=view&amp;DUID=802">수정공지</a></div>
                  <p class="info">조회수 1 | 작성일 2026-12-20 | 수정일 2026-12-25 | 학생복지팀</p>
                </li></ul></div>
                """,
            )
        if "DUID=802" in url:
            return _http_response(
                url,
                "<div class='board-view-box'><li class='attachment'>"
                "<a href='/files/dead404.pdf'>안내.pdf</a></li>"
                "<li class='contents'>바뀐 본문</li></div>",
            )
        if "dead404.pdf" in url:
            return _http_response(url, b"missing", status_code=asset_status)
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get_broken_edit)
    now_ts[0] += 120.0
    service.sync_once(max_details=2)
    n802 = notice_repo.get_by_id("802")
    assert n802 is not None
    assert n802.updated_at == "2026-12-25"
    assert n802.content_hash != "oldhash"
    assert len(analyzer.calls) == 1

    # 잠깐의 장애(500)면 옛 마감을 지키고, 영영 못 읽는 첨부(404)면 본문의 새 마감을 받아들인다
    expected = "2027-01-15" if asset_status == 500 else "2027-01-15T17:00"
    assert n802.deadlines[0].ends_at == expected

    # 자산이 계속 500이면 AI를 다시 부르지 않고 세 번 뒤에는 한 주를 쉰다. 404는 재시도하지 않는다.
    for _ in range(5):
        now_ts[0] += 90000.0
        current_utc[0] += timedelta(days=1)
        service.sync_once(max_details=2)
    assert len(analyzer.calls) == 1
    st802 = notice_repo.get_sync_state("802")
    assert st802 is not None and st802.asset_retries == retries


def test_review_d_q_streaming_cutoff_and_one_hour_negative_image_cache(
    tmp_path: Path, monkeypatch
) -> None:
    from app.adapters.crawler.asset_reader import UnreadableAssetError

    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    current_utc = [datetime(2026, 12, 26, 5, 0, tzinfo=UTC)]
    chunks_yielded = [0]
    http_hits = [0]
    serve_oversized = [True]

    class EndlessStream(httpx.SyncByteStream):
        def __iter__(self):
            yield PNG_BYTES
            for _ in range(400):  # 총 40MB 스트림 (Content-Length 미제공)
                chunks_yielded[0] += 1
                yield b"X" * (100 * 1024)

    def fake_send(self, request: httpx.Request, **kwargs) -> httpx.Response:
        http_hits[0] += 1
        if serve_oversized[0]:
            return httpx.Response(
                status_code=200,
                headers={"content-type": "image/png"},
                stream=EndlessStream(),
                request=request,
            )
        return _http_response(str(request.url), PNG_BYTES, content_type="image/png")

    monkeypatch.setattr(httpx.Client, "send", fake_send)
    service = CampusSyncService(
        config=cfg,
        notice_repo=SqliteNoticeRepository(db),
        campus_repo=SqliteCampusInfoRepository(db),
        url_guard=AllowlistedUrlGuard(),
        politeness=ServerPolitenessGate(db),
        analyzer=RecordingAnalyzer(),
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
        clock=lambda: current_utc[0],
    )

    img_url = "https://www.kw.ac.kr/uploads/huge_stream.png"
    try:
        service.fetch_and_cache_image(img_url)
        raise AssertionError("expected UnreadableAssetError")
    except UnreadableAssetError:
        pass

    # D: 40MB 끝까지 다 받지 않고 25MB(약 256청크) 부근에서 스트림을 즉시 끊는다.
    assert 250 < chunks_yielded[0] < 262
    assert http_hits[0] == 1

    # Q: 실패한 이미지 주소는 1시간 동안 네트워크 재요청 없이 즉시 거절한다.
    serve_oversized[0] = False
    current_utc[0] += timedelta(minutes=30)
    try:
        service.fetch_and_cache_image(img_url)
        raise AssertionError("expected cached failure")
    except UnreadableAssetError:
        pass
    assert http_hits[0] == 1

    # 1시간 경과 후에는 다시 받아 캐싱한다.
    current_utc[0] += timedelta(minutes=31)
    data, mime = service.fetch_and_cache_image(img_url)
    assert mime == "image/png" and data == PNG_BYTES
    assert http_hits[0] == 2


def test_review_e_h_i_j_k_reanalysis_full_text_ai_guard_circuit_breaker_and_cache_pii(
    tmp_path: Path, monkeypatch
) -> None:
    from app.domain.notice import AttachmentDeliveryMode, NoticeAttachment

    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    current_utc = [datetime(2026, 12, 26, 6, 0, tzinfo=UTC)]
    politeness = ServerPolitenessGate(
        db,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="일정")]
    )
    analyzer = RecordingAnalyzer(ai_enabled=True)

    # E: rule로 분석되어 마감 3개와 320자 미리보기만 가진 기존 공지 (첨부 전문 캐시 없음)
    three_deadlines = (
        DeadlineSpec(label="1차", kind=DeadlineKind.APPLY, ends_at="2027-01-10"),
        DeadlineSpec(label="2차", kind=DeadlineKind.APPLY, ends_at="2027-01-20"),
        DeadlineSpec(label="3차", kind=DeadlineKind.APPLY, ends_at="2027-01-30"),
    )
    rule_notice = Notice(
        id="901",
        source_board="kw-notice",
        board_label="광운대 메인 공지",
        department="학사지원팀",
        college="",
        title="다중마감공지",
        summary="요약",
        body_text="본문",
        source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=901",
        posted_at="2026-12-24",
        updated_at="2026-12-24",
        purpose=NoticePurpose.ACADEMIC,
        deadlines=three_deadlines,
        attachments=(
            NoticeAttachment(
                id="att-901",
                filename="schedule.hwpx (45KB)",
                file_ext="hwpx",
                source_url="https://www.kw.ac.kr/files/schedule.hwpx",
                page_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=901",
                delivery_mode=AttachmentDeliveryMode.DIRECT_REDIRECT,
                extracted_preview="짧은 320자 미리보기에는 1차 마감만 있음",
            ),
        ),
        content_hash="hash901",
        analysis_source="rule",
        detail_fetched=True,
    )

    # H & I: AI가 이미 읽은 본문·자격·마감이 있는 공지
    ai_notice = Notice(
        id="902",
        source_board="kw-notice",
        board_label="광운대 메인 공지",
        department="학생복지팀",
        college="",
        title="AI기분석장학",
        summary="AI 요약",
        body_text="기존 정상 장학 본문",
        source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=902",
        posted_at="2026-12-25",
        updated_at="2026-12-25",
        purpose=NoticePurpose.MONEY,
        benefit_text="학기별 200만원",
        eligibility=EligibilityCriteria(grades=(2, 3), summary_text="2~3학년 재학생"),
        deadlines=(DeadlineSpec(label="장학마감", kind=DeadlineKind.APPLY, ends_at="2027-01-25"),),
        content_hash="hash902",
        analysis_source="anthropic",
        detail_fetched=True,
    )
    notice_repo.upsert_many([rule_notice, ai_notice])

    att_available = [False]
    maintenance_902 = [True]
    upd_902 = ["2026-12-26"]

    def fake_get(self, url: str):
        if "mode=list" in url:
            return _http_response(
                url,
                f"""
                <div class="board-list-box"><ul><li>
                  <div class="board-text">
                    <a href="?BoardMode=view&amp;DUID=902">AI기분석장학</a>
                  </div>
                  <p class="info">
                    조회수 1 | 작성일 2026-12-25 | 수정일 {upd_902[0]} | 학생복지팀
                  </p>
                </li></ul></div>
                """,
            )
        if "DUID=902" in url:
            if maintenance_902[0]:
                # H: 점검 화면(200 OK이나 본문·이미지·첨부 모두 비어 있음)
                return _http_response(url, "<html><body>시스템 점검 중</body></html>")
            return _http_response(
                url, "<div class='board-view-box'><li class='contents'>수정된 본문</li></div>"
            )
        if "schedule.hwpx" in url:
            if not att_available[0]:
                return _http_response(url, b"err", status_code=500)
            long_doc = ("안내 " * 2000) + "개인번호 010-0000-5555 최종마감 2027-01-30"
            return _http_response(url, _make_hwpx(long_doc))
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)
    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
        clock=lambda: current_utc[0],
    )

    # 1) 첨부 다운로드 실패 시 320자 미리보기로 AI를 부르지 않고 덜 읽은 상태로 남기며,
    #    점검 화면(902)도 기존 본문과 자격을 절대 지우지 않는다.
    service.sync_once(max_details=2)
    assert len(analyzer.calls) == 0
    saved_901 = notice_repo.get_by_id("901")
    assert saved_901 is not None and len(saved_901.deadlines) == 3
    st_901 = notice_repo.get_sync_state("901")
    assert st_901 is not None and st_901.assets_complete is False

    saved_902 = notice_repo.get_by_id("902")
    assert saved_902 is not None
    assert saved_902.body_text == "기존 정상 장학 본문"
    assert saved_902.eligibility.grades == (2, 3)

    # 2) I: AI 장애로 rule 폴백 시 기존 AI 마감·금액·자격을 유지하고 재시도로 남긴다.
    maintenance_902[0] = False
    att_available[0] = True
    analyzer.result_fn = lambda _c: AnalysisResult(
        purpose=NoticePurpose.LIFE,
        summary="규칙 폴백",
        benefit_text="",
        apply_method="",
        apply_url="",
        eligibility=EligibilityCriteria(),
        deadlines=(
            DeadlineSpec(label="잘못된마감", kind=DeadlineKind.APPLY, ends_at="2027-01-01"),
        ),
        confidence=0.5,
        source="rule",
    )
    now_ts[0] += 90000.0
    current_utc[0] += timedelta(days=1)
    service.sync_once(max_details=2)

    kept_902 = notice_repo.get_by_id("902")
    assert kept_902 is not None
    assert kept_902.benefit_text == "학기별 200만원"
    assert kept_902.eligibility.grades == (2, 3)
    assert kept_902.deadlines[0].ends_at == "2027-01-25"
    assert kept_902.analysis_source == "anthropic"
    st_902 = notice_repo.get_sync_state("902")
    assert st_902 is not None and st_902.ai_succeeded is False

    # K: analysis_cache에 저장된 첨부 전문에도 개인 연락처가 마스킹되어 있어야 한다.
    cached_901 = notice_repo.get_cached_analysis("hash901")
    assert cached_901 is not None
    att_pairs = cached_901["attachment_texts"]
    assert len(att_pairs[0][1]) > 4000
    assert "010-0000-5555" not in att_pairs[0][1]
    assert "[연락처]" in att_pairs[0][1]

    # J & 뼈대: 같은 해시에 대한 AI 실패 재시도는 하루 한 번, 다섯 번이면 한 주를 쉰다.
    for _ in range(6):
        now_ts[0] += 90000.0
        current_utc[0] += timedelta(days=1)
        service.sync_once(max_details=2)
    st_902_final = notice_repo.get_sync_state("902")
    assert st_902_final is not None and st_902_final.ai_attempts == 4
    assert st_902_final.next_attempt_at > (current_utc[0] + timedelta(days=4)).isoformat()


def test_review_f_g_j_l_m_n_o_caps_e3_round_robin_empty_meals_and_scheduler_resilience(
    tmp_path: Path, monkeypatch
) -> None:
    import sqlite3

    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    current_utc = [datetime(2026, 12, 26, 7, 0, tzinfo=UTC)]
    politeness = ServerPolitenessGate(
        db,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="일정")]
    )

    # G: 상세·자산 40% 예산 확인 (www 72 -> 상세·자산 28건 허용, 목록은 계속 허용)
    gate_db = SqliteManager(tmp_path / "budget.db")
    gate_db.initialize()
    t_budget = [1000.0]
    budget_gate = ServerPolitenessGate(
        gate_db, time_fn=lambda: t_budget[0], sleep_fn=lambda s: None
    )
    for _ in range(28):
        t_budget[0] += 3.0
        assert budget_gate.try_acquire("www", detail=True, min_interval_override=2.0) == (
            True,
            "ok",
        )
    t_budget[0] += 3.0
    assert budget_gate.try_acquire("www", detail=True, min_interval_override=2.0) == (
        False,
        "detail_cap",
    )
    t_budget[0] += 65.0
    assert budget_gate.try_acquire("www", detail=False, asset=False) == (True, "ok")

    # G: 평일 낮 슬롯은 20분 간격이다 (10:00과 10:10은 같은 슬롯, 10:20은 다음 슬롯).
    s1, _ = SyncScheduler._decide_slot(datetime(2026, 12, 24, 10, 0))
    s2, _ = SyncScheduler._decide_slot(datetime(2026, 12, 24, 10, 10))
    s3, _ = SyncScheduler._decide_slot(datetime(2026, 12, 24, 10, 20))
    assert s1 and s1 == s2 and s3 != s1

    # N: 이번 주 식단이 이미 저장되어 있을 때 표 없는 식단 화면이 와도 빈 식단으로 덮어쓰지 않는다.
    today_kst = current_utc[0].astimezone(ZoneInfo("Asia/Seoul")).date()
    this_monday = (today_kst - timedelta(days=today_kst.weekday())).isoformat()
    campus_repo.replace_meals(
        this_monday,
        [
            DailyCafeteriaMenu(
                date=this_monday,
                weekday="월",
                corners=(
                    MealCorner(
                        name="한식",
                        price="5,500원",
                        operating_time="11:30~14:00",
                        items=("제육볶음",),
                    ),
                ),
            )
        ],
    )

    # J: rule 공지 5건이 있어도 AI 재분석은 회차당 최대 3건만 수행한다.
    for idx in range(5):
        notice_repo.upsert_many(
            [
                Notice(
                    id=f"r-{idx}",
                    source_board="kw-notice",
                    board_label="광운대 메인 공지",
                    department="학사지원팀",
                    college="",
                    title=f"재분석대상 {idx}",
                    summary="",
                    body_text=f"본문 {idx}",
                    source_url=f"https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=95{idx}",
                    posted_at="2026-12-20",
                    updated_at="2026-12-20",
                    purpose=NoticePurpose.ACADEMIC,
                    content_hash=f"rh-{idx}",
                    analysis_source="rule",
                    detail_fetched=True,
                )
            ]
        )

    requested_urls: list[str] = []

    def fake_get(self, url: str):
        requested_urls.append(url)
        if "facility11.jsp" in url:
            return _http_response(url, "<html><body>표 없는 안내 화면</body></html>")
        if "mode=list" in url:
            return _http_response(
                url,
                """
                <div class="board-list-box"><ul>
                  <li>
                    <div class="board-text">
                      <a href="?BoardMode=view&amp;DUID=960">403상세공지</a>
                    </div>
                    <p class="info">조회수 1 | 작성일 2026-12-26 | 학사지원팀</p>
                  </li>
                  <li>
                    <div class="board-text">
                      <a href="?BoardMode=view&amp;DUID=961">500상세공지</a>
                    </div>
                    <p class="info">조회수 1 | 작성일 2026-12-25 | 학사지원팀</p>
                  </li>
                  <li>
                    <div class="board-text">
                      <a href="?BoardMode=view&amp;DUID=962">대기상세공지</a>
                    </div>
                    <p class="info">조회수 1 | 작성일 2026-12-24 | 학사지원팀</p>
                  </li>
                </ul></div>
                """,
            )
        if "DUID=960" in url:
            return _http_response(url, "forbidden", status_code=403)
        if "DUID=961" in url or "DUID=962" in url:
            return _http_response(url, "err", status_code=500)
        if "kwlife.kw.ac.kr" in url:
            return _http_response(
                url,
                "<table class='board_table'><tr><td>1</td>"
                "<td><a href='?BoardMode=view&amp;UID=11'>참빛공지</a></td>"
                "<td>2026-12-25</td></tr></table>",
            )
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)
    analyzer = RecordingAnalyzer(ai_enabled=True)
    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
        clock=lambda: current_utc[0],
    )

    # L: E3 소속 학과 게시판(kwlife) 차례에는 aicon을 건너뛰고 kwlife 수집에 성공한다.
    from app.adapters.crawler.url_guard import BOARD_SPECS

    dept_specs = [s for s in BOARD_SPECS if s[4] in {"A", "B", "C"}]
    kwlife_idx = next(i for i, s in enumerate(dept_specs) if s[0] == "kwlife")
    service._round_robin = kwlife_idx

    res = service.sync_once(include_campus_portal=True, max_details=2)
    assert res["source"] == "native"
    assert not any("aicon.kw.ac.kr" in u for u in requested_urls)
    assert notice_repo.get_by_id("dept-kwlife-11") is not None

    # F: max_details=2는 시도 수로 세므로 최대 2건만 시도하고 403은 다음 시도를 늦춘다.
    detail_hits = [u for u in requested_urls if "BoardMode=view&DUID=96" in u]
    assert len(detail_hits) <= 2
    assert not any("DUID=962" in u for u in detail_hits)
    st_960 = notice_repo.get_sync_state("960")
    assert st_960 is not None
    assert st_960.next_attempt_at >= (current_utc[0] + timedelta(hours=23)).isoformat(
        timespec="seconds"
    )

    # J: AI 재분석은 5건 중 최대 3건만 호출된다.
    assert len(analyzer.calls) == 3

    # N: 표 없는 식단 페이지가 와도 이번 주 식단은 그대로 보존된다.
    kept_meals, _, _ = campus_repo.list_meals(now=current_utc[0])
    assert len(kept_meals) == 1 and kept_meals[0].corners[0].items == ("제육볶음",)

    # O: 스케줄러 시작 확인에서 DB 오류가 나도 데몬 스레드가 조용히 죽지 않고 살아남는다.
    boom_calls = [0]

    def flaky_count() -> int:
        boom_calls[0] += 1
        if boom_calls[0] == 1:
            raise sqlite3.OperationalError("database is locked")
        return 1

    monkeypatch.setattr(service, "count_detailed_notices", flaky_count)
    sched = SyncScheduler(service, run_startup_sync=True)
    sched._last_slot = SyncScheduler._decide_slot(datetime.now(ZoneInfo("Asia/Seoul")))[0]
    sched.start()
    try:
        import time

        time.sleep(0.05)
        assert sched._thread is not None and sched._thread.is_alive()
    finally:
        sched.stop()


def test_poster_index_mapping_with_skipped_image_and_topics_tags_persistence(
    tmp_path: Path, monkeypatch
) -> None:
    import sqlite3

    # 22: topics_json 열 마이그레이션 및 옛 이미지 JSON의 is_poster=False 기본값 확인
    legacy_db_path = tmp_path / "legacy.db"
    raw_conn = sqlite3.connect(str(legacy_db_path))
    raw_conn.execute(
        """
        CREATE TABLE notices (
            id TEXT PRIMARY KEY,
            source_board TEXT NOT NULL,
            board_label TEXT NOT NULL,
            department TEXT NOT NULL DEFAULT '',
            college TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            body_text TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL,
            posted_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            purpose TEXT NOT NULL DEFAULT 'academic',
            benefit_text TEXT NOT NULL DEFAULT '',
            apply_method TEXT NOT NULL DEFAULT '',
            apply_url TEXT NOT NULL DEFAULT '',
            eligibility_json TEXT NOT NULL DEFAULT '{}',
            deadlines_json TEXT NOT NULL DEFAULT '[]',
            attachments_json TEXT NOT NULL DEFAULT '[]',
            images_json TEXT NOT NULL DEFAULT '[]',
            merged_sources_json TEXT NOT NULL DEFAULT '[]',
            confidence REAL NOT NULL DEFAULT 0.0,
            is_pinned INTEGER NOT NULL DEFAULT 0,
            is_sample INTEGER NOT NULL DEFAULT 0,
            content_hash TEXT NOT NULL DEFAULT '',
            analysis_source TEXT NOT NULL DEFAULT 'rule',
            fetched_at TEXT NOT NULL DEFAULT '',
            detail_fetched INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    raw_conn.execute(
        """
        INSERT INTO notices (
            id, source_board, board_label, title, source_url, posted_at, updated_at, images_json
        )
        VALUES (
            'old-1', 'kw-notice', '공지', '옛공지', 'https://www.kw.ac.kr/1',
            '2026-12-20', '2026-12-20',
            '[{"id":"img-old","source_url":"https://www.kw.ac.kr/old.png","alt":"","sort_order":0}]'
        )
        """
    )
    raw_conn.commit()
    raw_conn.close()

    legacy_mgr = SqliteManager(legacy_db_path)
    legacy_mgr.initialize()
    legacy_repo = SqliteNoticeRepository(legacy_mgr)
    old_notice = legacy_repo.get_by_id("old-1")
    assert old_notice is not None
    assert old_notice.images[0].is_poster is False
    assert old_notice.topics == ()
    old_summary = old_notice.to_summary_dict(datetime(2026, 12, 26, 12, 0))
    assert old_summary["is_poster"] is False

    # 20 & 22: 첫 번째 이미지가 404로 빠져 분석기에 [2번째, 3번째]만 전달되었을 때
    # poster_index=1이면 원본 공지의 3번째 이미지(index 2)에 is_poster=True가 기록되어야 한다.
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    current_utc = [datetime(2026, 12, 26, 8, 0, tzinfo=UTC)]
    politeness = ServerPolitenessGate(
        db,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="일정")]
    )
    analyzer = RecordingAnalyzer(ai_enabled=True)
    analyzer.result_fn = lambda _call: AnalysisResult(
        purpose=NoticePurpose.EXPERIENCE,
        summary="AI 부트캠프",
        benefit_text="참가비 무료",
        apply_method="폼 신청",
        apply_url="https://www.kw.ac.kr/apply",
        eligibility=EligibilityCriteria(tags=("3학년 진학 예정", "휴학생 제외")),
        deadlines=(DeadlineSpec(label="신청마감", kind=DeadlineKind.APPLY, ends_at="2027-01-22"),),
        confidence=0.95,
        source="anthropic",
        topics=("AI", "부트캠프", "SW사업단"),
        poster_index=1,
    )

    upd_date = ["2026-12-26"]
    body_ver = ["초기 본문"]

    def fake_get(self, url: str):
        if "mode=list" in url:
            return _http_response(
                url,
                f"""
                <div class="board-list-box"><ul><li>
                  <div class="board-text">
                    <a href="?BoardMode=view&amp;DUID=990">AI부트캠프모집</a>
                  </div>
                  <p class="info">
                    조회수 1 | 작성일 2026-12-26 | 수정일 {upd_date[0]} | SW중심대학사업단
                  </p>
                </li></ul></div>
                """,
            )
        if "DUID=990" in url:
            return _http_response(
                url,
                f"<div class='board-view-box'><li class='contents'>{body_ver[0]}"
                "<img src='/uploads/missing0.png' alt='깨진배너' />"
                "<img src='/uploads/table1.png' alt='일정표' />"
                "<img src='/uploads/poster2.png' alt='공식포스터' />"
                "</li></div>",
            )
        if "missing0.png" in url:
            return _http_response(url, b"missing", status_code=404)
        if "table1.png" in url or "poster2.png" in url:
            return _http_response(url, PNG_BYTES, status_code=200)
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)
    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
        clock=lambda: current_utc[0],
    )
    service.sync_once(max_details=2)

    saved = notice_repo.get_by_id("990")
    assert saved is not None
    assert len(saved.images) == 3
    assert [img.is_poster for img in saved.images] == [False, False, True]
    assert saved.topics == ("AI", "부트캠프", "SW사업단")
    assert saved.eligibility.tags == ("3학년 진학 예정", "휴학생 제외")

    now_naive = datetime(2026, 12, 26, 12, 0)
    summary_dict = saved.to_summary_dict(now_naive)
    assert summary_dict["is_poster"] is True
    assert (
        summary_dict["cover_image_url"]
        == f"/api/v1/notices/990/images/{saved.images[2].id}/view?card={CARD_EDITION}"
    )
    detail_dict = saved.to_detail_dict(now_naive)
    assert detail_dict["is_poster"] is True
    assert [img["is_poster"] for img in detail_dict["images"]] == [False, False, True]

    # 수정 후 AI 장애(rule 폴백)가 나도 기존 tags(summary_text 없이 tags만 있는 경우 포함),
    # topics, is_poster가 모두 보존되어야 한다.
    upd_date[0] = "2026-12-27"
    body_ver[0] = "수정된 본문"
    analyzer.result_fn = lambda _call: AnalysisResult(
        purpose=NoticePurpose.LIFE,
        summary="폴백",
        benefit_text="",
        apply_method="",
        apply_url="",
        eligibility=EligibilityCriteria(),
        deadlines=(),
        confidence=0.4,
        source="rule",
        topics=(),
        poster_index=-1,
    )
    now_ts[0] += 90000.0
    current_utc[0] += timedelta(days=1)
    service.sync_once(max_details=2)

    after_fallback = notice_repo.get_by_id("990")
    assert after_fallback is not None
    assert after_fallback.eligibility.tags == ("3학년 진학 예정", "휴학생 제외")
    assert after_fallback.topics == ("AI", "부트캠프", "SW사업단")
    assert [img.is_poster for img in after_fallback.images] == [False, False, True]


def test_r1_1_deadline_extension_applies_on_asset_recovery_and_ignores_unsafe_host_assets(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    current_utc = [datetime(2026, 12, 26, 1, 0, tzinfo=UTC)]
    politeness = ServerPolitenessGate(
        db,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="일정")]
    )

    old_dl = (DeadlineSpec(label="신청마감", kind=DeadlineKind.APPLY, ends_at="2027-01-10"),)
    notice_repo.upsert_many(
        [
            Notice(
                id="1001",
                source_board="kw-notice",
                board_label="광운대 메인 공지",
                department="학생복지팀",
                college="",
                title="장학금 신청 안내",
                summary="초기 요약",
                body_text="2027.01.10 마감",
                source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=1001",
                posted_at="2026-12-20",
                updated_at="2026-12-20",
                purpose=NoticePurpose.MONEY,
                benefit_text="100만원",
                deadlines=old_dl,
                content_hash="old-1001",
                analysis_source="anthropic",
                detail_fetched=True,
            ),
            Notice(
                id="1002",
                source_board="kw-notice",
                board_label="광운대 메인 공지",
                department="학생복지팀",
                college="",
                title="외부이미지 포함 장학",
                summary="초기 요약",
                body_text="2027.01.10 마감",
                source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=1002",
                posted_at="2026-12-20",
                updated_at="2026-12-20",
                purpose=NoticePurpose.MONEY,
                benefit_text="100만원",
                deadlines=old_dl,
                content_hash="old-1002",
                analysis_source="anthropic",
                detail_fetched=True,
            ),
        ]
    )

    poster_ok = [False]
    analyzer = RecordingAnalyzer(ai_enabled=True)
    analyzer.result_fn = lambda _call: AnalysisResult(
        purpose=NoticePurpose.MONEY,
        summary="연장 안내",
        benefit_text="150만원",
        apply_method="온라인",
        apply_url="https://www.kw.ac.kr",
        eligibility=EligibilityCriteria(summary_text="재학생"),
        deadlines=(DeadlineSpec(label="연장마감", kind=DeadlineKind.APPLY, ends_at="2027-01-20"),),
        confidence=0.95,
        source="anthropic",
    )

    def fake_get(self, url: str):
        if "mode=list" in url:
            return _http_response(
                url,
                """
                <div class="board-list-box"><ul>
                  <li>
                    <div class="board-text">
                      <a href="?BoardMode=view&amp;DUID=1001">장학금 신청 안내</a>
                    </div>
                    <p class="info">
                      조회수 1 | 작성일 2026-12-20 | 수정일 2026-12-26 | 학생복지팀
                    </p>
                  </li>
                  <li>
                    <div class="board-text">
                      <a href="?BoardMode=view&amp;DUID=1002">외부이미지 포함 장학</a>
                    </div>
                    <p class="info">
                      조회수 1 | 작성일 2026-12-20 | 수정일 2026-12-26 | 학생복지팀
                    </p>
                  </li>
                </ul></div>
                """,
            )
        if "DUID=1001" in url:
            return _http_response(
                url,
                "<div class='board-view-box'><li class='contents'>2027.01.20까지 연장"
                "<img src='/uploads/ext_poster.png' /></li></div>",
            )
        if "DUID=1002" in url:
            # 1-(나): 허용되지 않은 외부 호스트 이미지와 첨부가 섞여 있는 수정 공지
            return _http_response(
                url,
                "<div class='board-view-box'>"
                "<li class='attachment'><a href='https://evil.example.com/form.pdf'>양식.pdf</a></li>"
                "<li class='contents'>2027.01.20까지 연장"
                "<img src='https://cdn.external.example.com/tracker.png' /></li></div>",
            )
        if "ext_poster.png" in url:
            if not poster_ok[0]:
                return _http_response(url, b"err", status_code=500)
            return _http_response(url, PNG_BYTES, status_code=200)
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)
    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
        clock=lambda: current_utc[0],
    )

    # 1차 수집: 1001은 포스터 500이라 기존 1/10 유지 + 새 해시 저장,
    # 1002는 외부 호스트(unsafe_url)를 실패로 세지 않으므로 즉시 1/20으로 갱신된다.
    service.sync_once(max_details=4)
    n1002 = notice_repo.get_by_id("1002")
    assert n1002 is not None and n1002.deadlines[0].ends_at == "2027-01-20"
    st1002 = notice_repo.get_sync_state("1002")
    assert st1002 is not None and st1002.assets_complete is True

    n1001_mid = notice_repo.get_by_id("1001")
    assert n1001_mid is not None
    assert n1001_mid.content_hash != "old-1001"
    assert n1001_mid.deadlines[0].ends_at == "2027-01-10"

    # 1-(가): 7시간 뒤 포스터가 복구되면 content_changed=False여도 assets_recovered로 갱신
    poster_ok[0] = True
    now_ts[0] += 36000.0
    current_utc[0] += timedelta(hours=7)
    service.sync_once(max_details=4)

    n1001_after = notice_repo.get_by_id("1001")
    assert n1001_after is not None
    assert n1001_after.deadlines[0].ends_at == "2027-01-20"
    assert n1001_after.benefit_text == "150만원"


def test_r1_2_dept_title_edit_persists_needs_reread_across_bump_and_error_with_priority(
    tmp_path: Path, monkeypatch
) -> None:
    import sqlite3

    from app.adapters.crawler.url_guard import BOARD_SPECS
    from app.adapters.db.repositories import NoticeSyncState

    # 옛 notice_sync_state 스키마(needs_reread 없음) 마이그레이션 검증
    mig_path = tmp_path / "old_sync_state.db"
    raw = sqlite3.connect(str(mig_path))
    raw.execute(
        """
        CREATE TABLE notice_sync_state (
            notice_id TEXT PRIMARY KEY,
            attempt_count INTEGER NOT NULL DEFAULT 0,
            next_attempt_at TEXT NOT NULL DEFAULT '',
            last_analyzed_hash TEXT NOT NULL DEFAULT '',
            assets_complete INTEGER NOT NULL DEFAULT 1,
            ai_attempt_hash TEXT NOT NULL DEFAULT '',
            ai_attempts INTEGER NOT NULL DEFAULT 0,
            ai_succeeded INTEGER NOT NULL DEFAULT 0,
            last_ai_attempt_at TEXT NOT NULL DEFAULT '',
            asset_retry_hash TEXT NOT NULL DEFAULT '',
            asset_retries INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    raw.execute("INSERT INTO notice_sync_state (notice_id) VALUES ('legacy-n')")
    raw.commit()
    raw.close()
    mig_mgr = SqliteManager(mig_path)
    mig_mgr.initialize()
    mig_st = SqliteNoticeRepository(mig_mgr).get_sync_state("legacy-n")
    assert mig_st is not None and mig_st.needs_reread is False

    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    now_ts = [1000.0]
    current_utc = [datetime(2026, 12, 26, 2, 0, tzinfo=UTC)]
    politeness = ServerPolitenessGate(
        db,
        time_fn=lambda: now_ts[0],
        sleep_fn=lambda s: now_ts.__setitem__(0, now_ts[0] + s),
    )
    notice_repo = SqliteNoticeRepository(db)
    campus_repo = SqliteCampusInfoRepository(db)
    campus_repo.replace_calendar(
        2026, [AcademicEvent(start="2026-12-01", end="2026-12-01", title="일정")]
    )

    dept_specs = [s for s in BOARD_SPECS if s[4] in {"A", "B", "C"}]
    sw_idx, sw_spec = next((i, s) for i, s in enumerate(dept_specs) if s[0] == "chemng")
    _, sw_label, sw_host, sw_path, _, _ = sw_spec
    sw_detail_url = f"https://{sw_host}{sw_path}?admin_mode=read&no=50"

    # 이미 상세 수집된 오래된 학과 공지 (2026-12-10 작성, 마감 1/10) + 더 최근의 미완 자산 공지
    notice_repo.upsert_many(
        [
            Notice(
                id="dept-chemng-50",
                source_board="dept-chemng",
                board_label=sw_label,
                department=sw_label,
                college="공과대학",
                title="학부연구생 모집 (~1/10)",
                summary="연구생 모집",
                body_text="신청 마감 2027-01-10",
                source_url=sw_detail_url,
                posted_at="2026-12-10",
                updated_at="2026-12-10",
                purpose=NoticePurpose.EXPERIENCE,
                deadlines=(
                    DeadlineSpec(label="신청마감", kind=DeadlineKind.APPLY, ends_at="2027-01-10"),
                ),
                content_hash="hash-sw-old",
                analysis_source="anthropic",
                detail_fetched=True,
            ),
            Notice(
                id="inc-recent",
                source_board="kw-notice",
                board_label="광운대 메인 공지",
                department="학사지원팀",
                college="",
                title="최근 미완자산 공지",
                summary="요약",
                body_text="본문",
                source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=8888",
                posted_at="2026-12-25",
                updated_at="2026-12-25",
                purpose=NoticePurpose.ACADEMIC,
                content_hash="hash-inc",
                analysis_source="anthropic",
                detail_fetched=True,
            ),
        ]
    )
    notice_repo.save_sync_state(
        NoticeSyncState(
            notice_id="inc-recent",
            assets_complete=False,
            asset_retries=1,
            last_analyzed_hash="hash-inc",
        )
    )

    sw_detail_ok = [False]
    new_on_main = [True]
    detail_order: list[str] = []

    analyzer = RecordingAnalyzer(ai_enabled=True)
    analyzer.result_fn = lambda call: AnalysisResult(
        purpose=NoticePurpose.EXPERIENCE,
        summary="연장됨" if "연장" in str(call["title"]) else "신규",
        benefit_text="",
        apply_method="메일",
        apply_url="",
        eligibility=EligibilityCriteria(),
        deadlines=(
            DeadlineSpec(
                label="신청마감",
                kind=DeadlineKind.APPLY,
                ends_at="2027-01-20" if "연장" in str(call["title"]) else "2027-01-15",
            ),
        ),
        confidence=0.9,
        source="anthropic",
    )

    def fake_get(self, url: str):
        if "notice.jsp" in url and "mode=list" in url:
            if new_on_main[0]:
                return _http_response(
                    url,
                    """
                    <div class="board-list-box"><ul><li>
                      <div class="board-text">
                        <a href="?BoardMode=view&amp;DUID=9991">신규공지</a>
                      </div>
                      <p class="info">조회수 1 | 작성일 2026-12-26 | 학사지원팀</p>
                    </li></ul></div>
                    """,
                )
            return _http_response(url, "<div class='board-list-box'><ul></ul></div>")
        if sw_host in url and "admin_mode=read" not in url:
            return _http_response(
                url,
                """
                <table class="board_list"><tbody><tr>
                  <td><a href="?admin_mode=read&amp;no=50">학부연구생 모집 연장(~1/20)</a></td>
                  <td>2026-12-10</td>
                </tr></tbody></table>
                """,
            )
        if "DUID=9991" in url:
            detail_order.append("9991")
            return _http_response(
                url, "<div class='board-view-box'><li class='contents'>신규 본문</li></div>"
            )
        if "admin_mode=read&no=50" in url:
            detail_order.append("dept-chemng-50")
            if not sw_detail_ok[0]:
                return _http_response(url, "server error", status_code=500)
            return _http_response(
                url, "<td class='view_td'>신청 마감 2027-01-20까지 연장합니다.</td>"
            )
        if "DUID=8888" in url:
            detail_order.append("inc-recent")
            return _http_response(
                url, "<div class='board-view-box'><li class='contents'>본문</li></div>"
            )
        return _http_response(url, "<ul></ul>")

    _mock_http_get(monkeypatch, fake_get)
    service = CampusSyncService(
        config=cfg,
        notice_repo=notice_repo,
        campus_repo=campus_repo,
        url_guard=AllowlistedUrlGuard(),
        politeness=politeness,
        analyzer=analyzer,
        reader=DocumentReader(),
        image_cache=SafeImageCache(cfg.image_cache_dir),
        clock=lambda: current_utc[0],
    )
    service._round_robin = sw_idx

    # 1회차: 새 공지(9991)가 있어도 바뀐 공지를 먼저 읽는다. 상세가 500이면 표시가 남는다.
    service.sync_once(max_details=1)
    assert detail_order == ["dept-chemng-50"]
    sw_saved = notice_repo.get_by_id("dept-chemng-50")
    assert sw_saved is not None and sw_saved.title == "학부연구생 모집 연장(~1/20)"
    st_after_err = notice_repo.get_sync_state("dept-chemng-50")
    assert st_after_err is not None and st_after_err.needs_reread is True

    # 2회차: 쉬는 동안에는 새 공지를 읽고, 제목이 같아도 표시는 그대로다.
    detail_order.clear()
    now_ts[0] += 120.0
    current_utc[0] += timedelta(minutes=20)
    service.sync_once(max_details=1)
    assert detail_order == ["9991"]
    st_waiting = notice_repo.get_sync_state("dept-chemng-50")
    assert st_waiting is not None and st_waiting.needs_reread is True
    new_on_main[0] = False

    # 3회차: 백오프 경과 후 상세가 200으로 응답하면 연장 마감(1/20) 반영 후 needs_reread가 해제된다.
    sw_detail_ok[0] = True
    detail_order.clear()
    now_ts[0] += 12000.0
    current_utc[0] += timedelta(hours=3)
    service.sync_once(max_details=1)
    assert detail_order == ["dept-chemng-50"]
    sw_final = notice_repo.get_by_id("dept-chemng-50")
    assert sw_final is not None and sw_final.deadlines[0].ends_at == "2027-01-20"
    st_final = notice_repo.get_sync_state("dept-chemng-50")
    assert st_final is not None and st_final.needs_reread is False


def test_r1_3_image_proxy_semaphore_per_server_interval_coalescing_and_8s_timeout_404(
    tmp_path: Path, monkeypatch
) -> None:
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    from fastapi.testclient import TestClient

    from app.adapters.crawler.asset_reader import UnreadableAssetError
    from app.api.app_factory import create_app
    from app.domain.notice import NoticeImage
    from app.services._sync_support import PROCESS_IMAGE_PROXY_THROTTLE, ImageProxyThrottle

    # 프로세스 전역 기본값 검증: 동시 2, 서버별 1초, 최대 대기 8초
    assert PROCESS_IMAGE_PROXY_THROTTLE.max_concurrency == 2
    assert PROCESS_IMAGE_PROXY_THROTTLE.min_interval_s == 1.0
    assert PROCESS_IMAGE_PROXY_THROTTLE.max_wait_s == 8.0

    cfg = _make_config(tmp_path)
    db = SqliteManager(cfg.db_path)
    db.initialize()
    # 스레드마다 제 시계를 준다. 실제로 자지 않고, 잔 만큼 그 스레드의 시계만 돌린다
    own = threading.local()

    def now() -> float:
        return getattr(own, "at", 0.0)

    def nap(seconds: float) -> None:
        own.at = now() + seconds

    def _throttle(max_wait_s: float) -> ImageProxyThrottle:
        return ImageProxyThrottle(
            max_concurrency=2,
            min_interval_s=1.0,
            max_wait_s=max_wait_s,
            monotonic_fn=now,
            sleep_fn=nap,
        )

    throttle = _throttle(8.0)

    active_lock = threading.Lock()
    active_count = [0]
    peak_active = [0]
    hits_by_url: dict[str, int] = {}
    www_timestamps: list[float] = []

    def fake_send(self, request: httpx.Request, **kwargs) -> httpx.Response:
        url = str(request.url)
        with active_lock:
            active_count[0] += 1
            if active_count[0] > peak_active[0]:
                peak_active[0] = active_count[0]
            hits_by_url[url] = hits_by_url.get(url, 0) + 1
            if "www.kw.ac.kr" in url:
                www_timestamps.append(now())
        try:
            time.sleep(0.08)
            return _http_response(url, PNG_BYTES, content_type="image/png")
        finally:
            with active_lock:
                active_count[0] -= 1

    monkeypatch.setattr(httpx.Client, "send", fake_send)

    def _make_svc(cache_sub: str, th: ImageProxyThrottle) -> CampusSyncService:
        return CampusSyncService(
            config=cfg,
            notice_repo=SqliteNoticeRepository(db),
            campus_repo=SqliteCampusInfoRepository(db),
            url_guard=AllowlistedUrlGuard(),
            politeness=ServerPolitenessGate(db),
            analyzer=RecordingAnalyzer(),
            reader=DocumentReader(),
            image_cache=SafeImageCache(tmp_path / cache_sub),
            image_throttle=th,
        )

    svc1 = _make_svc("c1", throttle)
    svc2 = _make_svc("c2", throttle)

    # (a) 동일 URL 동시 요청 12건 -> 학교 서버 요청 1건으로 병합
    same_url = "https://aicon.kw.ac.kr/uploads/same_poster.png"
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda _: svc1.fetch_and_cache_image(same_url), range(12)))
    assert all(r == (PNG_BYTES, "image/png") for r in results)
    assert hits_by_url[same_url] == 1

    # (b) 서로 다른 서버 6개 URL 동시 요청(서비스 인스턴스 2개 공유) -> 동시 실행 최대 2건 이하
    multi_urls = [
        "https://www.kw.ac.kr/uploads/m1.png",
        "https://aicon.kw.ac.kr/uploads/m2.png",
        "https://ee.kw.ac.kr/uploads/m3.png",
        "https://biz.kw.ac.kr/uploads/m4.png",
        "https://chemng.kw.ac.kr/uploads/m5.png",
        "https://chem.kw.ac.kr/uploads/m6.png",
    ]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [
            pool.submit((svc1 if idx % 2 == 0 else svc2).fetch_and_cache_image, u)
            for idx, u in enumerate(multi_urls)
        ]
        for f in futs:
            assert f.result() == (PNG_BYTES, "image/png")
    assert peak_active[0] <= 2

    # (c) 동일 서버(www) 연속/동시 이미지 3건 -> 요청 시작 간격 최소 1초 유지
    www_timestamps.clear()
    www_urls = [
        "https://www.kw.ac.kr/uploads/int1.png",
        "https://www.kw.ac.kr/uploads/int2.png",
        "https://www.kw.ac.kr/uploads/int3.png",
    ]
    throttle.reset()
    with ThreadPoolExecutor(max_workers=3) as pool:
        for res in pool.map(svc1.fetch_and_cache_image, www_urls):
            assert res == (PNG_BYTES, "image/png")
    assert len(www_timestamps) == 3
    www_timestamps.sort()
    assert (www_timestamps[1] - www_timestamps[0]) >= 0.95
    assert (www_timestamps[2] - www_timestamps[1]) >= 0.95

    # (d) 대기 초과 시 503이 아니라 기존 실패와 동일한 UnreadableAssetError(HTTP 404)를 준다.
    short_throttle = _throttle(0.25)
    app = create_app(cfg)
    app.state.container.sync_service._image_throttle = short_throttle
    app.state.container.notice_repo.upsert_many(
        [
            Notice(
                id="img-n",
                source_board="kw-notice",
                board_label="공지",
                department="학생복지팀",
                college="",
                title="포스터 다수 공지",
                summary="",
                body_text="본문",
                source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=777",
                posted_at="2026-12-26",
                updated_at="2026-12-26",
                purpose=NoticePurpose.EXPERIENCE,
                images=(
                    NoticeImage(id="i1", source_url="https://www.kw.ac.kr/uploads/t1.png"),
                    NoticeImage(id="i2", source_url="https://www.kw.ac.kr/uploads/t2.png"),
                ),
                detail_fetched=True,
            )
        ]
    )
    with TestClient(app) as tc:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(tc.get, "/api/v1/notices/img-n/images/i1/view")
            time.sleep(0.02)
            f2 = pool.submit(tc.get, "/api/v1/notices/img-n/images/i2/view")
            codes = sorted([f1.result().status_code, f2.result().status_code])
    assert codes == [200, 404]

    # 대기 시간 초과는 1시간 부정 캐시에 넣지 않으므로 간격 경과 후 재요청하면 정상 수신된다.
    short_throttle.reset()
    try:
        data, mime = app.state.container.sync_service.fetch_and_cache_image(
            "https://www.kw.ac.kr/uploads/t2.png"
        )
    except UnreadableAssetError as exc:
        raise AssertionError("queue timeout must not poison negative cache") from exc
    assert mime == "image/png" and data == PNG_BYTES


@pytest.mark.parametrize(("where", "reads"), [("prod", True), ("preview", False), ("smoke", False)])
def test_only_production_reads_the_school(
    monkeypatch: pytest.MonkeyPatch, where: str, reads: bool
) -> None:
    """미리보기까지 읽으면 학교 서버에 묻는 횟수가 두 배가 되고, 중계도 거치지 않는다."""
    for name in ("SYNC_ENABLED", "TESTING"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOMELAB_ENV", where)
    monkeypatch.setenv("DATA_DIR", "/nonexistent")
    assert AppConfig.from_env().sync_enabled is reads


@pytest.mark.parametrize(
    ("reason", "is_error"), [("interval", False), ("daily_cap", False), ("http_500", True)]
)
def test_a_board_we_did_not_ask_is_not_unread(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, reason: str, is_error: bool
) -> None:
    """하루 횟수를 다 쓴 밤마다 본부 게시판을 못 읽었다고 적혔다."""
    sync = client.app.state.container.sync_service  # type: ignore[attr-defined]
    monkeypatch.setattr(
        sync, "_stream_get", lambda *a, **k: StreamFetchResult("politeness", reason=reason)
    )
    result = sync.sync_once(include_campus_portal=False, max_details=0)
    assert ("kw-notice" in result["board_errors"]) is is_error
