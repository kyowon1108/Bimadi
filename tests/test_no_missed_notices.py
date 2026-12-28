"""학교가 글을 고치거나 지우거나 다시 올렸을 때, 서버나 AI가 며칠 멈췄을 때를 흉내 낸다."""

from __future__ import annotations

import threading
import unicodedata
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from app.adapters.crawler.board_parsers import RawNoticeListItem
from app.adapters.documents import Reading, ReadState
from app.config import AppConfig
from app.container import AppContainer
from app.domain.campus import AcademicEvent
from app.domain.notice import (
    DeadlineKind,
    DeadlineSpec,
    EligibilityCriteria,
    Notice,
    NoticePurpose,
    posted_day,
)
from app.domain.ranking import NoticeRanker
from app.domain.student import PickedDeadline, StudentProfile
from app.ports.gateways import AnalysisResult
from app.services import _sync_support, sync_service
from app.services._sync_support import StreamFetchResult
from app.services.past_backfill import BOARDS
from app.services.search_service import CampusSearch
from tests.support.notices import make_notice

LIST = (
    "https://www.kw.ac.kr/ko/life/notice.jsp?srCategoryId=&mode=list&searchKey=1&searchVal=&tpage=1"
)
VIEW = "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID="
MISSING = "<html><body><h1>HTTP 404</h1><p>요청하신 페이지가 존재하지 않습니다.</p></body></html>"
SINCE = "2026-11-01"


class School:
    """학교 서버와 시계, AI를 함께 흉내 낸다."""

    def __init__(self, config: AppConfig, monkeypatch: pytest.MonkeyPatch) -> None:
        self.time = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)  # 월요일 오전 10시
        self.pages: dict[str, str | int] = {}
        self.asked: list[tuple[float, str, str]] = []
        self.ai_up = True
        self.ai_calls = 0
        self.found: tuple[DeadlineSpec, ...] = ()
        self.ai_enabled, self.backfilling, self.has_budget = True, False, True
        self.app = AppContainer(config)
        self.sync = self.app.sync_service
        self.sync._clock = lambda: self.time
        self.sync._analyzer = self
        gate = self.app.politeness
        gate._time_fn, gate._sleep_fn = lambda: self.time.timestamp(), self.wait
        monkeypatch.setattr(sync_service, "stream_validated_url", self.fetch)
        monkeypatch.setattr(sync_service.time, "time", lambda: self.time.timestamp())
        self.app.campus_repo.replace_calendar(
            2026, [AcademicEvent("2026-12-01", "2026-12-01", "일정")]
        )

    def wait(self, seconds: float) -> None:
        self.time += timedelta(seconds=seconds)

    def analyze(self, **asked: object) -> AnalysisResult:
        self.ai_calls += 1
        if not self.ai_up:
            return sync_service.RuleBasedNoticeAnalyzer().analyze(**asked)
        return AnalysisResult(
            purpose=NoticePurpose.MONEY,
            summary="요약",
            benefit_text="",
            apply_method="",
            apply_url="",
            eligibility=EligibilityCriteria(),
            deadlines=self.found,
            confidence=0.8,
            source="anthropic",
        )

    def fetch(self, *, url, guard, politeness, asset=False, detail=False, **kw):
        url = guard.validate(url, asset=asset)
        server = guard.server_group(url)
        ok, why = _sync_support.acquire_politeness_slot(
            politeness,
            server,
            asset=asset,
            detail=detail,
            bypass_interval=kw.get("bypass_interval", False),
            wait_budget_s=kw.get("wait_budget_s", 4.0),
        )
        if not ok:
            return StreamFetchResult("politeness", reason=why)
        self.asked.append((self.time.timestamp(), server, url))
        page = self.pages.get(url, 404)
        if isinstance(page, int):
            return StreamFetchResult("broken", reason=f"http_{page}")
        politeness.record_success(server)
        return StreamFetchResult("ok", content=page.encode(), content_type="text/html")

    def post(self, uid: str, title: str, body: str, *, updated: str = "2026-12-28") -> None:
        self.pages[LIST] = f"""<div class="board-list-box"><ul><li><div class="board-text">
            <a href="?BoardMode=view&DUID={uid}">{title}</a></div>
            <p class="info">조회 1 | 작성일 2026-12-28 | 수정일 {updated} | 학생지원팀</p>
            </li></ul></div>"""
        self.write(uid, body)

    def write(self, uid: str, body: str) -> None:
        self.pages[VIEW + uid] = (
            f'<div class="board-view-box"><ul><li class="contents"><p>{body}</p></li></ul></div>'
        )

    def add(self, uid: str, title: str, body: str = "신청은 1월 20일까지") -> None:
        """목록 첫 쪽에서는 밀려난 글."""
        self.write(uid, body)
        item = replace(_listed(title), notice_id=uid, source_board="kw-notice")
        self.sync.save_listed([replace(item, source_url=VIEW + uid)])

    def run(
        self,
        hours: float,
        *,
        every: float = 0.5,
        until: Callable[[], bool] = lambda: False,
    ) -> None:
        end = self.time + timedelta(hours=hours)
        while self.time < end and not until():
            self.sync.sync_once(max_details=3, one_per_server=True)
            for _ in range(2):  # 본문만 다시 보는 차례와 번갈아 온다
                self.wait(31)
                self.sync.read_waiting(since=SINCE)
            self.wait(every * 3600)

    def notice(self, uid: str) -> Notice:
        found = self.app.notice_repo.get_by_id(uid)
        assert found is not None
        return found

    def ends(self, uid: str) -> list[str]:
        return [d.ends_at for d in self.notice(uid).deadlines]


@pytest.fixture
def school(config: AppConfig, monkeypatch: pytest.MonkeyPatch) -> School:
    return School(config, monkeypatch)


def _until(day: str, kind: DeadlineKind = DeadlineKind.APPLY) -> DeadlineSpec:
    return DeadlineSpec(label="신청", kind=kind, ends_at=day, evidence_quote="신청기간")


def _notice(
    uid: str,
    posted: str,
    *deadlines: DeadlineSpec,
    title: str = "졸업작품전 설명회 참가 안내",
    **more: object,
) -> Notice:
    usual = {
        "board_label": "공지",
        "body_text": "본문",
        "source_url": VIEW + uid,
        "posted_at": posted,
        "purpose": NoticePurpose.EXPERIENCE,
        "analysis_source": "anthropic",
    }
    return make_notice(uid, title, *deadlines, **(usual | more))


def test_an_extension_written_only_in_the_body_is_found_within_a_day(school: School) -> None:
    school.found = (_until("2026-12-30"),)
    school.post("90001", "장학생 모집 안내", "신청기간 2026. 12. 28. ~ 2026. 12. 30.")
    school.run(4)
    assert school.ends("90001") == ["2026-12-30"]
    calls = school.ai_calls
    school.run(20)
    assert school.ai_calls == calls  # 바뀌지 않았으면 AI를 부르지 않는다
    school.found = (_until("2027-01-10"),)
    school.write("90001", "신청기간 2026. 12. 28. ~ 2027. 1. 10. (연장)")
    school.run(26)
    assert school.ends("90001") == ["2027-01-10"]


def test_a_deadline_the_school_erased_disappears(school: School) -> None:
    school.found = (_until("2027-01-05"),)
    school.post("90001", "장학생 모집 안내", "신청은 1월 5일까지")
    school.run(4)
    school.found = ()
    school.post("90001", "장학생 모집 안내", "신청은 1월 5일까지. 문의 변경", updated="2026-12-29")
    school.run(4)
    assert school.ends("90001") == ["2027-01-05"]  # AI가 빠뜨렸을 뿐 원문에는 있다
    school.post("90001", "장학생 모집 안내", "접수를 받지 않습니다", updated="2026-12-30")
    school.run(4)
    assert school.ends("90001") == []


def test_a_notice_the_school_deleted_is_taken_down_and_can_come_back(school: School) -> None:
    school.found = (_until("2027-01-20"),)
    school.post("90001", "장학생 모집 안내", "신청은 1월 20일까지")
    school.add("90002", "다른 장학생 모집")  # 이 글은 계속 열려 서버가 멀쩡한 것을 안다
    school.run(4)
    listed, school.pages[LIST] = school.pages[LIST], "<ul></ul>"
    school.pages[VIEW + "90001"] = MISSING
    school.run(30)
    assert not school.notice("90001").is_ad  # 하루 안 보인다고 내리지 않는다
    school.add("90003", "또 다른 장학생 모집")
    school.run(24 * 8, every=3, until=lambda: school.notice("90001").is_ad)
    assert school.notice("90001").is_ad
    school.pages[LIST] = listed
    school.write("90001", "신청은 1월 20일까지")
    school.run(4)
    assert school.ends("90001") == ["2027-01-20"]


def test_nothing_is_taken_down_while_the_whole_server_answers_404(school: School) -> None:
    school.found = (_until("2027-01-20"),)
    for uid in ("90002", "90003"):
        school.add(uid, f"장학생 모집 {uid}")
    school.run(6)
    pages = dict(school.pages)
    school.pages = dict.fromkeys(pages, 404)
    school.run(24 * 5, every=3)
    school.pages = pages
    assert [school.ends(uid) for uid in ("90002", "90003")] == [["2027-01-20"]] * 2


def test_an_outage_right_after_a_good_answer_takes_nothing_down(school: School) -> None:
    school.found = (_until("2027-01-20"),)
    uids = [str(90002 + n) for n in range(6)]
    for uid in uids:
        school.add(uid, f"장학생 모집 {uid}")
    school.run(23)
    pages, school.pages = dict(school.pages), {}
    school.run(48, every=1)
    school.pages = pages
    assert not any(school.notice(uid).is_ad for uid in uids)


def test_a_hidden_notice_returns_when_its_page_opens_again(school: School) -> None:
    school.found = (_until("2027-01-20"),)
    school.add("90001", "장학생 모집 안내")
    school.run(4)
    state = school.sync._get_sync_state("90001")
    state.last_error, state.attempt_count = "gone", 3
    school.sync._save_sync_state(state, school.time.isoformat(timespec="seconds"))
    hidden = school.sync._make_spam_notice(school.notice("90001"))
    school.app.notice_repo.upsert_many([hidden])
    page, school.pages[VIEW + "90001"] = school.pages[VIEW + "90001"], 503
    school.run(30, every=3)
    assert school.notice("90001").is_ad
    school.pages[VIEW + "90001"] = page
    school.run(24 * 3, every=3, until=lambda: not school.notice("90001").is_ad)
    school.run(4)
    assert school.ends("90001") == ["2027-01-20"]


def _with_files(body: str, files: int) -> str:
    links = "".join(f'<li><a href="/files/{n}.pdf">서식{n}.pdf</a></li>' for n in range(files))
    return (
        f'<div class="board-view-box"><ul><li class="contents"><p>{body}</p></li>'
        f'<li class="attachment"><ul>{links}</ul></li></ul></div>'
    )


def test_an_erased_deadline_goes_even_when_the_ai_failed_that_day(school: School) -> None:
    school.found = (_until("2027-01-05"),)
    school.post("90001", "장학생 모집 안내", "신청은 1월 5일까지")
    school.run(4)
    school.found, school.ai_up = (), False
    school.post("90001", "장학생 모집 안내", "접수를 받지 않습니다", updated="2026-12-29")
    school.run(4)
    school.ai_up = True
    school.run(30, every=2)
    assert school.ends("90001") == []


def test_what_an_unread_attachment_said_is_added_to_new_dates(school: School) -> None:
    school.found = (_until("2027-01-20"),)
    school.post("90001", "장학생 모집 안내", "자세한 내용은 첨부를 보세요")
    school.run(4)
    school.found = (_until("2027-01-30", DeadlineKind.RESULT),)
    school.pages[VIEW + "90001"] = _with_files("첨부를 보세요. 발표는 1월 30일", 3)
    school.run(30)
    assert sorted(school.ends("90001")) == ["2027-01-20", "2027-01-30"]
    # 본문에 적혀 있던 날짜가 빠졌으면, 못 읽은 첨부가 있어도 학교가 지운 것이다
    school.found = (_until("2027-02-10"),)
    school.pages[VIEW + "90001"] = _with_files("첨부를 보세요. 신청은 2월 10일까지", 3)
    school.run(30)
    assert sorted(school.ends("90001")) == ["2027-01-20", "2027-02-10"]


def test_a_day_moved_into_the_first_readable_attachment_is_noticed(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    """처음에는 글자를 꺼낼 수 없는 첨부뿐이었다. 그것도 끝까지 본 것이다."""
    changes = school.app.deadline_changes
    monkeypatch.setattr(changes, "_now", lambda: school.time.astimezone(sync_service.KST))
    school.found = (replace(_until("2027-01-20"), evidence_quote="신청은 1월 20일까지"),)
    school.post("90001", "장학생 모집 안내", "")
    zipped = _with_files("신청은 1월 20일까지", 1).replace(".pdf", ".doc")
    school.pages[VIEW + "90001"] = zipped
    school.run(4)
    changes.step()
    school.found = (replace(_until("2027-01-07"), evidence_quote="신청은 1월 7일까지"),)
    school.pages[VIEW + "90001"] = _with_files("첨부 참고", 1)
    school.pages["https://www.kw.ac.kr/files/0.pdf"] = "글"
    seen = Reading(ReadState.READ, "신청은 1월 7일까지")
    monkeypatch.setattr(school.sync._desk._reader, "read", lambda *_: seen)
    school.run(30)
    assert school.ends("90001") == ["2027-01-07"]
    changes.step()
    assert changes.has_moved("90001")


def test_a_deadline_inside_an_unread_attachment_is_kept(school: School) -> None:
    school.found = (_until("2027-01-20"),)
    school.post("90001", "장학생 모집 안내", "자세한 내용은 첨부를 보세요")
    school.run(4)
    school.found = ()
    school.pages[VIEW + "90001"] = _with_files("첨부를 보세요. 서식 추가", 3)
    school.run(30)
    assert len(school.notice("90001").attachments) == 3
    assert school.ends("90001") == ["2027-01-20"]


def test_looking_again_stays_inside_the_daily_limit(school: School) -> None:
    school.found = (_until("2027-01-20"),)
    for n in range(40):
        school.add(str(91000 + n), f"장학생 모집 {n}번")

    def read_only(hours: int) -> None:
        for _ in range(hours * 12):
            school.wait(300)
            school.sync.read_waiting(since=SINCE)

    read_only(8)
    assert school.notice("91039").analysis_source == "anthropic"
    school.asked.clear()
    read_only(40)
    pages = [url for _, server, url in school.asked if server == "www" and "view" in url]
    assert 20 <= len(pages) <= 20 * 2  # 하루 한도 72회의 28%씩, 이틀에 걸친다


def test_notices_are_read_after_the_school_server_was_down_for_days(school: School) -> None:
    school.found = (_until("2027-01-20"),)
    school.post("90001", "장학생 모집 안내", "신청은 1월 20일까지")
    school.pages[VIEW + "90001"] = 503
    school.run(24 * 4, every=3)
    assert school.notice("90001").analysis_source == "pending"
    school.write("90001", "신청은 1월 20일까지")
    school.run(26, every=3)
    assert school.ends("90001") == ["2027-01-20"]


def test_notices_are_read_after_the_ai_was_down_for_a_week(school: School) -> None:
    school.found = (_until("2027-01-20"),)
    school.ai_up = False
    school.post("90001", "장학생 모집 안내", "신청은 1월 20일까지")
    school.run(24 * 7, every=5)
    assert school.notice("90001").analysis_source == "rule"
    school.ai_up = True
    school.run(24 * 8, every=5, until=lambda: school.notice("90001").analysis_source == "anthropic")
    assert school.notice("90001").analysis_source == "anthropic"


def test_one_server_is_asked_for_pages_at_most_every_thirty_seconds(school: School) -> None:
    school.post("90001", "장학생 모집 안내", "본문")
    school.sync.sync_once(include_campus_portal=True, max_details=3, one_per_server=True)
    times = [t for t, server, _ in school.asked if server == "www"]
    assert len(times) >= 4
    assert min(b - a for a, b in zip(times, times[1:], strict=False)) >= 30


def _listed(title: str, board: str = "kw-job") -> RawNoticeListItem:
    return RawNoticeListItem(
        notice_id="kw-job-1",
        source_board=board,
        board_label="취업",
        department="취업지원팀",
        college="",
        title=title,
        source_url=VIEW + "1",
        posted_at="2026-12-28",
        updated_at="2026-12-28",
    )


def test_a_new_title_on_a_quiet_board_is_noticed(school: School) -> None:
    school.write("1", "신청은 1월 20일까지")
    assert school.sync.save_listed([_listed("추천채용 안내 (~12/30)")], fresh=True) == 1
    school.sync.read_waiting(since=SINCE)
    assert school.sync.save_listed([_listed("[마감연장] 추천채용 안내 (~1/10)")]) == 0
    assert "연장" not in school.notice("kw-job-1").title  # 묵은 목록은 믿지 않는다
    school.sync.save_listed([_listed("[마감연장] 추천채용 안내 (~1/10)")], fresh=True)
    assert "연장" in school.notice("kw-job-1").title
    assert school.sync._get_sync_state("kw-job-1").needs_reread


def _dept(title: str, day: str = "2026-12-28", board: str = "dept-biz") -> RawNoticeListItem:
    host = "aicon" if board == "aicon" else board.removeprefix("dept-")
    page = "administration/notice.php?admin_mode=read&no=" if host == "aicon" else VIEW_OF_DEPT
    return replace(
        _listed(title, board),
        notice_id=f"{board}-7",
        source_url=f"https://{host}.kw.ac.kr/{page}7",
        posted_at=day,
        updated_at=day,
    )


VIEW_OF_DEPT = "community/notice.php?BoardMode=view&UID="


def _keep_read(school: School, item: RawNoticeListItem) -> None:
    """이미 읽은 글로 둔다."""
    school.sync.save_listed([item], fresh=True)
    read = replace(school.notice(item.notice_id), detail_fetched=True, analysis_source="anthropic")
    school.app.notice_repo.upsert_many([read])


@pytest.mark.parametrize("board", ["dept-biz", "dept-grad", "aicon"])
@pytest.mark.parametrize(
    ("title", "day"),
    [
        ("[마감 연장] 장학생 모집 안내(~12/30)", "2026-12-28"),
        ("장학생 모집 안내(~1/10)", "2026-12-28"),
        ("장학생 모집 안내(~12/30)", "2026-12-29"),
    ],
)
def test_a_department_post_edited_in_the_list_is_read_again(
    school: School, board: str, title: str, day: str
) -> None:
    _keep_read(school, _dept("장학생 모집 안내(~12/30)", board=board))
    school.sync.save_listed([_dept(title, day, board)], fresh=True)
    state = school.sync._get_sync_state(f"{board}-7")
    assert state.needs_reread and not state.reread_can_wait
    kept = school.notice(f"{board}-7")
    assert (kept.title, kept.updated_at) == (title, day)
    # 다음에 같은 목록을 보면 다시 세우지 않는다
    state.needs_reread = False
    school.sync._save_sync_state(state, school.time.isoformat(timespec="seconds"))
    school.sync.save_listed([_dept(title, day, board)], fresh=True)
    assert not school.sync._get_sync_state(f"{board}-7").needs_reread


@pytest.mark.parametrize(
    "shown",
    [
        "장학생 모집 안내(~12/30) NEW",
        "장학생 모집 안내(~12/30)New",
        "[New] 장학생 모집 안내(~12/30)",
        "장학생 모집 안내(~12/30) 신규게시글",
        "장학생 모집 안내(~12/30) 첨부파일",
        "장학생 모집 안내(~12/30) 조회 1,234",
        "[조회수: 12] 장학생 모집 안내(~12/30)",
        "장학생  모집안내 (~12/30)",
        "장학생\u200b 모집 안내（～12/30）",
        unicodedata.normalize("NFD", "장학생 모집 안내(~12/30)"),
    ],
)
def test_what_only_the_list_changed_is_not_an_edit(school: School, shown: str) -> None:
    _keep_read(school, _dept("장학생 모집 안내(~12/30)"))
    school.sync.save_listed([_dept(shown)], fresh=True)
    assert not school.sync._get_sync_state("dept-biz-7").needs_reread
    assert school.notice("dept-biz-7").title == "장학생 모집 안내(~12/30)"


def test_a_list_without_dates_says_nothing_about_the_day(school: School) -> None:
    _keep_read(school, _dept("장학생 모집 안내"))
    school.sync.save_listed([_dept("장학생 모집 안내", "")], fresh=True)
    assert not school.sync._get_sync_state("dept-biz-7").needs_reread
    assert school.notice("dept-biz-7").posted_at == "2026-12-28"


@pytest.mark.parametrize(
    "row",
    [
        "소프트웨어학부 {title} 2026.12.28",
        "2026.12.28 소프트웨어학부 {title}",
        "소프트웨어학부 2026.12.28 {title}",
    ],
)
@pytest.mark.parametrize(
    "title",
    ["졸업작품 안내", "졸업작품 안내 - 2027. 1. 5(화) 새빛관", "- 졸업작품 안내(~2027.1.5)"],
)
def test_the_ai_college_front_page_and_its_board_do_not_take_turns(
    school: School, row: str, title: str
) -> None:
    """첫 화면은 학부 이름, 제목, 올린 날이 한 줄로 온다. 게시판과 모양만 다르다."""
    _keep_read(school, _dept(title, board="aicon"))
    link = "https://aicon.kw.ac.kr/main/main.php"
    href = "../administration/notice.php?admin_mode=read&amp;no=7"

    def show(shown: str) -> bool:
        line = row.format(title=shown)
        school.pages[link] = f'<ul><li><a href="{href}">{line}</a></li></ul>'
        school.sync._aicon_at, school.sync._round_robin = 0.0, 0
        school.sync.sync_once(max_details=0, lists_watched=True)
        return school.sync._get_sync_state("aicon-7").needs_reread

    for _ in range(2):
        assert not show(title)
        school.sync.save_listed([_dept(title, board="aicon")], fresh=True)
        assert not school.sync._get_sync_state("aicon-7").needs_reread
        school.wait(3600)
    kept = school.notice("aicon-7")
    assert (kept.title, kept.posted_at) == (title, "2026-12-28")
    assert show(f"[마감 연장] {title}")


def test_a_link_only_notice_takes_its_deadline_from_the_new_title(school: School) -> None:
    item = replace(
        _listed("동계 현장실습 신청 안내(~12/30)", "internship"), notice_id="internship-1"
    )
    school.sync.save_listed([item], fresh=True)
    assert school.ends("internship-1") == ["2026-12-30"]
    school.sync.save_listed([replace(item, title="[연장] 현장실습 신청(~1/10)")], fresh=True)
    assert school.ends("internship-1") == ["2027-01-10"]
    school.sync.save_listed([replace(item, title="현장실습 신청 마감되었습니다")], fresh=True)
    assert school.ends("internship-1") == []


def test_the_aicon_board_speaks_the_same_names_as_its_widget(school: School) -> None:
    backfill = school.app.catch_up._backfill
    backfill._now = lambda: school.time.timestamp()
    board = next(b for b in BOARDS if b.key == "aicon")
    raw = replace(_listed("소프트웨어학부 졸업작품 안내", "dept-aicon"), notice_id="dept-aicon-7")
    backfill._parse = lambda *_: [raw]
    backfill._fetch = lambda url: StreamFetchResult("ok", content=b"x", content_type="text/html")
    [item] = backfill.read_first_page(board)
    assert (item.notice_id, item.source_board, item.title, item.department) == (
        "aicon-7",
        "aicon",
        "졸업작품 안내",
        "소프트웨어학부",
    )


def test_a_reposted_notice_is_not_buried_under_the_closed_one() -> None:
    now = datetime(2026, 12, 26, 12)
    old = _notice("old", "2026-12-10", _until("2026-12-15"))
    new = _notice("new", "2026-12-20", _until("2026-12-30"))
    undated = _notice("undated", "2026-12-22")
    assert [r.notice.id for r in NoticeRanker().rank([old, new], None, now)] == ["new"]
    assert [r.notice.id for r in NoticeRanker().rank([old, undated], None, now)] == ["undated"]
    event = _notice("event", "2026-12-16", _until("2026-12-20", DeadlineKind.EVENT))
    later = _notice("later", "2026-12-26", _until("2027-01-05", DeadlineKind.EVENT))
    assert [r.notice.id for r in NoticeRanker().rank([event, later], None, now)] == ["later"]
    # 날짜를 못 읽은 사본이 있다고 끝난 공지가 다시 열리지는 않는다
    copy = _notice("copy", "2026-12-11")
    assert NoticeRanker().rank([old, copy], None, now) == []


def test_a_department_copy_does_not_hide_the_notice_for_everyone() -> None:
    now = datetime(2026, 12, 26, 12)
    everyone = _notice("all", "2026-12-20", _until("2026-12-30"))
    only_ee = _notice(
        "ee",
        "2026-12-20",
        _until("2026-12-30"),
        _until("2026-12-29"),
        eligibility=EligibilityCriteria(departments=("전자공학과",)),
    )
    me = StudentProfile(id="s", department="소프트웨어학부", college="인공지능융합대학")
    assert [r.notice.id for r in NoticeRanker().rank([everyone, only_ee], me, now)] == ["all"]


def test_an_old_post_used_again_counts_from_the_day_it_was_edited() -> None:
    assert posted_day("2022-09-14", "2026-12-22") == "2026-12-22"
    assert posted_day("2026-12-01", "2026-12-22") == "2026-12-01"
    assert posted_day("2026-12-01", "") == "2026-12-01"


@pytest.mark.parametrize(
    ("posted", "text", "ends"),
    [
        ("2027-01-03", "신청기간: 12.28 ~ 1.10", "2027-01-10"),
        ("2026-12-26", "신청기간: 12.28 ~ 1.10", "2027-01-10"),
        ("2027-01-03", "신청기간: 1.5 ~ 1.10", "2027-01-10"),
        ("2027-01-04", "신청기간: 1.4 ~ 12.31", "2027-12-31"),
        ("2027-01-04", "신청기간: 11월 30일까지", "2027-11-30"),
    ],
)
def test_dates_around_new_year(posted: str, text: str, ends: str) -> None:
    read = sync_service.RuleBasedNoticeAnalyzer().analyze(
        title="장학생 모집", body_text=text, board_label="", department="", posted_at=posted
    )
    assert [d.ends_at for d in read.deadlines] == [ends]


def test_an_empty_board_and_a_recovered_server_are_remembered(
    school: School, capsys: pytest.CaptureFixture[str]
) -> None:
    backfill = school.app.catch_up._backfill
    backfill._now = lambda: school.time.timestamp()
    board = next(b for b in BOARDS if b.key == "kw-job")
    answers = [StreamFetchResult("broken", reason="http_503")]
    answers += [StreamFetchResult("ok", content=b"<html></html>", content_type="text/html")] * 2
    backfill._fetch = lambda url: answers.pop(0)
    backfill.read_first_page(board)
    server = f"server:{board.server}"
    assert backfill._repo.progress()[server]["fails"] == 1
    for times in (1, 2):
        school.wait(3600)
        assert backfill.read_first_page(board) == []
        assert backfill._repo.progress()["live:kw-job"]["fails"] == times
    assert backfill._repo.progress()[server]["fails"] == 0
    assert "kw-job 목록이 비어 왔다(2번째)" in capsys.readouterr().out


@pytest.mark.parametrize(("day", "hours"), [(28, 1), (31, 12)])
def test_an_empty_menu_is_checked_again_early_in_the_week(
    school: School, day: int, hours: int
) -> None:
    school.time = datetime(2026, 12, day, 0, 0, tzinfo=UTC)
    assert date(2026, 12, 28).weekday() == 0
    catch_up = school.app.catch_up
    catch_up._now = lambda: school.time.timestamp()
    catch_up._fetch = lambda url: StreamFetchResult(
        "ok", content=b"<table></table>", content_type="text/html"
    )
    assert catch_up.look_at_meals()
    due = float(catch_up._past.progress()["live:meals"]["paused_until"])
    assert due - school.time.timestamp() == hours * 3600


def test_search_is_rebuilt_ahead_but_not_all_the_time(
    school: School, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, clock = school.app, [1000.0]
    monkeypatch.setattr("app.services.search_service.time.monotonic", lambda: clock[0])
    search = CampusSearch(
        app.notice_repo, app.catch_up._past, app.questions, {}, refresh_behind=True
    )

    def found_after_warming(word: str) -> bool:
        search.warm()
        for thread in threading.enumerate():
            if thread is not threading.current_thread() and thread.daemon:
                thread.join(5)
        return bool(search.notices(word).scores)

    search.warm()
    app.notice_repo.upsert_many([_notice("n1", "2026-12-20", title="해커톤 참가자 모집")])
    assert found_after_warming("해커톤")
    app.notice_repo.upsert_many([_notice("n2", "2026-12-20", title="봉사단 참가자 모집")])
    assert not found_after_warming("봉사단")
    clock[0] += 301
    assert found_after_warming("봉사단")


def test_a_removed_bookmark_tells_what_was_saved(school: School) -> None:
    app = school.app
    app.notice_repo.upsert_many([_notice("n", "2026-12-20", _until("2027-01-30"))])
    me, _ = app.auth_service.quick_start(
        existing_student_id=None, nickname="", department="", grade=0, purposes=[]
    )
    app.schedule_service.bookmark(me, "n", [PickedDeadline("신청", "2027-01-30")])
    app.schedule_service.apply(me, "n", True)
    gone = app.schedule_service.remove_bookmark(me, "n")
    assert gone is not None and gone.applied_at and gone.selected_ends_at == "2027-01-30"
    assert app.schedule_service.remove_bookmark(me, "n") is None
