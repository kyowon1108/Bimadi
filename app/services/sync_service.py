"""공지 동기화 서비스 (스트리밍 수신 + 시도 기록·변경 감지 분석 + KW Campus 호환)."""

from __future__ import annotations

import contextlib
import gc
import hashlib
import re
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from app.adapters.ai.condition_reader import still_quoted
from app.adapters.ai.grounding import amount_appears_in_text
from app.adapters.ai.ready_readings import NoReadyAnswerError
from app.adapters.ai.redactor import PiiRedactor
from app.adapters.ai.rule_analyzer import RuleBasedNoticeAnalyzer
from app.adapters.crawler.asset_reader import (
    MAX_ATTACHMENT_BYTES,
    MAX_IMAGE_BYTES,
    MAX_IMAGE_DOWNLOAD_BYTES,
    MAX_NOTICE_IMAGE_TOTAL_BYTES,
    SafeImageCache,
    UnreadableAssetError,
    detect_image_mime,
)
from app.adapters.crawler.board_parsers import (
    AiconWidgetParser,
    CampusPortalParser,
    DepartmentBoardParser,
    MainKwBoardParser,
    RawNoticeDetail,
    RawNoticeListItem,
    clean_attachment_filename,
    clean_notice_title,
    is_same_title,
    week_monday,
)
from app.adapters.crawler.body_blocks import body_as_text
from app.adapters.crawler.body_images import download_url, says_poster, unpack
from app.adapters.crawler.politeness_gate import (
    DEFAULT_DAILY_CAPS,
    BoardListGate,
    CatchUpGate,
    FirstReadGate,
    FixGate,
    RereadGate,
    ServerPolitenessGate,
    VisitorImageGate,
)
from app.adapters.crawler.small_boards import (
    ALUMNI,
    COUNCIL,
    parse_alumni_detail,
    parse_council_detail,
)
from app.adapters.crawler.url_guard import BOARD_SPECS, AllowlistedUrlGuard, UnsafeUrlError
from app.adapters.db.repositories import NoticeSyncState
from app.adapters.documents import DocumentReader
from app.config import AI_REREAD_OLD_EDITION, AppConfig
from app.domain.board_quiet import CLOSES, OPENS
from app.domain.deadline_steps import keep_as_deadlines
from app.domain.departments import COLLEGE_OF_DEPARTMENT
from app.domain.earlier_reading import EarlierReading
from app.domain.eligibility import READING_EDITION
from app.domain.notice import (
    DeadlineSpec,
    EligibilityCriteria,
    Notice,
    NoticeAttachment,
    NoticeImage,
    NoticePurpose,
)
from app.domain.source_mark import source_mark
from app.domain.spam import looks_like_ad
from app.domain.written_date import date_appears_in_text
from app.ports.gateways import AnalysisResult, NoticeAIAnalyzer
from app.ports.repositories import CampusInfoRepository, NoticeRepository
from app.services._sync_support import (
    PERMANENT_ASSET_FAILURES,
    PROCESS_IMAGE_PROXY_THROTTLE,
    ImageBusyError,
    ImageProxyThrottle,
    StreamFetchResult,
    decode_html_bytes,
    is_ai_analysis_source,
    next_kst_day_start_utc_iso,
    parse_iso_utc,
    stream_validated_url,
)
from app.services.attachment_desk import (
    READER_EDITION,
    AttachmentDesk,
    AttachmentsRead,
    FileText,
)
from app.services.cover_picker import CoverPicker

KST = ZoneInfo("Asia/Seoul")
USER_AGENT = "bimadi-campus-hub/1.0 (+https://bimadi.app; KW student unofficial notice hub)"

MAX_PAGE_BYTES = 8 * 1024 * 1024  # 그림을 글 안에 통째로 넣은 원문은 4MB를 넘기도 한다
MAX_ANALYZER_IMAGES = 4
MAX_AI_REANALYSES_PER_CYCLE = 3
MAX_CONSECUTIVE_AI_FAILURES = 2
READY_AT_ONCE = 10  # 답과 자료가 모두 우리에게 있어 아무 데도 묻지 않는 공지
MAX_AI_ATTEMPTS_PER_HASH = 5
MAX_DETAIL_ATTEMPTS = 5
MAX_ASSET_RETRIES = 3
ASSET_WAIT_BUDGET_S = 4.0
_REDACTOR = PiiRedactor()
BODY_RETRY_S = 12 * 3600.0
AI_REST_S = 15 * 60.0
AI_RETRY_COOLDOWN = timedelta(days=1)
LONG_REST = timedelta(days=7)  # 여러 번 못 읽은 것도 버리지 않고 한 주에 한 번은 다시 본다
# 계정을 넣지 말라는 안내에 `KLAS 로그인 후 신청`이 남아 한 번 다시 넣는다. 1월 5일 뒤에 지운다
LOOK_AGAIN = timedelta(hours=24)  # 마감이 남은 공지는 본문만 고쳐도 알아야 한다
LOOK_AGAIN_LAST_DAY = timedelta(hours=6)
LOOK_AGAIN_LIST_S = 600.0
GONE_TIMES = 3  # 원문이 없다는 답을 하루씩 띄워 세 번 받으면 지워진 글로 본다
GONE_REST = timedelta(hours=22)
GONE_WATCH = timedelta(days=60)  # 내린 뒤에도 이만큼은 한 주에 한 번 다시 본다
LOOK_AGAIN_DAYTIME = range(8, 23)
IMAGE_FAIL_NEGATIVE_TTL_S = 3600.0
# 아직 1분이 안 됐거나 하루 횟수를 다 썼다. 묻지 않은 것이지 못 읽은 것이 아니다
PUT_OFF = frozenset({"interval", "daily_cap"})
# 인공지능융합대학 첫 화면. 공지 게시판은 `catch_up`이 30분마다 보고, 여기서는 첫 화면에만
# 나오는 다른 게시판의 글을 찾는다. E3에는 볼 게시판이 많아 더 자주 보면 다시 볼 자리가 모자란다
AICON_EVERY_S = 2 * 3600.0
# robots.txt가 첫 화면만 허용한다. 제목과 링크만 두고 원문은 읽지 않는다
LINK_ONLY_BOARDS = {"internship": NoticePurpose.CAREER}
BOARD_GROUP_BY_SOURCE: dict[str, str] = {
    "aicon": "B",
    **{f"dept-{spec[0]}": spec[4] for spec in BOARD_SPECS if spec[4] in {"A", "B", "C"}},
}


def compute_notice_content_hash(
    title: str,
    body_text: str,
    attachments: Sequence[NoticeAttachment],
    images: Sequence[NoticeImage] = (),
) -> str:
    """개인정보 마스킹 전 원문 기준 콘텐츠 해시를 계산한다."""
    cleaned_title = clean_notice_title(title) or title
    att_part = ",".join(
        f"{clean_attachment_filename(a.filename) or a.filename}:{a.source_url}" for a in attachments
    )
    img_part = ",".join(i.source_url for i in images)
    raw = f"{cleaned_title}\n{body_text}\n{att_part}\n{img_part}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


_MISSING_PAGE = re.compile(r"(?:페이지|게시물|게시글|글)[이가은는]?\s*(?:존재하지|없습니다|삭제)")


def is_missing_page(html: str) -> bool:
    """지워진 글. 학교 서버는 `존재하지 않습니다`라는 짧은 쪽을 정상으로 준다."""
    return len(html) < 2000 and _MISSING_PAGE.search(html) is not None


def _keep_posters(
    images: Sequence[NoticeImage], existing: Sequence[NoticeImage]
) -> tuple[NoticeImage, ...] | None:
    """전에 고른 포스터가 그대로 있으면 그것을 지킨다."""
    chosen = {img.source_url for img in existing if img.is_poster}
    if not any(img.source_url in chosen for img in images):
        return None
    return tuple(replace(img, is_poster=img.source_url in chosen) for img in images)


# 다시 받아도 달라지지 않는 실패. 이것 때문에 바뀐 마감을 미루지 않는다


class _Round:
    """밀린 글을 읽는 한 바퀴 동안 같은 것을 DB에 되묻지 않는다.

    공지마다 연결을 새로 열면 30초마다 몇 초씩 서버가 느려진다.
    """

    def __init__(self, repo: NoticeRepository, politeness: ServerPolitenessGate) -> None:
        self._repo = repo
        self._politeness = politeness
        self._states: dict[str, NoticeSyncState] | None = None
        self._free: dict[str, bool] = {}
        self._room: dict[tuple[tuple[str, int], ...], bool] = {}
        self.fixing: set[str] = set()  # 고침이 들어가기를 기다리는 공지
        self.has_hurried = False

    def state(self, notice_id: str) -> NoticeSyncState:
        if self._states is None:
            self._states = self._repo.sync_states()
        found = self._states.get(notice_id)
        return replace(found) if found else NoticeSyncState(notice_id=notice_id)

    def remember(self, state: NoticeSyncState) -> None:
        if self._states is not None:
            self._states[state.notice_id] = replace(state)

    def forget_states(self) -> None:
        self._states = None

    def is_free(self, server: str) -> bool:
        if server not in self._free:
            self._free[server] = self._politeness.is_free(server, CatchUpGate.PAGE_GAP_S)
        return self._free[server]

    def has_reread_room(self, needs: Counter[str]) -> bool:
        """한 바퀴에 같은 서버는 한 번만 묻는다. 처음 본 답을 쓰고, 물을 때 문이 다시 견준다."""
        key = tuple(sorted(needs.items()))
        if key not in self._room:
            self._room[key] = self._politeness.has_reread_room(needs)
        return self._room[key]


def _was_read(notice: Notice) -> bool:
    """우리 AI가 한 번은 읽은 글인가. 아니면 새 글이라 하루 몫이 차도 읽는다."""
    source = notice.analysis_source
    return notice.detail_fetched and source != "kw-campus" and is_ai_analysis_source(source)


def _is_redated(raw: RawNoticeListItem, kept: Notice) -> bool:
    """학과 목록의 날짜가 저장한 것과 다른가. 어느 한쪽에 날짜가 없으면 알 수 없다."""
    return bool(raw.updated_at and kept.updated_at and raw.updated_at[:10] != kept.updated_at[:10])


def _next_end(notice: Notice, today: str) -> str:
    """아직 남은 신청 마감 가운데 가장 이른 날. 없으면 맨 뒤로 간다."""
    ends = (d.ends_at[:10] for d in notice.actionable_deadlines())
    return min((end for end in ends if end >= today), default="9999")


class Corrections(Protocol):
    """다시 읽기와 고침. `notice_fixes.py`가 한다."""

    def line_up(self) -> bool:
        """고침 파일이 바뀌었으면 넣을 것을 줄에 세우고 지운 것을 되돌린다."""
        ...

    def settle_days(self, before: Notice) -> None:
        """원문은 그대로인데 마감이 달라졌다."""
        ...


class CampusSyncService:
    """광운대 원천(네이티브 또는 KW Campus API)에서 공지·학식·학사일정을 동기화한다."""

    def __init__(
        self,
        *,
        config: AppConfig,
        notice_repo: NoticeRepository,
        campus_repo: CampusInfoRepository,
        url_guard: AllowlistedUrlGuard,
        politeness: ServerPolitenessGate,
        analyzer: NoticeAIAnalyzer,
        reader: DocumentReader,
        image_cache: SafeImageCache,
        clock: Callable[[], datetime] | None = None,
        image_throttle: ImageProxyThrottle | None = None,
    ) -> None:
        self._notice_repo = notice_repo
        self._campus_repo = campus_repo
        self._guard = url_guard
        self._politeness = politeness
        self._analyzer = analyzer
        self._desk = AttachmentDesk(reader, url_guard, self._fetch_attachment)
        self._image_cache = image_cache
        self._covers = CoverPicker(image_cache, url_guard)
        self._redactor = PiiRedactor()
        self._clock = clock or (lambda: datetime.now(UTC))
        self._image_throttle = image_throttle or PROCESS_IMAGE_PROXY_THROTTLE
        self._main_parser = MainKwBoardParser()
        self._aicon_parser = AiconWidgetParser()
        self._dept_parser = DepartmentBoardParser()
        self._portal_parser = CampusPortalParser()
        self._round_robin: int | None = None  # 처음 쓸 때 앞서 멈춘 차례를 읽는다
        self._aicon_at = 0.0
        self._resumed = False
        self._reading_gate: CatchUpGate | BoardListGate | None = None  # 지금 지나는 문
        self._body_turn = False
        self._lined_up = False  # 배포에 든 답을 켠 뒤 한 번 줄에 세웠는가
        self._log = notice_repo.readings
        self.corrections: Corrections | None = None  # container.py가 잇는다
        self._older_ready: list[str] = []
        self._look_again: list[str] = []
        self._look_again_at = 0.0
        self._opened_at: dict[str, datetime] = {}  # 서버마다 원문이 제대로 열린 때
        self._ai_rest_until = 0.0
        self._body_later: dict[str, float] = {}  # 원문이 열리지 않은 글을 다시 볼 때
        self._sync_lock = threading.Lock()
        self._mem_sync_states: dict[str, NoticeSyncState] = {}
        self._round: _Round | None = None
        self._failed_image_lock = threading.Lock()
        self._failed_image_until: dict[str, float] = {}

    def _now_utc(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None:
            return now.replace(tzinfo=UTC)
        return now.astimezone(UTC)

    @property
    def _ai_enabled(self) -> bool:
        return bool(getattr(self._analyzer, "ai_enabled", False))

    @property
    def _backfilling(self) -> bool:
        return self._ai_enabled and bool(getattr(self._analyzer, "backfilling", False))

    @property
    def _ai_ready(self) -> bool:
        """오늘 한도가 남았는가. 다 썼으면 실패로 세지 않고 다음 날 읽는다."""
        return self._ai_enabled and bool(getattr(self._analyzer, "has_budget", True))

    def count_detailed_notices(self) -> int:
        counter = getattr(self._notice_repo, "count_detailed_real", None)
        if callable(counter):
            return int(counter())
        return sum(
            1
            for n in self._notice_repo.list_all(include_sample=False)
            if n.detail_fetched and n.analysis_source != "spam"
        )

    def _forget_round_states(self) -> None:
        """DB를 한꺼번에 고쳤으면 읽어 둔 것을 버린다."""
        if self._round is not None:
            self._round.forget_states()

    def _is_free(self, server: str) -> bool:
        if self._round is not None:
            return self._round.is_free(server)
        return self._politeness.is_free(server, CatchUpGate.PAGE_GAP_S)

    def _get_sync_state(self, notice_id: str) -> NoticeSyncState:
        if self._round is not None:
            return self._round.state(notice_id)
        getter = getattr(self._notice_repo, "get_sync_state", None)
        if callable(getter):
            found = getter(notice_id)
            if found is not None:
                return found
        mem = self._mem_sync_states.get(notice_id)
        if mem is not None:
            return replace(mem)
        return NoticeSyncState(notice_id=notice_id)

    def _save_sync_state(self, state: NoticeSyncState, now_iso: str) -> None:
        state.updated_at = now_iso
        if self._round is not None:
            self._round.remember(state)
        saver = getattr(self._notice_repo, "save_sync_state", None)
        if callable(saver):
            saver(state)
        else:
            self._mem_sync_states[state.notice_id] = replace(state)

    def _find_existing_notice(self, notice_id: str, source_url: str) -> Notice | None:
        found = self._notice_repo.get_by_id(notice_id)
        if found is not None:
            return found
        url_finder = getattr(self._notice_repo, "find_by_source_url", None)
        if callable(url_finder) and source_url:
            return url_finder(source_url)
        return None

    def _redact_notice(self, notice: Notice) -> Notice:
        if notice.analysis_source == "spam":
            return notice
        r = self._redactor.redact
        return replace(
            notice,
            title=clean_notice_title(notice.title) or notice.title,
            summary=r(notice.summary),
            body_text=r(notice.body_text),
            apply_method=r(notice.apply_method),
            eligibility=notice.eligibility.map_text(r),
            deadlines=tuple(
                replace(d, evidence_quote=r(d.evidence_quote)) for d in notice.deadlines
            ),
            attachments=tuple(
                replace(a, extracted_preview=r(a.extracted_preview)) for a in notice.attachments
            ),
        )

    def _save_one_notice(self, notice: Notice, *, may_erase: bool = False) -> None:
        self._notice_repo.upsert_many([self._redact_notice(notice)], may_erase=may_erase)

    @staticmethod
    def _make_spam_notice(
        base: Notice,
        *,
        title: str | None = None,
        content_hash: str = "",
        now_iso: str = "",
    ) -> Notice:
        cleaned = clean_notice_title(title or base.title) or (title or base.title)
        return Notice(
            id=base.id,
            source_board=base.source_board,
            board_label=base.board_label,
            department=base.department,
            college=base.college,
            title=cleaned,
            summary="",
            body_text="",
            source_url=base.source_url,
            posted_at=base.posted_at,
            updated_at=base.updated_at,
            purpose=NoticePurpose.LIFE,
            benefit_text="",
            apply_method="",
            apply_url="",
            eligibility=EligibilityCriteria(),
            deadlines=(),
            attachments=(),
            images=(),
            merged_sources=(),
            confidence=0.0,
            is_pinned=False,
            is_sample=False,
            content_hash=content_hash or base.content_hash,
            analysis_source="spam",
            fetched_at=now_iso or base.fetched_at,
            detail_fetched=True,
        )

    def _stream_get(
        self,
        url: str,
        *,
        asset: bool = False,
        detail: bool = False,
        max_bytes: int = 4 * 1024 * 1024,
        bypass_interval: bool = False,
        page_url: str = "",
    ) -> StreamFetchResult:
        return stream_validated_url(
            url=url,
            guard=self._guard,
            politeness=self._reading_gate or self._politeness,
            user_agent=USER_AGENT,
            asset=asset,
            detail=detail,
            max_bytes=max_bytes,
            bypass_interval=bypass_interval,
            wait_budget_s=ASSET_WAIT_BUDGET_S,
            page_url=page_url,
        )

    def save_listed(self, items: Sequence[RawNoticeListItem], *, fresh: bool = False) -> int:
        """목록에서 처음 본 글을 새 공지로 넣는다. 원문은 `read_waiting`이 읽는다.

        `fresh`는 방금 게시판에서 읽은 목록이라는 뜻이다. 제목이 바뀐 글은 원문을 다시 읽게 한다.
        """
        now_utc = self._now_utc()
        now_iso = now_utc.isoformat(timespec="seconds")
        added = 0
        if fresh:
            seen_before = (now_utc - GONE_REST / 2).isoformat(timespec="seconds")
            self._notice_repo.mark_listed([i.notice_id for i in items], now_iso, seen_before)
        for raw in items:
            title = self._redactor.redact(clean_notice_title(raw.title) or raw.title)
            if looks_like_ad(title):
                continue
            existing = self._find_existing_notice(raw.notice_id, raw.source_url)
            if existing is not None and fresh:
                existing = self._after_edit(existing, raw, title, now_iso)
            if existing is not None:
                continue
            money = "장학" in f"{raw.category_hint} {raw.board_label} {title}"
            purpose = NoticePurpose.MONEY if money else NoticePurpose.ACADEMIC
            link_only = raw.source_board in LINK_ONLY_BOARDS
            deadlines = self._deadlines_in_title(raw, title) if link_only else ()
            self._save_one_notice(
                Notice(
                    id=raw.notice_id,
                    source_board=raw.source_board,
                    board_label=raw.board_label,
                    department=raw.department,
                    college=raw.college or COLLEGE_OF_DEPARTMENT.get(raw.department, ""),
                    title=title,
                    summary="",
                    body_text="",
                    source_url=raw.source_url,
                    posted_at=raw.posted_at,
                    updated_at=raw.updated_at,
                    purpose=LINK_ONLY_BOARDS.get(raw.source_board, purpose),
                    is_pinned=raw.is_pinned,
                    deadlines=deadlines,
                    analysis_source="link" if link_only else "pending",
                    fetched_at=now_iso,
                    detail_fetched=link_only,
                )
            )
            added += 1
        return added

    def _after_edit(
        self, existing: Notice, raw: RawNoticeListItem, title: str, now_iso: str
    ) -> Notice | None:
        """목록의 제목이 바뀌었으면 다시 읽게 한다. 가려 둔 글이 고쳐졌으면 새 글로 본다."""
        if existing.analysis_source == "spam":
            return None if self._bring_back(existing, raw, title) else existing
        seen = existing
        if not is_same_title(title, self._redactor.redact(existing.title)):
            if (
                existing.source_board in LINK_ONLY_BOARDS
            ):  # 아는 것이 제목뿐이라 마감도 거기서 읽는다
                self._save_one_notice(
                    replace(
                        existing,
                        title=title,
                        deadlines=self._deadlines_in_title(raw, title),
                        content_hash=compute_notice_content_hash(title, "", (), ()),
                    ),
                    may_erase=True,
                )
                return existing
            seen = replace(seen, title=title)
        if existing.source_board == "kw-notice":  # 본부 목록은 수정일과 상단 고정도 적는다
            updated_at = raw.updated_at or existing.updated_at
            seen = replace(seen, updated_at=updated_at, is_pinned=raw.is_pinned)
        elif existing.source_board.startswith(("dept-", "aicon")) and _is_redated(raw, existing):
            seen = replace(seen, posted_at=raw.posted_at, updated_at=raw.updated_at)
        if seen != existing:
            self._save_one_notice(seen)
            is_redated = bool(existing.updated_at) and seen.updated_at != existing.updated_at
            if existing.detail_fetched and (seen.title != existing.title or is_redated):
                state = self._get_sync_state(existing.id)
                state.needs_reread, state.reread_can_wait = True, False
                state.attempt_count = 0
                state.next_attempt_at = ""
                self._save_sync_state(state, now_iso)
        return existing

    def _bring_back(
        self, hidden: Notice, raw: RawNoticeListItem, title: str, *, on_front_page: bool = False
    ) -> bool:
        """광고로 가렸거나 지워져서 내린 글이 고쳐져 다시 올라왔으면 되살린다."""
        was_gone = self._get_sync_state(hidden.id).last_error == "gone"
        kept_title = self._redactor.redact(hidden.title)
        same_title = is_same_title(title, kept_title, on_front_page=on_front_page)
        same_day = on_front_page or not raw.updated_at or raw.updated_at == hidden.updated_at
        if same_title and same_day and not was_gone:
            return False
        self._notice_repo.forget(hidden.id)
        return True

    @staticmethod
    def _deadlines_in_title(raw: RawNoticeListItem, title: str) -> tuple[DeadlineSpec, ...]:
        found = RuleBasedNoticeAnalyzer().analyze(
            title=title,
            body_text="",
            board_label=raw.board_label,
            department=raw.department,
            posted_at=raw.posted_at,
        )
        return tuple(found.deadlines)

    def read_waiting(
        self,
        *,
        since: str,
        limit: int = 3,
        skip_look_again: Collection[str] = (),
    ) -> int:
        """원문을 아직 읽지 않은 공지를 서버마다 하나씩 읽는다. 최근 것부터 읽는다."""
        if not self._sync_lock.acquire(blocking=False):
            return 0
        self._reading_gate = FirstReadGate(self._politeness)
        self._round = _Round(self._notice_repo, self._politeness)
        try:
            self._resume_cut_reads()
            now_utc = self._now_utc()
            now_iso = now_utc.isoformat(timespec="seconds")
            waiting = [(n, False) for n in self._list_pending_candidates(200, now_iso)]
            waiting += [(n, True) for n in self._list_reread_candidates(200, now_iso)]
            waiting += [(n, True) for n in self._list_unread_imports(60, now_iso)]
            waiting += [(n, True) for n in self._list_incomplete_asset_candidates(20, now_iso)]
            # 옛 글은 한 번도 안 읽은 것만 읽는다. 그대로 두면 목록에 제목만 있다
            waiting = [
                w
                for w in waiting
                if w[0].posted_at[:10] >= since or w[0].analysis_source == "pending"
            ]
            # 이미 홈에 요약으로 떠 있는 것을 먼저 읽는다. 포스터와 본문이 비어 보이기 때문이다
            waiting.sort(
                key=lambda w: (w[0].analysis_source == "kw-campus", w[0].posted_at), reverse=True
            )
            again = [
                n
                for n in self._due_for_another_look(now_utc)
                if self._guard.server_group(n.source_url) not in skip_look_again
            ]
            looking_again = {n.id for n in again}
            waiting += [(n, True) for n in again]
            used: set[str] = set()
            # 예전에 읽어 문단과 표가 없는 글은 새 글과 번갈아 원문만 다시 본다
            self._body_turn = not self._body_turn
            if self.corrections is not None and self.corrections.line_up():
                self._forget_round_states()
            done = self._read_what_was_asked(used, now_utc, now_iso)
            if self._backfilling and not self._body_turn:
                done += self._reanalyze_one(used, since, now_utc, now_iso)
            if self._body_turn:
                done += self._reread_bodies(used, since, skip_look_again)
            for notice, was_detailed in waiting:
                server = self._guard.server_group(notice.source_url)
                if server in used or notice.source_board in LINK_ONLY_BOARDS:
                    continue
                if not self._is_free(server):
                    continue
                gate = self._gate_for(notice, is_look=notice.id in looking_again)
                if gate is None:
                    continue
                used.add(server)
                with self._asking_through(gate):
                    ok, ai_failed = self._process_single_detail(
                        notice,
                        was_detailed=was_detailed,
                        category_hint="",
                        now_utc=now_utc,
                        now_iso=now_iso,
                        ai_circuit_open=False,
                    )
                gc.collect()
                done += int(ok)
                if ai_failed or len(used) >= limit:
                    break
            if not self._body_turn:
                done += self._reread_bodies(used, since, skip_look_again)
            return done
        finally:
            self._reading_gate = None
            self._round = None
            self._sync_lock.release()

    def _resume_cut_reads(self) -> None:
        """배포나 고장으로 서버가 꺼질 때 읽던 공지를 이어 읽는다. 켠 뒤 처음 한 번만 본다."""
        if self._resumed:
            return
        self._resumed = True
        now = self._now_utc()
        times = (t.isoformat(timespec="seconds") for t in (now, now + timedelta(hours=1)))
        if cut := self._notice_repo.resume_cut_reads(*times):
            print(f"[sync] 읽다가 끊긴 공지 {cut}건을 다시 읽는다", flush=True)

    def _gate_for(self, notice: Notice, *, is_look: bool) -> CatchUpGate | None:
        """이 글의 원문을 받을 때 지날 문. 오늘은 물을 수 없으면 None."""
        server = self._guard.server_group(notice.source_url)
        if is_look:  # 날마다 하는 일이라 학교 서버의 하루 한도 안에서만 한다
            has_turn = self._politeness.take_detail_turn(server)
            return FirstReadGate(self._politeness, paid=1) if has_turn else None
        if self._is_first_reading(notice):
            return FirstReadGate(self._politeness)
        is_whole = self._get_sync_state(notice.id).assets_complete
        files = Counter() if is_whole else self._files_to_fetch(notice)
        return self._gate_to_reread(files + Counter({server: 1}), notice)

    def _is_first_reading(self, notice: Notice) -> bool:
        """새 글을 읽는 일의 나머지인가. 이것은 하루 몫이 차도 미루지 않는다.

        한 번도 못 읽은 글, 학교가 고친 글, 그때 못 받은 첨부와 그림이 남은 글이다. 여러 번 해도
        못 받은 것은 `_rest_after_broken_assets`가 급하지 않은 일로 넘긴다.
        """
        state = self._get_sync_state(notice.id)
        is_unfinished = state.needs_reread or not state.assets_complete
        return not _was_read(notice) or (is_unfinished and not state.reread_can_wait)

    def _gate_to_reanalyze(self, notice: Notice) -> CatchUpGate | None:
        """받아 둔 원문을 AI가 다시 읽을 때 모자란 첨부와 그림이 지날 문."""
        if self._is_first_reading(notice):
            return FirstReadGate(self._politeness)
        return self._gate_to_reread(self._still_to_fetch(notice), notice)

    def _gate_to_reread(
        self, needs: Counter[str], notice: Notice | None = None
    ) -> RereadGate | None:
        """우리가 다시 읽으려고 받는 것은 하루 몫 안에서만 한다. 몫이 모자라면 다음 날 다시 본다."""
        rooms = self._round or self._politeness
        if rooms.has_reread_room(needs):
            return RereadGate(self._politeness)
        return FixGate(self._politeness) if notice and self._may_hurry(notice, needs) else None

    def _may_hurry(self, notice: Notice, needs: Counter[str]) -> bool:
        """고침이 기다리는 공지는 제 몫을 따로 쓴다. 한꺼번에 받지 않게 한 바퀴에 하나만 한다."""
        now = self._round
        if now is None or now.has_hurried or notice.id not in now.fixing:
            return False
        now.has_hurried = self.has_answer(notice) and self._politeness.has_fix_room(needs)
        return now.has_hurried

    @contextlib.contextmanager
    def _asking_through(self, gate: CatchUpGate | BoardListGate | None) -> Iterator[None]:
        before, self._reading_gate = self._reading_gate, gate
        try:
            yield
        finally:
            self._reading_gate = before

    def _when_to_ask_again(self, now_utc: datetime, usual: str) -> str:
        """하루 몫이 차서 멈췄으면 다음 날. 그대로 두면 쪽만 되풀이해 받는다."""
        gate = self._reading_gate
        is_spent = isinstance(gate, RereadGate) and gate.is_spent
        return next_kst_day_start_utc_iso(now_utc) if is_spent else usual

    def _due_for_another_look(self, now_utc: datetime) -> list[Notice]:
        """마감이 남은 공지. 하루에 한 번, 마감 전날부터는 여섯 시간마다 원문을 다시 본다.

        학과 게시판은 고친 날을 적지 않아 본문만 바뀌면 목록으로는 알 수 없다. 사람이 글을 고치는
        낮에만 보고, 바뀌지 않았으면 AI는 부르지 않는다.
        """
        now = now_utc.astimezone(KST).replace(tzinfo=None)
        if now.hour not in LOOK_AGAIN_DAYTIME:
            return []
        if time.time() >= self._look_again_at:
            self._look_again_at = time.time() + LOOK_AGAIN_LIST_S
            self._look_again = self._list_for_another_look(now, now_utc)
        found = (self._notice_repo.get_by_id(i) for i in self._look_again)
        return [n for n in found if n is not None and self._may_look_again(n.id, now_utc)]

    def _list_for_another_look(self, now: datetime, now_utc: datetime) -> list[str]:
        """마감이 하루 안인 것, 그다음은 오래 안 본 것부터."""
        due: list[tuple[bool, str, str]] = []
        a_day = Counter(dict.fromkeys(DEFAULT_DAILY_CAPS, 0))
        watched = (now - GONE_WATCH).strftime("%Y-%m-%d")
        for card in self._notice_repo.list_cards():
            if not card.detail_fetched or card.source_board in LINK_ONLY_BOARDS:
                continue
            if card.is_ad:
                state = self._get_sync_state(card.id)
                if state.last_error == "gone" and card.posted_at[:10] >= watched:
                    due.append((True, state.updated_at, card.id))
                continue
            ends = [d.parse_end_datetime() for d in card.actionable_deadlines()]
            ahead = min((end for end in ends if end is not None and end >= now), default=None)
            if ahead is None:
                continue
            last_day = ahead - now <= timedelta(days=1)
            a_day[self._guard.server_group(card.source_url)] += 2 if last_day else 1
            seen_at = self._get_sync_state(card.id).updated_at
            seen = parse_iso_utc(seen_at)
            if seen is None or now_utc - seen >= (LOOK_AGAIN_LAST_DAY if last_day else LOOK_AGAIN):
                due.append((not last_day, seen_at, card.id))
        self._politeness.expect_looks(a_day)
        return [notice_id for _, _, notice_id in sorted(due)]

    def _may_look_again(self, notice_id: str, now_utc: datetime) -> bool:
        state = self._get_sync_state(notice_id)
        seen = parse_iso_utc(state.updated_at)
        rested = seen is None or now_utc - seen >= LOOK_AGAIN_LAST_DAY
        resting = state.next_attempt_at > now_utc.isoformat(timespec="seconds")
        return rested and not resting and state.attempt_count < MAX_DETAIL_ATTEMPTS

    def _put_back(self, hidden: Notice, now_iso: str) -> None:
        """내렸던 글의 원문이 다시 열렸다. 새 글처럼 처음부터 읽게 한다."""
        print(f"[sync] {hidden.id} 원문이 다시 열려 되살린다", flush=True)
        self._notice_repo.forget(hidden.id)
        self._forget_round_states()
        self._save_one_notice(
            replace(
                hidden,
                purpose=NoticePurpose.ACADEMIC,
                analysis_source="pending",
                content_hash="",
                detail_fetched=False,
                fetched_at=now_iso,
            )
        )

    def _surely_gone(self, notice: Notice, now_utc: datetime) -> bool:
        """서버가 통째로 이상한 것이 아니고, 목록에서도 빠졌는가."""
        opened = self._opened_at.get(self._guard.server_group(notice.source_url))
        listed = parse_iso_utc(notice.fetched_at)
        return (
            opened is not None
            and now_utc - opened < GONE_REST  # 앞선 답을 받은 뒤에도 다른 글은 열렸다
            and (listed is None or now_utc - listed >= GONE_REST)
        )

    def apply_corrections(self, wait_s: float) -> bool:
        """고침을 넣거나 지운 것을 다음 바퀴를 기다리지 않고 바꾼다.

        받아 둔 자료로 되는 것만 하고 학교와 AI에는 묻지 않는다. 다른 공지를 읽는 중이면 False이고,
        그 읽기가 끝난 뒤의 바퀴에서 바뀐다.
        """
        if self.corrections is None or not self._sync_lock.acquire(timeout=wait_s):
            return False
        try:
            self.corrections.line_up()
            now_utc = self._now_utc()
            now_iso = now_utc.isoformat(timespec="seconds")
            while self._read_what_was_asked(set(), now_utc, now_iso, only_at_hand=True):
                pass
        finally:
            self._sync_lock.release()
        return True

    def _read_what_was_asked(
        self, used: set[str], now_utc: datetime, now_iso: str, *, only_at_hand: bool = False
    ) -> int:
        """운영자가 다시 읽으라고 한 공지와 고침을 넣은 공지. 제 차례를 기다리지 않는다."""
        done, asked_ai, asked = 0, False, self._log.asked()
        if self._round is not None:
            self._round.fixing = {i for i, asked_for in asked.items() if asked_for == "fix"}
        for notice_id, asked_for in asked.items():
            notice = self._notice_repo.get_by_id(notice_id)
            if notice is None or notice.is_ad:
                self._log.stop_asking(notice_id)
                continue
            state = self._get_sync_state(notice_id)
            if not notice.detail_fetched or state.needs_reread or state.next_attempt_at > now_iso:
                continue  # 원문을 받는 차례가 먼저다
            has_answer = self.has_answer(notice)
            if asked_for == "fix" and not has_answer:  # 그사이 원문이 바뀌었거나 고침을 지웠다
                self._log.stop_asking(notice_id)
                continue
            if only_at_hand and not (has_answer and self.has_materials(notice)):
                continue
            can_ask = self._ai_ready and time.time() >= self._ai_rest_until and not asked_ai
            if not has_answer and not can_ask:
                continue
            gate = self._reading_gate
            if not self.has_materials(notice):
                server = self._guard.server_group(notice.source_url)
                if server in used or not self._is_free(server):
                    continue
                gate = self._gate_to_reanalyze(notice)
                if gate is None:
                    continue
                used.add(server)
            with self._asking_through(gate):
                outcome = self._reanalyze_and_say(notice, now_utc, now_iso)
            asked_ai = asked_ai or not has_answer
            done += outcome == "ok"
            if done >= READY_AT_ONCE:
                break
        return done

    def _reanalyze_one(self, used: set[str], since: str, now_utc: datetime, now_iso: str) -> int:
        """밀린 공지를 읽는 기간에는 규칙으로만 읽은 공지를 한 번에 하나씩 AI로 다시 읽는다."""
        if not self._lined_up:
            self._lined_up = True
            self._ask_for_ready_readings(since, now_utc)
            if AI_REREAD_OLD_EDITION:
                self._ask_for_the_new_edition(since, now_utc)
            self._forget_round_states()
        if not self._ai_ready or time.time() < self._ai_rest_until:
            return 0
        waiting = self._list_ai_reanalysis_candidates(60, now_utc, now_iso, since)
        at_hand = [n for n in waiting if self._is_at_hand(n)][:READY_AT_ONCE]
        done = 0
        for notice in at_hand:
            outcome = self._reanalyze_and_say(notice, now_utc, now_iso)
            gc.collect()
            if outcome != "ok":
                return done
            done += 1
        if done:
            return done
        # 하루에 다 못 받는 날이 있다. 새 글, 마감이 가까운 글, 나머지 차례로 읽는다
        today = now_utc.astimezone(KST).date().isoformat()
        waiting.sort(key=lambda n: (not self._is_first_reading(n), _next_end(n, today)))
        for notice in waiting:
            server = self._guard.server_group(notice.source_url)
            if server in used or not self._is_free(server):
                continue
            gate = self._gate_to_reanalyze(notice)
            if gate is None:
                continue
            used.add(server)
            with self._asking_through(gate):
                outcome = self._reanalyze_and_say(notice, now_utc, now_iso)
            if outcome != "skipped":
                return int(outcome == "ok")
        return 0

    def _reanalyze_and_say(self, notice: Notice, now_utc: datetime, now_iso: str) -> str:
        outcome = self._reanalyze_notice_with_ai(notice, now_utc=now_utc, now_iso=now_iso)
        print(f"[ai] {notice.id} {outcome}", flush=True)
        if outcome == "ai_failed":
            self._ai_rest_until = time.time() + AI_REST_S
        return outcome

    def _still_to_fetch(self, notice: Notice) -> Counter[str]:
        """다시 읽으려면 학교에서 새로 받아야 하는 파일과 그림의 수. 받아 둔 글은 뺀다."""
        _, seen = self._kept_attachment_texts(notice.content_hash)
        return self._files_to_fetch(notice, seen)

    def _files_to_fetch(self, notice: Notice, seen: Collection[str] = ()) -> Counter[str]:
        """서버마다 받아야 하는 첨부와 그림의 수. `seen`은 글을 받아 둔 첨부의 번호다."""
        chosen = self._desk.chosen(notice.attachments)
        urls = [] if all(a.id in seen for a in chosen) else [a.source_url for a in chosen]
        missing = [
            i.source_url for i in notice.images if not self._image_cache.file_for(i.source_url)
        ]
        return Counter(
            self._guard.server_group(url) for url in (*urls, *missing[:MAX_ANALYZER_IMAGES])
        )

    def _is_at_hand(self, notice: Notice) -> bool:
        """미리 읽은 답이 있고 첨부와 그림도 받아 두어, 학교 서버와 AI를 부르지 않는가."""
        return self.has_answer(notice) and self.has_materials(notice)

    def has_answer(self, notice: Notice) -> bool:
        """미리 읽은 답이나 고침이 지금의 원문에 맞는가. 있으면 다시 읽어도 AI에 묻지 않는다."""
        has_ready = getattr(self._analyzer, "has_ready", None)
        return has_ready is not None and has_ready(
            notice.title, notice.posted_at, self.stored_mark(notice)
        )

    def asked_of(self, notice: Notice) -> dict[str, Any]:
        """받아 둔 자료로 만든 물음. 고침을 넣기 전에 원문과 견줄 때 쓴다."""
        page_text = self._text_for_ai(self._notice_repo.body(notice.id))
        files = self._load_full_attachments_for_reanalysis(notice, notice.content_hash)
        return {
            "title": notice.title,
            "body_text": page_text or notice.body_text,
            "board_label": notice.board_label,
            "posted_at": notice.posted_at,
            "attachment_texts": files.told(notice.attachments),
            "images": [("", b"")] * min(len(notice.images), MAX_ANALYZER_IMAGES),
        }

    def put_back(self, kept: Notice) -> None:
        """고침을 지웠다. 바로잡기 앞의 값으로 돌아간다."""
        self._save_one_notice(kept, may_erase=True)

    def has_materials(self, notice: Notice) -> bool:
        """첨부의 글과 그림을 모두 받아 두었는가."""
        try:
            pictures = all(self._image_cache.file_for(i.source_url) for i in notice.images)
        except (UnsafeUrlError, ValueError):
            return False
        _, seen = self._kept_attachment_texts(notice.content_hash)
        return pictures and all(a.id in seen for a in self._desk.chosen(notice.attachments))

    def _read_since(self, since: str) -> list[Notice]:
        return [
            n
            for n in self._notice_repo.list_all(include_sample=False)
            if n.posted_at[:10] >= since
            and n.detail_fetched
            and n.analysis_source not in {"spam", "kw-campus"}
            and n.source_board not in LINK_ONLY_BOARDS
        ]

    @staticmethod
    def _mark_of(read: Notice | RawNoticeDetail, page_text: str) -> str:
        return source_mark(
            page_text or read.body_text,
            (a.id for a in read.attachments),
            (i.id for i in read.images),
        )

    def stored_mark(self, notice: Notice) -> str:
        """받아 둔 원문의 지문."""
        return self._mark_of(notice, self._text_for_ai(self._notice_repo.body(notice.id)))

    def _ask_for_ready_readings(self, since: str, now_utc: datetime) -> None:
        """미리 읽어 둔 답이 있는 열린 공지를 다시 읽을 줄에 세운다. 이때는 AI를 부르지 않는다.

        그사이 원문이 바뀐 공지는 세우지 않는다. 바뀐 글은 수집이 AI에게 새로 묻는다.
        """
        edition = getattr(self._analyzer, "ready_edition", "")
        if not edition:
            return
        now = now_utc.astimezone(KST).replace(tzinfo=None)
        ready = [
            n
            for n in self._read_since("")
            if not n.is_closed(now)
            and self._analyzer.has_ready(n.title, n.posted_at, self.stored_mark(n))
        ]
        ids = [n.id for n in ready if n.posted_at[:10] >= since]
        # 오래된 글은 AI가 다시 읽지 않지만, 답이 있으면 비용이 없으니 함께 읽는다
        self._older_ready = [n.id for n in ready if n.posted_at[:10] < since]
        flag = f"ready_{edition}"
        waiting = self._notice_repo.read_again_once(flag, ids)
        waiting += self._notice_repo.read_again_once(f"{flag}_older", self._older_ready)
        unmarked = [i for i in ids if self._notice_repo.lacks_ai_mark(i)]
        self._notice_repo.reread_pages_once(f"{flag}_pages", unmarked)
        print(f"[ai] 미리 읽은 답 {waiting}건, 원문부터 {len(unmarked)}건", flush=True)

    def _ask_for_the_new_edition(self, since: str, now_utc: datetime) -> None:
        flag = f"reading_edition_{READING_EDITION}"
        old_edition = self._read_by_old_edition(since, now_utc)
        outdated = self._notice_repo.read_again_once(flag, old_edition)
        # 분석한 기록이 없는 공지는 원문을 다시 받아야 AI가 읽는다
        unmarked = [i for i in old_edition if self._notice_repo.lacks_ai_mark(i)]
        self._notice_repo.reread_pages_once(f"{flag}_pages", unmarked)
        print(
            f"[ai] 옛 지시문으로 읽은 열린 공지 {outdated}건, 원문부터 {len(unmarked)}건",
            flush=True,
        )

    def _read_by_old_edition(self, since: str, now_utc: datetime) -> list[str]:
        """아직 열려 있는데 지금 지시문보다 앞선 판으로 AI가 읽은 공지."""
        now = now_utc.astimezone(KST).replace(tzinfo=None)
        return [
            n.id
            for n in self._read_since(since)
            if is_ai_analysis_source(n.analysis_source)
            and n.eligibility.edition < READING_EDITION
            and not n.is_closed(now)
        ]

    def _read_again_if_broken(self, notice: Notice, page: dict) -> None:
        """낱말마다 끊기거나 표가 풀린 글로 분석했던 공지는 고친 글로 다시 읽는다."""
        lines = [x for x in notice.body_text.splitlines() if x.strip()]
        short = sum(len(x.strip()) <= 3 for x in lines)
        broken = short * 7 > len(lines) or any("rows" in b for b in page["blocks"])
        if not (broken and self._backfilling and is_ai_analysis_source(notice.analysis_source)):
            return
        if not notice.content_hash:
            return
        state = self._get_sync_state(notice.id)
        state.ai_attempt_hash = notice.content_hash
        state.ai_attempts = 0
        state.ai_succeeded = False
        state.last_ai_attempt_at = state.next_attempt_at = ""
        self._save_sync_state(state, self._now_utc().isoformat(timespec="seconds"))

    @staticmethod
    def _text_for_ai(page: dict | None) -> str:
        """표를 한 줄로 잇기 전에 가린다. 이은 뒤에는 `학번 | 1234567`을 알아보지 못한다."""
        return body_as_text({"blocks": _REDACTOR.redact_blocks(page)})

    def _reread_bodies(
        self, used: set[str], since: str, skip_look_again: Collection[str] = ()
    ) -> int:
        """원문 쪽만 다시 받아 본문의 문단과 표를 남긴다. 분석은 다시 하지 않는다."""
        done, now = 0, time.time()
        for notice in self._notice_repo.list_without_body():
            server = self._guard.server_group(notice.source_url)
            if (
                server in used
                or server in skip_look_again
                or notice.source_board in LINK_ONLY_BOARDS
                or notice.posted_at[:10] < since
                or self._body_later.get(notice.id, 0.0) > now
                or not self._is_free(server)
                or (gate := self._gate_to_reread(Counter({server: 1}))) is None
            ):
                continue
            used.add(server)
            # 이상한 쪽 하나에서 멈추면 그 뒤의 글을 영영 읽지 못한다. 먼저 뒤로 미뤄 둔다
            self._body_later[notice.id] = now + BODY_RETRY_S
            try:
                with self._asking_through(gate):
                    res, parsed = self._read_original(notice)
            except Exception as error:
                print(f"[body] {notice.id} 실패: {type(error).__name__}", flush=True)
                continue
            if res.status == "politeness":
                del self._body_later[notice.id]
            elif parsed is not None and parsed.page.get("blocks"):  # 점검 화면이면 비어 있다
                first = self._notice_repo.body(notice.id) is None
                self._notice_repo.save_body(notice.id, parsed.page)
                if first:
                    self._read_again_if_broken(notice, parsed.page)
                del self._body_later[notice.id]
                done += 1
        return done

    def _read_original(self, notice: Notice) -> tuple[StreamFetchResult, RawNoticeDetail | None]:
        """원문 쪽 하나를 받아 읽는다. 받지 못했으면 둘째가 None이다."""
        # 총학생회는 목록 한 쪽에 모든 글의 본문이 들어 있다
        page = COUNCIL.url if notice.source_board == COUNCIL.key else notice.source_url
        res = self._stream_get(page, detail=True, bypass_interval=True, max_bytes=MAX_PAGE_BYTES)
        if res.status != "ok":
            if res.reason in {"http_404", "http_410"}:
                res.reason = "gone"
            return res, None
        enc = "cp949" if notice.source_board == "dept-english" else "utf-8"
        html_text = decode_html_bytes(res.content, res.content_type, enc)
        res.content = b""
        if is_missing_page(html_text):
            return StreamFetchResult(status="broken", reason="gone"), None
        parsed = self._parse_detail_html(notice.source_board, html_text, notice.source_url)
        for url, data in parsed.embedded:
            self._keep_image(self._guard.validate(url, asset=True), data)
        return res, replace(parsed, embedded=())

    def _keep_image(self, safe_url: str, data: bytes) -> bytes | None:
        """보관할 크기로 줄여 저장한다. 그림이 아니거나 줄일 수 없으면 None."""
        fitted = self._image_cache.shrink(safe_url, data) if detect_image_mime(data) else None
        if fitted is None:
            return None
        try:
            self._image_cache.put(safe_url, fitted)
        except Exception as exc:
            print(f"[image_cache] 저장 생략: {exc}", file=sys.stderr, flush=True)
        return fitted

    def _list_unread_imports(self, limit: int, now_iso: str) -> list[Notice]:
        """요약만 옮겨 와 본문, 첨부, 그림이 빈 공지. 원문을 한 번도 읽지 않았다."""
        out = []
        for notice in self._notice_repo.list_from("kw-campus"):
            if notice.images or notice.attachments or notice.body_text.strip():
                continue
            state = self._get_sync_state(notice.id)
            if state.attempt_count >= MAX_DETAIL_ATTEMPTS:
                continue
            if state.next_attempt_at and state.next_attempt_at > now_iso:
                continue
            out.append(notice)
        return out[:limit]

    def _sync_portal_calendar(self, now_kst: datetime) -> bool:
        """학사일정을 수집한다. 12월에는 다음 해, 1월에는 지난 해 일정도 함께 요청한다."""
        if now_kst.month == 12:
            target_years = [now_kst.year, now_kst.year + 1]
        elif now_kst.month == 1:
            target_years = [now_kst.year, now_kst.year - 1]
        else:
            target_years = [now_kst.year]

        updated = False
        for yr in target_years:
            try:
                res = self._stream_get(
                    f"https://www.kw.ac.kr/KWBoard/list5_detail.jsp?sy={yr}&sm=",
                    bypass_interval=True,
                )
                if res.status != "ok":
                    continue
                html_text = decode_html_bytes(res.content, res.content_type)
                res.content = b""
                events = self._portal_parser.parse_calendar(html_text, yr)
                del html_text
                if events:
                    self._campus_repo.replace_calendar(yr, events)
                    updated = True
            except Exception:
                continue
        return updated

    def sync_once(
        self,
        *,
        include_campus_portal: bool = False,
        max_details: int = 3,
        one_per_server: bool = False,
        lists_watched: bool = False,
    ) -> dict[str, object]:
        """`one_per_server`이면 한 회차에 같은 서버의 글은 하나만 읽는다.

        `lists_watched`는 `catch_up`이 게시판을 보고 있다는 뜻이다. 본부 공지 목록은 다시 받지
        않고, 다른 목록도 게시판을 보는 시간에만 받는다.
        """
        if not self._sync_lock.acquire(blocking=False):
            return {"status": "busy", "saved_notices": 0}
        try:
            self._resume_cut_reads()
            return self._sync_native(
                include_campus_portal=include_campus_portal,
                max_details=max_details,
                one_per_server=one_per_server,
                lists_watched=lists_watched,
            )
        finally:
            self._sync_lock.release()

    def _parse_detail_html(
        self, source_board: str, html_text: str, source_url: str
    ) -> RawNoticeDetail:
        if source_board in {"kw-notice", "kw-job"}:
            return self._main_parser.parse_detail(html_text, source_url)
        if source_board == COUNCIL.key:
            return parse_council_detail(html_text, source_url)
        if source_board == ALUMNI.key:
            return parse_alumni_detail(html_text, source_url)
        group = BOARD_GROUP_BY_SOURCE.get(source_board, "A")
        return self._dept_parser.parse_detail(html_text, source_url, group=group)

    def _fetch_attachment(self, url: str, page_url: str) -> StreamFetchResult:
        return self._stream_get(
            url,
            asset=True,
            max_bytes=MAX_ATTACHMENT_BYTES,
            bypass_interval=True,
            page_url=page_url,
        )

    def _collect_analyzer_images(
        self, images: Sequence[NoticeImage]
    ) -> tuple[list[tuple[str, bytes]], list[int], bool, bool]:
        """(이미지 바이트 목록, 원본 이미지 인덱스 목록, 모든 이미지 정상 여부, 예절 제한 여부)."""
        image_payloads: list[tuple[str, bytes]] = []
        sent_indices: list[int] = []
        total_bytes = 0
        all_ok = True

        order = list(range(len(images)))
        if len(images) > MAX_ANALYZER_IMAGES:  # 다 보내지 못하니 포스터라고 이름 붙은 것부터
            order.sort(key=lambda i: not says_poster(images[i].alt))
        for img_idx in order:
            img = images[img_idx]
            if len(image_payloads) >= MAX_ANALYZER_IMAGES:
                break
            if total_bytes >= MAX_NOTICE_IMAGE_TOTAL_BYTES:
                break
            try:
                safe_img_url = self._guard.validate(img.source_url, asset=True)
            except (UnsafeUrlError, ValueError):
                # 허용되지 않은 호스트(unsafe_url)는 재시도해도 소용없으므로 실패로 세지 않는다.
                continue

            cached = self._image_cache.get(safe_img_url)
            if cached is not None:
                raw_bytes, _cached_mime = cached
                del cached
                if len(raw_bytes) > MAX_IMAGE_BYTES:
                    del raw_bytes
                    all_ok = False
                    continue
                if total_bytes + len(raw_bytes) > MAX_NOTICE_IMAGE_TOTAL_BYTES:
                    del raw_bytes
                    break
                mime = detect_image_mime(raw_bytes)
                if mime:
                    total_bytes += len(raw_bytes)
                    image_payloads.append((mime, raw_bytes))
                    sent_indices.append(img_idx)
                    del raw_bytes
                    continue
                del raw_bytes

            img_res = self._stream_get(
                download_url(safe_img_url),
                asset=True,
                max_bytes=MAX_IMAGE_DOWNLOAD_BYTES,
                bypass_interval=True,
            )
            if img_res.status == "politeness":
                image_payloads.clear()
                return [], [], False, True
            if img_res.status != "ok":
                if img_res.reason not in PERMANENT_ASSET_FAILURES:
                    all_ok = False
                continue
            raw_bytes = unpack(safe_img_url, img_res.content)
            img_res.content = b""
            mime = detect_image_mime(raw_bytes)
            if not mime:
                del raw_bytes
                all_ok = False
                continue
            fitted = self._keep_image(safe_img_url, raw_bytes)
            del raw_bytes
            if fitted is None:  # 다시 받아도 줄일 수 없는 그림이다
                continue
            raw_bytes = fitted
            mime = detect_image_mime(raw_bytes) or mime
            if total_bytes + len(raw_bytes) > MAX_NOTICE_IMAGE_TOTAL_BYTES:
                del raw_bytes
                break
            total_bytes += len(raw_bytes)
            image_payloads.append((mime, raw_bytes))
            sent_indices.append(img_idx)
            del raw_bytes

        return image_payloads, sent_indices, all_ok, False

    def _mark_cover(
        self,
        images: Sequence[NoticeImage],
        sent_indices: Sequence[int],
        poster_index: int,
        *,
        existing: Sequence[NoticeImage] = (),
    ) -> tuple[NoticeImage, ...]:
        """분석기가 고른 순서(poster_index)를 공지 전체 이미지 순서로 바꿔 표지를 적는다."""
        kept = _keep_posters(images, existing)
        if kept is not None:
            return kept
        chosen = sent_indices[poster_index] if 0 <= poster_index < len(sent_indices) else -1
        return self._covers.mark(images, chosen)

    def _find_cover(self, images: tuple[NoticeImage, ...]) -> tuple[tuple[NoticeImage, ...], str]:
        """글이 그대로인 공지에 표지가 없으면 그림만 마저 받아 고른다. AI는 부르지 않는다.

        둘째는 다 받지 못한 까닭이다. 다 받았으면 빈 글자다.
        """
        if not images or any(img.is_poster for img in images):
            return images, ""
        payloads, _, complete, throttled = self._collect_analyzer_images(images)
        payloads.clear()
        if throttled:
            return images, "asset_politeness_throttled"
        marked = self._covers.mark(images)
        found = complete or any(img.is_poster for img in marked)
        return marked, "" if found else "cover_incomplete"

    def _can_call_ai_for_hash(
        self,
        state: NoticeSyncState,
        content_hash: str,
        now_utc: datetime,
        *,
        ignore_cooldown: bool = False,
    ) -> bool:
        if not content_hash:
            return True
        if state.ai_attempt_hash != content_hash:
            return True
        if state.ai_succeeded:
            return False
        if state.ai_attempts >= MAX_AI_ATTEMPTS_PER_HASH:
            return False
        if not ignore_cooldown:
            last_dt = parse_iso_utc(state.last_ai_attempt_at)
            if last_dt is not None and (now_utc - last_dt) < AI_RETRY_COOLDOWN:
                return False
        return True

    @staticmethod
    def _rest_after_broken_assets(state: NoticeSyncState, now_utc: datetime) -> None:
        """자료를 못 받은 공지가 쉴 때. 여러 번이면 한 주를 쉬고 한 번씩 다시 본다.

        새 글은 여러 번 해도 안 되면 하루 뒤부터 급하지 않은 일로 넘겨 하루 몫 안에서만 받는다.
        """
        tired = state.asset_retries >= MAX_ASSET_RETRIES
        rest = timedelta(hours=6 * state.asset_retries)
        if tired:
            rest = LONG_REST if state.reread_can_wait else timedelta(days=1)
            state.reread_can_wait = True
        state.asset_retries = min(state.asset_retries, MAX_ASSET_RETRIES - 1)
        state.next_attempt_at = (now_utc + rest).isoformat(timespec="seconds")

    @staticmethod
    def _rest_after_failed_ai(state: NoticeSyncState, now_utc: datetime) -> None:
        """AI가 못 읽은 공지가 쉴 때. AI가 며칠 멈춰도 돌아오면 읽어야 한다."""
        tired = state.ai_attempts >= MAX_AI_ATTEMPTS_PER_HASH
        state.ai_attempts = min(state.ai_attempts, MAX_AI_ATTEMPTS_PER_HASH - 1)
        rest = LONG_REST if tired else AI_RETRY_COOLDOWN
        state.next_attempt_at = (now_utc + rest).isoformat(timespec="seconds")

    def _begin_ai_attempt_prewrite(
        self, state: NoticeSyncState, content_hash: str, now_utc: datetime, now_iso: str
    ) -> None:
        """AI 호출 직전에 DB에 시도 기록을 먼저 남겨 비정상 종료 시 무한 반복을 막는다."""
        if state.ai_attempt_hash != content_hash:
            state.ai_attempt_hash = content_hash
            state.ai_attempts = 1
            state.ai_succeeded = False
        else:
            state.ai_attempts += 1
        state.last_ai_attempt_at = now_iso
        state.next_attempt_at = (now_utc + AI_RETRY_COOLDOWN).isoformat(timespec="seconds")
        self._save_sync_state(state, now_iso)

    def _save_full_attachment_cache(
        self,
        *,
        content_hash: str,
        source: str,
        files: AttachmentsRead,
        atts_complete: bool,
    ) -> None:
        if not content_hash:
            return
        kept = [f for f in files.files if f.text]
        payload: dict[str, object] = {
            "source": source,
            "attachment_texts": [[f.name, self._redactor.redact(f.text)] for f in kept],
            "attachment_ids": [f.id for f in kept],
            "attachment_states": dict(files.states),
            "full_attachments_complete": bool(atts_complete),
            "reader": READER_EDITION,
        }
        self._notice_repo.save_cached_analysis(content_hash, source, payload)

    def _load_full_attachments_for_reanalysis(
        self, notice: Notice, content_hash: str
    ) -> AttachmentsRead:
        """다시 읽을 때 쓸 첨부 전문. 받아 둔 것이 있으면 학교에 다시 묻지 않는다."""
        chosen = self._desk.chosen(notice.attachments)
        texts, states = self._kept_attachment_texts(content_hash)
        if all(a.id in states for a in chosen):  # 비었거나 잠긴 파일도 다시 받을 것이 없다
            files = [FileText(a.id, a.filename, texts[a.id]) for a in chosen if a.id in texts]
            return AttachmentsRead(files=files, states=states)
        found = self._desk.read(notice.attachments)
        # 그림으로 읽은 첨부는 글로 남길 수 없어 다음에도 다시 받는다
        if found.is_complete and not found.pictures and content_hash:
            self._save_full_attachment_cache(
                content_hash=content_hash,
                source=notice.analysis_source,
                files=found,
                atts_complete=True,
            )
        return found

    def _kept_attachment_texts(self, content_hash: str) -> tuple[dict[str, str], dict[str, str]]:
        """(첨부 번호마다 글, 첨부 번호마다 읽은 상태). 앞 판으로 바꾼 글은 쓰지 않는다."""
        kept = self._notice_repo.get_cached_analysis(content_hash) if content_hash else None
        if (
            not isinstance(kept, dict)
            or kept.get("full_attachments_complete") is not True
            or kept.get("reader") != READER_EDITION
        ):
            return {}, {}
        pairs, ids = kept.get("attachment_texts") or (), kept.get("attachment_ids") or ()
        if len(pairs) != len(ids):
            return {}, {}
        texts = {str(i): str(p[1]) for i, p in zip(ids, pairs, strict=True) if p[1]}
        return texts, {str(k): str(v) for k, v in (kept.get("attachment_states") or {}).items()}

    def _resolve_purpose(
        self, analysis: AnalysisResult, board_label: str, category_hint: str = ""
    ) -> NoticePurpose:
        purpose = analysis.purpose
        if purpose == NoticePurpose.LIFE and ("장학" in category_hint or "장학" in board_label):
            return NoticePurpose.MONEY
        return purpose

    @staticmethod
    def _still_written(
        existing: Notice, source_text: str, same_images: bool, saw_everything: bool
    ) -> Notice:
        """고친 원문에도 적힌 마감과 금액만 남긴다. AI가 빠뜨린 것과 학교가 지운 것을 가른다.

        못 읽은 첨부가 있으면, 예전 본문에 있다가 이번에 빠진 것만 학교가 지운 것으로 본다.
        """
        before = f"{existing.title}\n{existing.body_text}"

        def deadline_stays(d: DeadlineSpec) -> bool:
            if d.from_image:
                return same_images or not saw_everything
            if date_appears_in_text(d.day_in_text, source_text):
                return True
            return not saw_everything and not date_appears_in_text(d.day_in_text, before)

        amount = existing.benefit_text
        amount_stays = (
            bool(same_images and existing.images)
            or amount_appears_in_text(amount, source_text)
            or (not saw_everything and not amount_appears_in_text(amount, before))
        )
        return replace(
            existing,
            deadlines=tuple(d for d in existing.deadlines if deadline_stays(d)),
            benefit_text=amount if amount_stays else "",
        )

    @staticmethod
    def _with_unseen(
        found: tuple[DeadlineSpec, ...], existing: Notice, source_text: str
    ) -> tuple[DeadlineSpec, ...]:
        """이번에 못 읽은 첨부에서 예전에 읽은 마감은 새로 찾은 것에 보태 남긴다."""
        days = {d.ends_at[:10] for d in found}
        unseen = tuple(
            d
            for d in existing.deadlines
            if not d.from_image
            and d.ends_at[:10] not in days
            and not date_appears_in_text(d.day_in_text, source_text)
        )
        return (*found, *unseen)

    def _apply_overwrite_guard(
        self,
        *,
        existing: Notice | None,
        analysis: AnalysisResult,
        content_changed: bool,
        all_assets_read: bool,
        assets_recovered: bool = False,
        is_ai_upgrade: bool = False,
        source_text: str = "",
        same_images: bool = True,
        saw_everything: bool = False,
    ) -> tuple[tuple, str, EligibilityCriteria, tuple[str, ...]]:
        """빈 결과·자산 읽기 실패·AI->rule 폴백 시 기존 마감·금액·자격·주제어를 지우지 않는다."""
        new_deadlines = analysis.deadlines
        new_benefit = analysis.benefit_text
        new_elig = analysis.eligibility
        new_topics = tuple(str(t) for t in analysis.topics if str(t).strip())

        if existing is None or analysis.checked:  # 검수한 답은 빈 칸도 답이다
            return new_deadlines, new_benefit, new_elig, new_topics
        if not content_changed:
            new_deadlines = keep_as_deadlines(new_deadlines, existing.deadlines)

        if source_text:
            # 고친 원문에서 사라진 조건과 끝났다는 말은 이번에 AI가 못 읽었어도 지운다
            still = still_quoted(
                existing.eligibility,
                source_text,
                before=f"{existing.title}\n{existing.body_text}",
                saw_everything=saw_everything,
            )
            existing = replace(existing, eligibility=still)

        existing_was_ai = is_ai_analysis_source(existing.analysis_source)
        fell_back_to_rule = existing_was_ai and analysis.source == "rule"
        if fell_back_to_rule:
            return (
                existing.deadlines,
                existing.benefit_text,
                existing.eligibility,
                existing.topics,
            )

        if is_ai_upgrade:
            can_replace = analysis.source != "rule" and all_assets_read
        else:
            can_replace = all_assets_read and (content_changed or assets_recovered)

        if is_ai_upgrade and can_replace and not existing_was_ai:
            # 규칙이 잘못 읽은 날짜를 AI가 없다고 해도 남겨 두지 않는다
            return new_deadlines, new_benefit, new_elig, new_topics

        if source_text and can_replace and analysis.source != "rule":
            existing = self._still_written(existing, source_text, same_images, saw_everything)
            if new_deadlines and not saw_everything:
                new_deadlines = self._with_unseen(new_deadlines, existing, source_text)

        if existing.deadlines:
            final_deadlines = (
                new_deadlines if (can_replace and bool(new_deadlines)) else existing.deadlines
            )
        else:
            final_deadlines = new_deadlines

        if existing.benefit_text:
            has_valid_deadline_result = bool(new_deadlines) or not existing.deadlines
            final_benefit = (
                new_benefit
                if (can_replace and has_valid_deadline_result and bool(new_benefit))
                else existing.benefit_text
            )
        else:
            final_benefit = new_benefit

        if can_replace and new_elig.quoted:
            final_elig = new_elig.filled_from(existing.eligibility)
        elif existing.eligibility.is_empty or (can_replace and not new_elig.is_empty):
            final_elig = new_elig
        else:
            final_elig = existing.eligibility

        if existing.topics:
            final_topics = new_topics if (can_replace and bool(new_topics)) else existing.topics
        else:
            final_topics = new_topics

        return final_deadlines, final_benefit, final_elig, final_topics

    def _reanalyze_notice_with_ai(
        self,
        existing: Notice,
        *,
        now_utc: datetime,
        now_iso: str,
    ) -> str:
        """기존 rule/AI-실패 공지 1건을 AI로 재분석한다. ('ok' | 'ai_failed' | 'skipped')"""
        cleaned_title = clean_notice_title(existing.title) or existing.title
        content_hash = existing.content_hash or compute_notice_content_hash(
            cleaned_title, existing.body_text, existing.attachments, existing.images
        )
        state = self._get_sync_state(existing.id)
        if not self._can_call_ai_for_hash(state, content_hash, now_utc):
            return "skipped"

        files = self._load_full_attachments_for_reanalysis(existing, content_hash)
        if files.is_put_off:
            return "skipped"

        (
            image_payloads,
            sent_image_indices,
            imgs_ok,
            img_throttled,
        ) = self._collect_analyzer_images(existing.images)
        if img_throttled:
            return "skipped"

        all_assets_read = files.is_complete and imgs_ok
        if not all_assets_read:
            state.assets_complete = False
            if state.asset_retry_hash == content_hash:
                state.asset_retries += 1
            else:
                state.asset_retry_hash = content_hash
                state.asset_retries = 1
            self._rest_after_broken_assets(state, now_utc)
            state.last_error = "incomplete_assets_on_reanalysis"
            self._save_sync_state(state, now_iso)
            image_payloads.clear()
            return "skipped"

        page_text = self._text_for_ai(self._notice_repo.body(existing.id))
        source_text = "\n".join(
            (cleaned_title, existing.body_text, page_text, *(t for _, t in files.texts))
        )
        saw_everything = files.saw_all(existing.attachments) and len(image_payloads) == len(
            existing.images
        )
        state.last_error = "ai_in_progress"
        self._begin_ai_attempt_prewrite(state, content_hash, now_utc, now_iso)
        asked_for = self._log.of(existing.id).asked_for
        try:
            analysis = self._analyzer.analyze(
                title=cleaned_title,
                body_text=page_text or existing.body_text,
                board_label=existing.board_label,
                department=existing.department,
                posted_at=existing.posted_at,
                attachment_texts=files.told(existing.attachments),
                images=[*image_payloads, *files.pictures],
                earlier=EarlierReading.of(existing),
                mark=self._mark_of(existing, page_text),
                **({"only_ready": True} if asked_for == "fix" else {}),
            )
        except NoReadyAnswerError as refused:
            state.ai_succeeded = is_ai_analysis_source(existing.analysis_source)
            state.ai_attempts, state.next_attempt_at, state.last_error = 0, "", ""
            self._save_sync_state(state, now_iso)
            self._log.refuse(existing.id, refused.answer_id, refused.why)
            return "refused"
        finally:
            files.pictures.clear()
            image_payloads.clear()

        if bool(getattr(analysis, "is_spam", False)):
            state.ai_succeeded = True
            state.assets_complete = True
            state.last_analyzed_hash = content_hash
            state.next_attempt_at = ""
            state.last_error = ""
            self._save_sync_state(state, now_iso)
            self._save_one_notice(
                self._make_spam_notice(
                    existing,
                    title=cleaned_title,
                    content_hash=content_hash,
                    now_iso=now_iso,
                )
            )
            return "ok"

        ai_succeeded = analysis.source != "rule"
        state.last_analyzed_hash = content_hash
        state.assets_complete = True
        state.reread_can_wait = state.needs_reread and state.reread_can_wait
        state.asset_retries = 0
        state.asset_retry_hash = ""
        if ai_succeeded:
            state.ai_succeeded = True
            state.next_attempt_at = ""
            state.last_error = ""
        else:
            state.ai_succeeded = False
            state.last_error = "ai_fell_back_to_rule"
            self._rest_after_failed_ai(state, now_utc)
        self._save_sync_state(state, now_iso)

        deadlines, benefit_text, eligibility, topics = self._apply_overwrite_guard(
            existing=existing,
            analysis=analysis,
            content_changed=False,
            all_assets_read=True,
            is_ai_upgrade=True,
            source_text=source_text,
            saw_everything=saw_everything and analysis.saw_every_image,
        )
        marked_images = self._mark_cover(
            existing.images,
            sent_image_indices,
            analysis.poster_index,
            existing=() if ai_succeeded else existing.images,
        )
        final_source = (
            analysis.source
            if ai_succeeded
            else (
                existing.analysis_source
                if is_ai_analysis_source(existing.analysis_source)
                else "rule"
            )
        )
        purpose = (
            self._resolve_purpose(analysis, existing.board_label)
            if ai_succeeded
            else existing.purpose
        )

        if ai_succeeded and (asked_for or analysis.read_by == "fix"):
            self._log.keep(existing.id)
        self._save_one_notice(
            Notice(
                id=existing.id,
                source_board=existing.source_board,
                board_label=existing.board_label,
                department=existing.department,
                college=existing.college,
                title=cleaned_title,
                summary=analysis.summary
                if (ai_succeeded and analysis.summary)
                else existing.summary,
                body_text=existing.body_text,
                source_url=existing.source_url,
                posted_at=existing.posted_at,
                updated_at=existing.updated_at,
                purpose=purpose,
                benefit_text=benefit_text,
                apply_method=(
                    analysis.apply_method
                    if (ai_succeeded and (analysis.apply_method or analysis.checked))
                    else existing.apply_method
                ),
                apply_url=(
                    analysis.apply_url
                    if (ai_succeeded and analysis.apply_url)
                    else existing.apply_url
                ),
                eligibility=eligibility,
                deadlines=deadlines,
                attachments=files.marked(existing.attachments),
                images=marked_images,
                merged_sources=existing.merged_sources,
                confidence=analysis.confidence if ai_succeeded else existing.confidence,
                is_pinned=existing.is_pinned,
                is_sample=False,
                topics=topics,
                content_hash=content_hash,
                analysis_source=final_source,
                fetched_at=now_iso,
                detail_fetched=True,
            ),
            may_erase=True,  # 남길 것은 위에서 이미 골랐다
        )
        if ai_succeeded:
            self._log.note(existing.id, analysis.read_by or "ai", now_iso, analysis.answer_id)
        if self.corrections is not None:  # 원문은 그대로인데 우리가 달리 읽었다
            self.corrections.settle_days(existing)
        return "ok" if ai_succeeded else "ai_failed"

    def _process_single_detail(
        self,
        target: Notice,
        *,
        was_detailed: bool,
        category_hint: str,
        now_utc: datetime,
        now_iso: str,
        ai_circuit_open: bool,
    ) -> tuple[bool, bool]:
        """공지 1건의 상세·자산을 분석 후 즉시 저장한다. (성공 여부, AI 실패 여부)."""
        if self._ai_enabled and ai_circuit_open:
            return False, False

        state = self._get_sync_state(target.id)
        prev_attempt_count = state.attempt_count
        prev_next_attempt = state.next_attempt_at
        prev_assets_complete = state.assets_complete
        was_gone = state.last_error == "gone"

        # 처리하기 전에 DB에 시도를 먼저 기록해 비정상 종료 시 같은 공지에서 반복 죽지 않게 한다.
        state.attempt_count = prev_attempt_count + 1
        state.next_attempt_at = (now_utc + timedelta(hours=6)).isoformat(timespec="seconds")
        state.last_error = "in_progress"
        self._save_sync_state(state, now_iso)

        d_res, parsed = self._read_original(target)
        if d_res.status == "politeness":
            state.attempt_count = prev_attempt_count
            state.next_attempt_at = prev_next_attempt
            state.last_error = f"politeness:{d_res.reason}"
            self._save_sync_state(state, now_iso)
            return False, False

        if d_res.status == "http_403":
            days_delay = min(7, 2 ** max(0, state.attempt_count - 1))
            state.attempt_count = min(state.attempt_count, MAX_DETAIL_ATTEMPTS - 1)
            state.next_attempt_at = (now_utc + timedelta(days=days_delay)).isoformat(
                timespec="seconds"
            )
            state.last_error = "http_403"
            self._save_sync_state(state, now_iso)
            return False, False

        if was_gone and target.is_ad and d_res.reason != "gone":
            if parsed is not None and (
                parsed.body_text.strip()
                or parsed.images
                or parsed.attachments
                or parsed.only_images
            ):
                self._put_back(target, now_iso)
                return True, False
            # 서버가 잠깐 아픈 날이었다. 내린 까닭을 잊지 않아야 다음 주에 또 본다
            state.attempt_count = prev_attempt_count
            state.last_error = "gone"
            state.next_attempt_at = (now_utc + GONE_REST).isoformat(timespec="seconds")
            self._save_sync_state(state, now_iso)
            return False, False

        if d_res.reason == "gone":
            times = min(prev_attempt_count + 1, MAX_DETAIL_ATTEMPTS - 1) if was_gone else 1
            if times >= GONE_TIMES and not self._surely_gone(target, now_utc):
                times = GONE_TIMES - 1
            state.attempt_count = times
            state.last_error = "gone"
            taken_down = times >= GONE_TIMES
            rest = LONG_REST if taken_down else GONE_REST
            state.next_attempt_at = (now_utc + rest).isoformat(timespec="seconds")
            self._save_sync_state(state, now_iso)
            if taken_down and not target.is_ad:
                print(f"[sync] {target.id} 원문이 지워져 내린다", flush=True)
                self._save_one_notice(self._make_spam_notice(target, now_iso=now_iso))
            return False, False
        if parsed is not None:
            self._opened_at[self._guard.server_group(target.source_url)] = now_utc

        if parsed is None:
            # 학교 서버가 며칠 멈춰도 돌아오면 읽는다. 횟수를 다 쓰면 다시 보지 않으므로 하나 남긴다
            state.attempt_count = min(state.attempt_count, MAX_DETAIL_ATTEMPTS - 1)
            hours_delay = min(24, 2 * max(1, state.attempt_count))
            state.next_attempt_at = (now_utc + timedelta(hours=hours_delay)).isoformat(
                timespec="seconds"
            )
            state.last_error = d_res.reason or "detail_fetch_failed"
            self._save_sync_state(state, now_iso)
            return False, False

        # 점검 화면(200) 등 본문·이미지·첨부가 모두 비었으면 실패로 보고 기존 본문·자격은 유지한다.
        if not (
            parsed.body_text.strip() or parsed.images or parsed.attachments or parsed.only_images
        ):
            state.attempt_count = min(state.attempt_count, MAX_DETAIL_ATTEMPTS - 1)
            state.next_attempt_at = next_kst_day_start_utc_iso(now_utc)
            state.last_error = "empty_detail"
            self._save_sync_state(state, now_iso)
            return False, False

        existing_detailed = target if was_detailed else None
        cleaned_title = clean_notice_title(target.title) or target.title
        posted_at = target.posted_at or parsed.posted_at
        updated_at = target.updated_at or posted_at
        new_hash = compute_notice_content_hash(
            cleaned_title, parsed.body_text, parsed.attachments, parsed.images
        )
        prev_hash = (
            existing_detailed.content_hash
            if existing_detailed is not None and existing_detailed.content_hash
            else ""
        )
        content_changed = (
            existing_detailed is None
            or (new_hash != prev_hash)
            or bool(state.needs_reread and state.last_analyzed_hash != new_hash)
        )

        # 본문/자산 해시가 그대로이고 미처리 수정도 없으며 자료도 모두 읽었으면 재분석하지 않는다.
        if (
            existing_detailed is not None
            and not content_changed
            and state.assets_complete
            and (not state.needs_reread or state.last_analyzed_hash == new_hash)
        ):
            images, missed = self._find_cover(existing_detailed.images)
            self._save_one_notice(
                replace(
                    existing_detailed,
                    title=cleaned_title,
                    posted_at=posted_at or existing_detailed.posted_at,
                    updated_at=updated_at or existing_detailed.updated_at,
                    is_pinned=target.is_pinned,
                    images=images,
                    content_hash=new_hash,
                    fetched_at=now_iso,
                    detail_fetched=True,
                )
            )
            self._notice_repo.save_body(target.id, parsed.page)
            # 공지를 저장한 뒤에 끝났다고 적는다. 그림이 막혔으면 표지를 다시 찾게 남긴다
            state.last_analyzed_hash = new_hash
            state.last_error = missed
            if missed == "asset_politeness_throttled":
                state.needs_reread = state.reread_can_wait = True
                state.attempt_count = prev_attempt_count
                in_an_hour = (now_utc + timedelta(hours=1)).isoformat(timespec="seconds")
                state.next_attempt_at = self._when_to_ask_again(now_utc, in_an_hour)
            elif missed and state.attempt_count < MAX_DETAIL_ATTEMPTS:
                # next_attempt_at은 위에서 여섯 시간 뒤로 적었다
                state.needs_reread = state.reread_can_wait = True
            else:
                state.needs_reread = state.reread_can_wait = False
                state.attempt_count = 0
                state.next_attempt_at = ""
            self._save_sync_state(state, now_iso)
            return True, False

        files = self._desk.read(parsed.attachments)
        updated_atts = files.marked(parsed.attachments)
        image_payloads: list[tuple[str, bytes]] = []
        sent_image_indices: list[int] = []
        all_assets_read, politeness_throttled = False, files.is_put_off
        if not politeness_throttled:
            image_payloads, sent_image_indices, images_ok, politeness_throttled = (
                self._collect_analyzer_images(parsed.images)
            )
            all_assets_read = files.is_complete and images_ok

        # 간격·하루 한도로 자산을 못 받았으면 AI를 부르지 않고 대기 상태로 남긴다.
        if politeness_throttled:
            state.attempt_count = prev_attempt_count
            state.next_attempt_at = self._when_to_ask_again(now_utc, "")
            state.last_error = "asset_politeness_throttled"
            self._save_sync_state(state, now_iso)
            return False, False

        # 자산 재시도가 여전히 실패했고 이미 분석한 해시면 AI 중복 호출을 막는다.
        if (
            existing_detailed is not None
            and not all_assets_read
            and state.last_analyzed_hash == new_hash
        ):
            if state.asset_retry_hash == new_hash:
                state.asset_retries += 1
            else:
                state.asset_retry_hash = new_hash
                state.asset_retries = 1
            state.assets_complete = False
            self._rest_after_broken_assets(state, now_utc)
            state.last_error = "asset_retry_still_broken"
            self._save_sync_state(state, now_iso)
            image_payloads.clear()
            return False, False

        assets_recovered = (
            existing_detailed is not None and (not prev_assets_complete) and all_assets_read
        )
        can_call_ai = self._can_call_ai_for_hash(
            state, new_hash, now_utc, ignore_cooldown=assets_recovered
        )
        will_call_ai = self._ai_ready and can_call_ai
        if self._ai_enabled and not can_call_ai:
            state.attempt_count = prev_attempt_count
            last_dt = parse_iso_utc(state.last_ai_attempt_at)
            if state.ai_succeeded or state.ai_attempts >= MAX_AI_ATTEMPTS_PER_HASH:
                state.next_attempt_at = (now_utc + LONG_REST).isoformat(timespec="seconds")
            elif last_dt is not None:
                state.next_attempt_at = (last_dt + AI_RETRY_COOLDOWN).isoformat(timespec="seconds")
            else:
                state.next_attempt_at = prev_next_attempt
            state.last_error = "ai_cooldown"
            self._save_sync_state(state, now_iso)
            image_payloads.clear()
            return False, False

        if will_call_ai:
            self._begin_ai_attempt_prewrite(state, new_hash, now_utc, now_iso)
        elif self._ai_enabled and state.ai_attempt_hash != new_hash:
            state.ai_attempt_hash = new_hash
            state.ai_attempts = 0
            state.ai_succeeded = False
            state.last_ai_attempt_at = ""

        page_text = self._text_for_ai(parsed.page)
        source_text = "\n".join(
            (cleaned_title, parsed.body_text, page_text, *(t for _, t in files.texts))
        )
        saw_everything = files.saw_all(parsed.attachments) and len(image_payloads) == len(
            parsed.images
        )
        try:
            analysis = self._analyzer.analyze(
                title=cleaned_title,
                body_text=page_text or parsed.body_text,
                board_label=target.board_label,
                department=target.department,
                posted_at=posted_at,
                attachment_texts=files.told(parsed.attachments),
                images=[*image_payloads, *files.pictures],
                # 내용이 바뀐 글에는 미리 읽은 답을 쓰지 않는다. 표시가 없던 글만 견줘 본다
                mark="" if prev_hash else self._mark_of(parsed, page_text),
            )
            # 글자를 하나도 꺼내지 못했어도 모두 받아 보았으면 끝까지 보았다고 적는다
            if not files.pictures and (files.texts or (parsed.attachments and all_assets_read)):
                self._save_full_attachment_cache(
                    content_hash=new_hash,
                    source=analysis.source,
                    files=files,
                    atts_complete=all_assets_read,
                )
        finally:
            files.pictures.clear()
            image_payloads.clear()

        if bool(getattr(analysis, "is_spam", False)):
            state.attempt_count = 0
            state.needs_reread = False
            state.assets_complete = True
            state.last_analyzed_hash = new_hash
            state.ai_succeeded = True
            state.next_attempt_at = ""
            state.last_error = ""
            self._save_sync_state(state, now_iso)
            self._save_one_notice(
                self._make_spam_notice(
                    target,
                    title=cleaned_title,
                    content_hash=new_hash,
                    now_iso=now_iso,
                )
            )
            return True, False

        ai_failed = bool(will_call_ai and analysis.source == "rule")
        state.attempt_count = 0
        state.last_analyzed_hash = new_hash
        if not ai_failed:
            state.needs_reread = False

        if all_assets_read:
            state.assets_complete = True
            state.reread_can_wait = False
            state.asset_retries = 0
            state.asset_retry_hash = ""
        else:
            state.assets_complete = False
            if state.asset_retry_hash == new_hash:
                state.asset_retries += 1
            else:
                state.asset_retry_hash = new_hash
                state.asset_retries = 1

        if will_call_ai:
            if not ai_failed and all_assets_read:
                state.ai_succeeded = True
            elif not ai_failed and not all_assets_read:
                # 자산이 복구되면 완전한 자료로 다시 분석할 수 있게 열어 둔다.
                state.ai_succeeded = False
            else:
                state.ai_succeeded = False

        if not all_assets_read:
            self._rest_after_broken_assets(state, now_utc)
            state.last_error = "incomplete_assets"
        elif ai_failed:
            self._rest_after_failed_ai(state, now_utc)
            state.last_error = "ai_fell_back_to_rule"
        else:
            state.next_attempt_at = ""
            state.last_error = ""
        self._save_sync_state(state, now_iso)

        deadlines, benefit_text, eligibility, topics = self._apply_overwrite_guard(
            existing=existing_detailed,
            analysis=analysis,
            content_changed=content_changed,
            all_assets_read=all_assets_read,
            assets_recovered=assets_recovered,
            source_text=source_text if content_changed else "",
            same_images=existing_detailed is not None
            and {i.source_url for i in existing_detailed.images}
            == {i.source_url for i in parsed.images},
            saw_everything=saw_everything and analysis.saw_every_image,
        )
        fell_back_from_ai = (
            existing_detailed is not None
            and is_ai_analysis_source(existing_detailed.analysis_source)
            and analysis.source == "rule"
        )
        marked_images = self._mark_cover(
            parsed.images,
            sent_image_indices,
            analysis.poster_index,
            existing=existing_detailed.images if existing_detailed and fell_back_from_ai else (),
        )
        purpose = self._resolve_purpose(analysis, target.board_label, category_hint)
        if fell_back_from_ai and existing_detailed is not None:
            final_source = existing_detailed.analysis_source
            purpose = existing_detailed.purpose
        else:
            final_source = analysis.source

        final_body = parsed.body_text or (existing_detailed.body_text if existing_detailed else "")
        if self._log.of(target.id).asked_for:
            self._log.keep(target.id)
        elif content_changed:  # 옛 원문에 맞춘 값으로는 돌아가지 않는다
            self._log.drop_kept(target.id)

        self._save_one_notice(
            Notice(
                id=target.id,
                source_board=target.source_board,
                board_label=target.board_label,
                department=target.department,
                college=target.college,
                title=cleaned_title,
                summary=analysis.summary
                or (existing_detailed.summary if existing_detailed else ""),
                body_text=final_body,
                source_url=target.source_url,
                posted_at=posted_at,
                updated_at=updated_at,
                purpose=purpose,
                benefit_text=benefit_text,
                apply_method=analysis.apply_method
                or (
                    existing_detailed.apply_method
                    if existing_detailed and not analysis.checked
                    else ""
                ),
                apply_url=analysis.apply_url or target.source_url,
                eligibility=eligibility,
                deadlines=deadlines,
                attachments=updated_atts,
                images=marked_images,
                merged_sources=existing_detailed.merged_sources if existing_detailed else (),
                confidence=analysis.confidence,
                is_pinned=target.is_pinned,
                is_sample=False,
                topics=topics,
                content_hash=new_hash,
                analysis_source=final_source,
                fetched_at=now_iso,
                detail_fetched=True,
            ),
            may_erase=True,  # 남길 것은 위에서 이미 골랐다
        )
        self._notice_repo.save_body(target.id, parsed.page)
        if not fell_back_from_ai:
            read_by = "rule" if analysis.source == "rule" else analysis.read_by or "ai"
            self._log.note(target.id, read_by, now_iso, analysis.answer_id)
        return True, ai_failed

    def _list_pending_candidates(self, limit: int, now_iso: str) -> list[Notice]:
        lister = getattr(self._notice_repo, "list_pending_details", None)
        if callable(lister):
            try:
                raw_pending = list(
                    lister(limit=limit, now_iso=now_iso, max_attempts=MAX_DETAIL_ATTEMPTS)
                )
            except TypeError:
                raw_pending = list(lister(limit=limit))
        else:
            raw_pending = [
                n
                for n in self._notice_repo.list_all(include_sample=False)
                if not n.detail_fetched and n.analysis_source != "spam"
            ]
            raw_pending.sort(key=lambda n: (n.posted_at, n.id), reverse=True)

        out: list[Notice] = []
        for n in raw_pending:
            if looks_like_ad(n.title):
                continue
            st = self._get_sync_state(n.id)
            if st.attempt_count >= MAX_DETAIL_ATTEMPTS:
                continue
            if st.next_attempt_at and st.next_attempt_at > now_iso:
                continue
            out.append(n)
            if len(out) >= limit:
                break
        return out

    def _list_reread_candidates(self, limit: int, now_iso: str) -> list[Notice]:
        lister = getattr(self._notice_repo, "list_reread_notices", None)
        if callable(lister):
            return [
                n
                for n in lister(now_iso=now_iso, max_attempts=MAX_DETAIL_ATTEMPTS, limit=limit)
                if not looks_like_ad(n.title)
            ]
        out: list[Notice] = []
        for n in self._notice_repo.list_all(include_sample=False):
            if not n.detail_fetched or n.analysis_source == "spam" or looks_like_ad(n.title):
                continue
            st = self._get_sync_state(n.id)
            if st.needs_reread and st.attempt_count < MAX_DETAIL_ATTEMPTS:
                if not st.next_attempt_at or st.next_attempt_at <= now_iso:
                    out.append(n)
        out.sort(key=lambda n: (n.updated_at or n.posted_at, n.id), reverse=True)
        return out[:limit]

    def _list_incomplete_asset_candidates(self, limit: int, now_iso: str) -> list[Notice]:
        lister = getattr(self._notice_repo, "list_incomplete_asset_notices", None)
        if callable(lister):
            return [
                n
                for n in lister(now_iso=now_iso, max_retries=MAX_ASSET_RETRIES, limit=limit)
                if not looks_like_ad(n.title)
            ]
        out: list[Notice] = []
        for n in self._notice_repo.list_all(include_sample=False):
            if not n.detail_fetched or n.analysis_source == "spam" or looks_like_ad(n.title):
                continue
            st = self._get_sync_state(n.id)
            if (
                not st.assets_complete
                and not st.needs_reread
                and st.asset_retries < MAX_ASSET_RETRIES
                and st.last_error != "incomplete_assets_on_reanalysis"
            ):
                if not st.next_attempt_at or st.next_attempt_at <= now_iso:
                    out.append(n)
        out.sort(key=lambda n: (n.posted_at, n.id), reverse=True)
        return out[:limit]

    def _list_ai_reanalysis_candidates(
        self, limit: int, now_utc: datetime, now_iso: str, since: str = ""
    ) -> list[Notice]:
        lister = getattr(self._notice_repo, "list_ai_retry_candidates", None)
        if callable(lister):
            raw = list(
                lister(
                    now_iso=now_iso,
                    max_ai_attempts=MAX_AI_ATTEMPTS_PER_HASH,
                    limit=limit * 3,
                    since=since,
                )
            )
        else:
            raw = [
                n
                for n in self._notice_repo.list_all(include_sample=False)
                if n.detail_fetched and n.analysis_source != "spam" and n.posted_at >= since
            ]
            raw.sort(key=lambda n: (n.posted_at, n.id), reverse=True)

        older = [n for i in self._older_ready if (n := self._notice_repo.get_by_id(i))]
        out: list[Notice] = []
        for n in (*older, *raw):
            if looks_like_ad(n.title):
                continue
            eff_hash = n.content_hash or compute_notice_content_hash(
                n.title, n.body_text, n.attachments, n.images
            )
            st = self._get_sync_state(n.id)
            needs_ai = n.analysis_source == "rule" or (
                st.ai_attempt_hash == eff_hash and not st.ai_succeeded
            )
            if not needs_ai:
                continue
            if not st.assets_complete and st.asset_retries >= MAX_ASSET_RETRIES:
                continue
            if st.needs_reread and st.attempt_count < MAX_DETAIL_ATTEMPTS:
                continue  # 원문을 다시 본 뒤에 읽어야 두 번 읽지 않는다
            if st.next_attempt_at and st.next_attempt_at > now_iso:
                continue
            if not self._can_call_ai_for_hash(st, eff_hash, now_utc):
                continue
            out.append(n)
            if len(out) >= limit:
                break
        return out

    def _sync_native(
        self,
        *,
        include_campus_portal: bool,
        max_details: int,
        one_per_server: bool,
        lists_watched: bool,
    ) -> dict[str, object]:
        now_utc = self._now_utc()
        now_iso = now_utc.isoformat(timespec="seconds")
        now_kst = now_utc.astimezone(KST)
        collected: list[RawNoticeListItem] = []
        board_errors: list[str] = []

        # 라운드로빈 학과 게시판을 먼저 정해 E3 차례에는 aicon을 건너뛰어 간격 충돌을 피한다.
        is_list_time = not lists_watched or OPENS <= now_kst.hour < CLOSES
        dept_specs = [s for s in BOARD_SPECS if is_list_time and s[4] in {"A", "B", "C"}]
        chosen_spec = None
        skip_aicon_for_e3 = False
        if dept_specs:
            turn = self._politeness.board_turn() if self._round_robin is None else self._round_robin
            chosen_spec = dept_specs[turn % len(dept_specs)]
            self._round_robin = (turn + 1) % len(dept_specs)
            self._politeness.keep_board_turn(self._round_robin)
            skip_aicon_for_e3 = chosen_spec[5] == "E3"

        # 1) 메인 공지 1페이지
        if not lists_watched:
            try:
                main_res = self._stream_get(
                    "https://www.kw.ac.kr/ko/life/notice.jsp?srCategoryId=&mode=list&searchKey=1&searchVal=&tpage=1"
                )
                if main_res.status == "ok":
                    html_text = decode_html_bytes(main_res.content, main_res.content_type)
                    main_res.content = b""
                    found = self._main_parser.parse_list(html_text)
                    collected.extend(found)
                    if not found:
                        board_errors.append("kw-notice")
                    del html_text
                elif main_res.reason not in PUT_OFF:
                    board_errors.append("kw-notice")
            except Exception:
                board_errors.append("kw-notice")

        # 2) 인공지능융합대학 위젯 (E3 학과 게시판 차례에는 건너뛴다)
        is_aicon_due = not lists_watched or now_utc.timestamp() >= self._aicon_at
        if is_list_time and is_aicon_due and not skip_aicon_for_e3:
            try:
                with self._asking_through(BoardListGate(self._politeness)):
                    aicon_res = self._stream_get("https://aicon.kw.ac.kr/main/main.php")
                if aicon_res.status != "politeness":  # 못 물은 때는 다음 바퀴에 다시 본다
                    self._aicon_at = now_utc.timestamp() + AICON_EVERY_S
                if aicon_res.status == "ok":
                    html_text = decode_html_bytes(aicon_res.content, aicon_res.content_type)
                    aicon_res.content = b""
                    found = self._aicon_parser.parse_list(html_text)
                    collected.extend(found)
                    if not found:
                        board_errors.append("aicon")
                    del html_text
                elif aicon_res.reason not in PUT_OFF:
                    board_errors.append("aicon")
            except Exception:
                board_errors.append("aicon")

        # 3) 라운드로빈 학과 게시판 1곳 수집
        if chosen_spec is not None:
            key, label, host, path, group, _sg = chosen_spec
            college = COLLEGE_OF_DEPARTMENT.get(label, label if label.endswith("대학") else "")
            try:
                with self._asking_through(BoardListGate(self._politeness)):
                    dept_res = self._stream_get(f"https://{host}{path}")
                if dept_res.status == "ok":
                    enc = "cp949" if key == "english" else "utf-8"
                    html_text = decode_html_bytes(dept_res.content, dept_res.content_type, enc)
                    dept_res.content = b""
                    found = self._dept_parser.parse_list(
                        html_text,
                        board_key=key,
                        board_label=label,
                        host=host,
                        path=path,
                        group=group,
                        college=college,
                    )
                    collected.extend(found)
                    if not found:
                        board_errors.append(key)
                    del html_text
                elif dept_res.reason not in PUT_OFF:
                    board_errors.append(key)
            except Exception:
                board_errors.append(key)

        # 4) 학식 & 학사일정 (예외 격리 및 표 없는 식단 덮어쓰기 방지)
        meals_updated = False
        cal_updated = False
        if include_campus_portal:
            try:
                meal_res = self._stream_get(
                    "https://www.kw.ac.kr/ko/life/facility11.jsp", bypass_interval=True
                )
                if meal_res.status == "ok":
                    html_text = decode_html_bytes(meal_res.content, meal_res.content_type)
                    meal_res.content = b""
                    days, note = self._portal_parser.parse_cafeteria(html_text)
                    del html_text
                    wk = week_monday(days[0].date if days else now_kst.strftime("%Y-%m-%d"))
                    has_menu = any(bool(d.corners) for d in days)
                    existing_meals, _, _ = self._campus_repo.list_meals()
                    if has_menu or not existing_meals:
                        self._campus_repo.replace_meals(wk, days, note=note)
                        meals_updated = has_menu
            except Exception:
                pass

        try:
            calendar_empty = not self._campus_repo.list_calendar()
            if include_campus_portal or calendar_empty:
                cal_updated = self._sync_portal_calendar(now_kst)
        except Exception:
            pass

        # 5) 목록을 먼저 한 건씩 저장한다 (AI 호출보다 항상 먼저 반영).
        edited_ids: list[tuple[str, str, str]] = []
        hint_by_id: dict[str, str] = {}
        seen_raw_ids: set[str] = set()
        saved_ids: set[str] = set()

        for raw in collected:
            try:
                if raw.notice_id in seen_raw_ids:
                    continue
                seen_raw_ids.add(raw.notice_id)

                # 저장한 제목은 가린 것이라 새로 읽은 제목도 가리고 견준다
                cleaned_title = self._redactor.redact(clean_notice_title(raw.title) or raw.title)
                existing = self._find_existing_notice(raw.notice_id, raw.source_url)

                if looks_like_ad(cleaned_title):
                    if existing is not None and (
                        existing.analysis_source != "spam"
                        or existing.body_text
                        or existing.deadlines
                        or existing.attachments
                        or existing.images
                    ):
                        self._save_one_notice(
                            self._make_spam_notice(existing, title=cleaned_title, now_iso=now_iso)
                        )
                    continue

                # 첫 화면은 제목과 날짜의 모양이 게시판과 다를 수 있다
                is_front_page = raw.source_board == "aicon"
                if existing is not None and existing.analysis_source == "spam":
                    if not self._bring_back(
                        existing, raw, cleaned_title, on_front_page=is_front_page
                    ):
                        continue
                    existing = None

                nid = existing.id if existing is not None else raw.notice_id
                hint_by_id[nid] = raw.category_hint

                if existing is None or not existing.detail_fetched:
                    default_purpose = (
                        NoticePurpose.MONEY
                        if "장학" in raw.category_hint or "장학" in raw.board_label
                        else (existing.purpose if existing is not None else NoticePurpose.ACADEMIC)
                    )
                    self._save_one_notice(
                        Notice(
                            id=nid,
                            source_board=raw.source_board,
                            board_label=raw.board_label,
                            department=raw.department,
                            college=raw.college or (existing.college if existing else ""),
                            title=cleaned_title,
                            summary="",
                            body_text="",
                            source_url=raw.source_url,
                            posted_at=raw.posted_at or (existing.posted_at if existing else ""),
                            updated_at=raw.updated_at or (existing.updated_at if existing else ""),
                            purpose=default_purpose,
                            benefit_text="",
                            apply_method="",
                            apply_url="",
                            eligibility=EligibilityCriteria(),
                            deadlines=(),
                            attachments=(),
                            images=(),
                            merged_sources=existing.merged_sources if existing else (),
                            confidence=0.0,
                            is_pinned=raw.is_pinned,
                            is_sample=False,
                            content_hash="",
                            analysis_source="pending",
                            fetched_at=now_iso,
                            detail_fetched=False,
                        )
                    )
                    saved_ids.add(nid)
                    continue

                prev_cleaned_title = self._redactor.redact(
                    clean_notice_title(existing.title) or existing.title
                )
                real_title_changed = not is_same_title(
                    cleaned_title, prev_cleaned_title, on_front_page=is_front_page
                )
                if not real_title_changed:
                    cleaned_title = prev_cleaned_title
                if is_front_page:
                    raw = replace(
                        raw,
                        posted_at=existing.posted_at or raw.posted_at,
                        updated_at=existing.updated_at or raw.updated_at,
                    )
                updated_changed = _is_redated(raw, existing)
                effective_hash = existing.content_hash or compute_notice_content_hash(
                    prev_cleaned_title,
                    existing.body_text,
                    existing.attachments,
                    existing.images,
                )

                if real_title_changed or updated_changed:
                    st = self._get_sync_state(existing.id)
                    st.needs_reread, st.reread_can_wait = True, False
                    st.attempt_count = 0
                    st.next_attempt_at = ""
                    self._save_sync_state(st, now_iso)
                    sort_date = raw.updated_at or raw.posted_at or existing.posted_at
                    edited_ids.append((sort_date, existing.id, raw.updated_at))

                self._save_one_notice(
                    replace(
                        existing,
                        board_label=raw.board_label or existing.board_label,
                        department=raw.department or existing.department,
                        college=raw.college or existing.college,
                        title=cleaned_title,
                        posted_at=raw.posted_at or existing.posted_at,
                        updated_at=raw.updated_at or existing.updated_at,
                        is_pinned=raw.is_pinned,
                        is_sample=False,
                        content_hash=effective_hash,
                        fetched_at=now_iso,
                        detail_fetched=True,
                    )
                )
                saved_ids.add(existing.id)
            except Exception:
                continue

        del collected

        # 6) 상세·자산 수집 (max_details는 시도 수로 세며 AI 연속 2회 실패 시 멈춘다).
        details_fetched = 0
        detail_attempts = 0
        consecutive_ai_failures = 0
        ai_circuit_open = False
        edited_id_set = {eid for _, eid, _ in edited_ids}

        if max_details > 0:
            pending_candidates = self._list_pending_candidates(
                limit=max(max_details * 3, 12), now_iso=now_iso
            )
            reread_candidates = self._list_reread_candidates(
                limit=max(max_details * 2, 12), now_iso=now_iso
            )
            incomplete_candidates = self._list_incomplete_asset_candidates(
                limit=max(max_details * 2, 8), now_iso=now_iso
            )

            # 우선순위: 0) 새 공지(pending) -> 1) 다시 읽기(needs_reread) -> 2) 미완 자산 재시도
            tier0_pending: list[tuple[str, str, bool, str]] = []
            tier1_reread: list[tuple[str, str, bool, str]] = []
            tier2_incomplete: list[tuple[str, str, bool, str]] = []
            queued_ids: set[str] = set()

            for p in pending_candidates:
                if p.id not in queued_ids:
                    tier0_pending.append((p.posted_at, p.id, False, ""))
                    queued_ids.add(p.id)
            for sort_date, eid, new_updated in edited_ids:
                if eid not in queued_ids:
                    tier1_reread.append((sort_date, eid, True, new_updated))
                    queued_ids.add(eid)
            for rr in reread_candidates:
                if rr.id not in queued_ids:
                    tier1_reread.append((rr.updated_at or rr.posted_at, rr.id, True, ""))
                    queued_ids.add(rr.id)
            for inc in incomplete_candidates:
                if inc.id not in queued_ids:
                    tier2_incomplete.append((inc.posted_at, inc.id, True, ""))
                    queued_ids.add(inc.id)

            del pending_candidates
            del reread_candidates
            del incomplete_candidates

            tier0_pending.sort(key=lambda item: (item[0], item[1]), reverse=True)
            tier1_reread.sort(key=lambda item: (item[0], item[1]), reverse=True)
            tier2_incomplete.sort(key=lambda item: (item[0], item[1]), reverse=True)
            # 새 공지가 밀려도 바뀐 공지 하나는 회차마다 먼저 읽는다
            work_queue = tier1_reread[:1] + tier0_pending + tier1_reread[1:] + tier2_incomplete

            asked: set[str] = set()
            for _sort_date, target_id, was_detailed, new_updated in work_queue:
                if detail_attempts >= max_details:
                    break
                if self._ai_enabled and ai_circuit_open:
                    break
                current_notice = self._notice_repo.get_by_id(target_id)
                if current_notice is None or current_notice.analysis_source == "spam":
                    continue
                if looks_like_ad(current_notice.title):
                    st_ad = self._get_sync_state(target_id)
                    if st_ad.needs_reread:
                        st_ad.needs_reread = False
                        self._save_sync_state(st_ad, now_iso)
                    self._save_one_notice(self._make_spam_notice(current_notice, now_iso=now_iso))
                    continue

                # 같은 서버의 글을 잇달아 묻지 않는다. 남은 글은 `read_waiting`이 간격을 두고 읽는다
                server = self._guard.server_group(current_notice.source_url)
                if one_per_server and server in asked:
                    continue
                gate = self._gate_for(current_notice, is_look=False) if lists_watched else None
                if lists_watched and gate is None:
                    continue
                asked.add(server)
                detail_attempts += 1
                if new_updated:
                    current_notice = replace(current_notice, updated_at=new_updated)

                try:
                    with self._asking_through(gate):
                        succeeded, ai_failed = self._process_single_detail(
                            current_notice,
                            was_detailed=was_detailed,
                            category_hint=hint_by_id.get(target_id, ""),
                            now_utc=now_utc,
                            now_iso=now_iso,
                            ai_circuit_open=ai_circuit_open,
                        )
                    if succeeded:
                        details_fetched += 1
                        saved_ids.add(target_id)
                    if self._ai_enabled and succeeded:
                        if ai_failed:
                            consecutive_ai_failures += 1
                            if consecutive_ai_failures >= MAX_CONSECUTIVE_AI_FAILURES:
                                ai_circuit_open = True
                        else:
                            consecutive_ai_failures = 0
                except Exception:
                    pass
                finally:
                    del current_notice
                    gc.collect()

        # 7) 기존 rule/AI-실패 공지의 AI 재분석 (한 회차 최대 3건, 연속 2회 실패 시 즉시 중단).
        if self._ai_ready and not ai_circuit_open:
            reanalysis_candidates = self._list_ai_reanalysis_candidates(
                limit=MAX_AI_REANALYSES_PER_CYCLE * 2,
                now_utc=now_utc,
                now_iso=now_iso,
            )
            reanalyzed_count = 0
            for cand in reanalysis_candidates:
                if (
                    reanalyzed_count >= MAX_AI_REANALYSES_PER_CYCLE
                    or ai_circuit_open
                    or not self._ai_ready
                ):
                    break
                if cand.id in edited_id_set:
                    continue
                gate = self._gate_to_reanalyze(cand) if lists_watched else None
                if lists_watched and gate is None:
                    continue
                try:
                    with self._asking_through(gate):
                        outcome = self._reanalyze_notice_with_ai(
                            cand, now_utc=now_utc, now_iso=now_iso
                        )
                    if outcome == "skipped":
                        continue
                    reanalyzed_count += 1
                    saved_ids.add(cand.id)
                    if outcome == "ai_failed":
                        consecutive_ai_failures += 1
                        if consecutive_ai_failures >= MAX_CONSECUTIVE_AI_FAILURES:
                            ai_circuit_open = True
                    else:
                        consecutive_ai_failures = 0
                except Exception:
                    continue
                finally:
                    gc.collect()
            del reanalysis_candidates

        saved = len(saved_ids)
        summary = f"공지 {saved}건 수집 · 상세 {details_fetched}건 분석"
        if meals_updated:
            summary += " · 학식 갱신"
        if cal_updated:
            summary += " · 학사일정 갱신"
        if board_errors:
            summary += f" · 못 읽은 게시판 {', '.join(board_errors)}"
        status = "ok" if saved > 0 or meals_updated or cal_updated else "skipped"
        self._campus_repo.record_sync("native", status, summary)
        print(f"[sync] {summary}", flush=True)
        return {
            "status": status,
            "source": "native",
            "saved_notices": saved,
            "details_fetched": details_fetched,
            "meals_updated": meals_updated,
            "calendar_updated": cal_updated,
            "errors": board_errors,
            "board_errors": board_errors,
        }

    def cached_image_file(self, image_url: str) -> tuple[Path, str] | None:
        return self._image_cache.file_for(self._guard.validate(image_url, asset=True))

    def card_image_file(self, image_url: str) -> Path | None:
        return self._image_cache.card_for(self._guard.validate(image_url, asset=True))

    def make_cards(self, image_urls: list[str]) -> int:
        safe = []
        for url in image_urls:
            with contextlib.suppress(UnsafeUrlError):
                safe.append(self._guard.validate(url, asset=True))
        return self._image_cache.make_cards(safe)

    def fetch_and_cache_image(self, image_url: str) -> tuple[bytes, str]:
        safe_url = self._guard.validate(image_url, asset=True)
        cached = self._image_cache.get(safe_url)
        if cached is not None:
            return cached

        now_ts = self._now_utc().timestamp()
        with self._failed_image_lock:
            until_ts = self._failed_image_until.get(safe_url, 0.0)
            if now_ts < until_ts:
                raise UnreadableAssetError("최근 실패한 이미지 주소입니다.")

        server_key = self._guard.server_group(safe_url)

        def _do_fetch(timeout_s: float) -> tuple[bytes, str]:
            again = self._image_cache.get(safe_url)
            if again is not None:
                return again
            cur_ts = self._now_utc().timestamp()
            with self._failed_image_lock:
                if cur_ts < self._failed_image_until.get(safe_url, 0.0):
                    raise UnreadableAssetError("최근 실패한 이미지 주소입니다.")

            res = stream_validated_url(
                url=download_url(safe_url),
                guard=self._guard,
                politeness=VisitorImageGate(self._politeness),
                user_agent=USER_AGENT,
                asset=True,
                detail=False,
                max_bytes=MAX_IMAGE_DOWNLOAD_BYTES,
                max_redirects=3,
                timeout_s=timeout_s,
            )
            if res.status == "politeness":
                raise ImageBusyError("학교 서버가 쉬는 동안에는 이미지를 받지 않습니다.")
            if res.status != "ok" or not res.content:
                self._remember_failed_image(safe_url, cur_ts)
                raise UnreadableAssetError("이미지를 불러올 수 없습니다.")

            raw = unpack(safe_url, res.content)
            res.content = b""
            data = self._keep_image(safe_url, raw)
            del raw
            mime = detect_image_mime(data) if data else None
            if not data or not mime:
                self._remember_failed_image(safe_url, cur_ts)
                raise UnreadableAssetError("이미지 형식이 올바르지 않습니다.")

            with self._failed_image_lock:
                self._failed_image_until.pop(safe_url, None)
            return data, mime

        return self._image_throttle.run(
            url_key=safe_url,
            server_key=server_key,
            fetch_fn=_do_fetch,
        )

    def _remember_failed_image(self, safe_url: str, now_ts: float) -> None:
        with self._failed_image_lock:
            if len(self._failed_image_until) > 512:
                expired = [k for k, exp in self._failed_image_until.items() if exp <= now_ts]
                for k in expired:
                    self._failed_image_until.pop(k, None)
            self._failed_image_until[safe_url] = now_ts + IMAGE_FAIL_NEGATIVE_TTL_S

    def warm_covers(self, limit: int = 60) -> int:
        """옮겨 온 공지의 표지를 하나씩 미리 받아 둔다. 첫 방문자가 한꺼번에 부르지 않게 한다."""
        done = 0
        for notice in self._notice_repo.list_cards()[:400]:
            cover = next((img for img in notice.images if img.is_poster), None)
            if cover is None or notice.is_closed(datetime.now(KST).replace(tzinfo=None)):
                continue
            try:
                self.fetch_and_cache_image(cover.source_url)
                done += 1
            except (UnsafeUrlError, UnreadableAssetError):
                continue
            if done >= limit:
                break
        return done
