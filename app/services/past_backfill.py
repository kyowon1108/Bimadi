"""지난 공지 백필. 게시판을 첫 쪽부터 거꾸로 읽어 제목과 날짜만 남긴다.

서버 하나에 1분에 한 번만 묻고, 403이나 429가 오면 지난 공지는
그 서버에서 7일 쉰다. 새 공지 수집과 따로 센다.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date

import httpx

from app.adapters.ai.redactor import PiiRedactor
from app.adapters.crawler.board_parsers import (
    AiconWidgetParser,
    DepartmentBoardParser,
    MainKwBoardParser,
    RawNoticeListItem,
)
from app.adapters.crawler.politeness_gate import PAGE_GAP_S, ServerPolitenessGate
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.domain.series import PastNotice, series_key
from app.domain.spam import looks_like_ad
from app.services._sync_support import (
    StreamFetchResult,
    decode_html_bytes,
    stream_validated_url,
)
from app.services.sync_service import USER_AGENT

SINCE = date(2022, 3, 1)
BLOCK_PAUSE_S = 7 * 86400.0
SOFT_PAUSE_S = 1800.0
RELAY_PAUSE_S = 120.0
SOFT_PAUSE_MAX_S = 6 * 3600.0
FAILS_TO_END = 3
MAX_PAGES = 1500


@dataclass(frozen=True, slots=True)
class Board:
    key: str
    label: str
    host: str
    path: str
    code: str
    group: str
    server: str
    department: str = ""

    def url(self, page: int) -> str:
        base = f"https://{self.host}{self.path}"
        if self.group == "JW":
            return f"{base}?srCategoryId=&mode=list&searchKey=1&searchVal=&tpage={page}"
        if self.group == "A" and self.code:
            return f"{base}?BoardMode=list&BOARD_CODE={self.code}&CURRENT_PAGE={page}"
        if self.group == "A":
            return f"{base}?tpage={page}"
        if self.group == "B":
            return f"{base}?page={page}&site_type=&make=&search="
        return f"{base}?page={page}"


def _a(key: str, label: str, path: str, code: str, server: str, host: str = "", dept: str = ""):
    return Board(key, label, host or f"{key}.kw.ac.kr", path, code, "A", server, dept)


BOARDS: tuple[Board, ...] = (
    Board("kw-notice", "광운대 메인 공지", "www.kw.ac.kr", "/ko/life/notice.jsp", "", "JW", "www"),
    Board("kw-job", "광운대 취업게시판", "www.kw.ac.kr", "/ko/life/job.jsp", "", "JW", "www"),
    _a("ei", "전자정보공과대학", "/community/notice.php", "notice", "E1"),
    _a("ee", "전자공학과", "/HTML/department/undergrad_info.php", "bachelor", "E1"),
    _a("elcomm", "전자통신공학과", "/department/office_notice.php", "officenotice", "E1"),
    _a("radiowave", "전자융합공학과", "/community/s_notice.php", "notice", "E1"),
    _a("electric", "전기공학과", "/community/s_notice.php", "notice", "E1"),
    _a("snme", "전자재료공학과", "/college/college_notice.php", "college", "E1"),
    _a("semicon", "반도체시스템공학부", "/HTML/community/notice.php", "notice", "E1"),
    _a("law", "법학부", "/bulletin/notice.php", "notice", "E1"),
    _a(
        "electricjob",
        "전기공학과 취업",
        "/autonomy_active/employment_field.php",
        "job",
        "E1",
        "electric.kw.ac.kr",
        "전기공학과",
    ),
    _a("career", "경력개발팀", "/community/notice.php", "", "E1", "job.kw.ac.kr"),
    _a("startup", "창업지원단", "/communication/notice.php", "notice", "E1"),
    _a("archi", "건축공학과", "/community/notice.php", "note", "E1"),
    _a("chss", "인문사회과학대학", "/notice/news.php", "notice", "E3"),
    _a("korean", "국어국문학과", "/community/notice.php", "notice", "E2"),
    _a("english", "영어산업학과", "/new/bulletin/notice.php", "notice", "E3"),
    _a("psy", "산업심리학과", "/community/notice.php", "notice", "E2"),
    _a("dnaci", "동북아문화산업학부", "/notice/news.php", "notice", "E2"),
    _a("kwpa", "행정학과", "/notice/faculty.php", "faculty", "E3"),
    _a("biz", "경영대학", "/community/notice.php", "note", "E3"),
    _a("kwiie", "한국어교육센터", "/community/notice.php", "notice", "E1"),
    _a("humanrights", "인권센터", "/community/notice.php", "notice", "E3"),
    _a("oia", "국제처 유학생", "/campus/notice.php", "note", "E3"),
    _a("grad", "일반대학원", "/notice/news.php", "notice", "E1"),
    _a("kwlife", "참빛인재대학", "/notice/notice.php", "notice", "E3"),
    _a("kwlaw", "금융부동산법무학과", "/notice/notice.php", "notice", "E3"),
    _a("kwgame", "게임콘텐츠학과", "/notice/notice.php", "notice", "E3"),
    _a("kwsports", "스포츠상담재활학과", "/notice/notice.php", "notice", "E3"),
    _a("kwsee", "스마트전기전자학과", "/notice/notice.php", "notice", "E3"),
    _a("ingenium", "인제니움학부대학", "/inform/notice.php", "notice", "E3"),
    _a("liberal", "자율전공학부", "/bulletin/notice.php", "notice", "E3"),
    _a("semi", "반도체특성화대학사업단", "/communication/notice.php", "notice", "E3"),
    _a("huss", "HUSS 사업단", "/bulletin/notice.php", "notice", "E3"),
    _a("inno", "대학혁신사업단", "/bulletin/notice.php", "notice", "E3"),
    Board(
        "aicon",
        "인공지능융합대학",
        "aicon.kw.ac.kr",
        "/administration/notice.php",
        "",
        "B",
        "E3",
    ),
    Board("chemng", "화학공학과", "chemng.kw.ac.kr", "/community/notice.php", "", "B", "E4"),
    Board("sports", "스포츠융합과학과", "sports.kw.ac.kr", "/community/notice.php", "", "B", "E4"),
    Board("chem", "화학과", "chem.kw.ac.kr", "/board/department", "", "C", "E5"),
)


def _is_server_trouble(reason: str) -> bool:
    """이 쪽이 아니라 서버나 연결의 문제인가."""
    return reason in {
        "http_403",
        "http_429",
        "http_error",
        "client_error",
        "transport",
        "relay",
    } or reason.startswith("http_5")


ProgressState = Mapping[str, Mapping[str, object]]


class ServerRest:
    """서버별 휴식을 지난 공지만의 긴 휴식과 장애·중계의 짧은 휴식으로 나눠 적고 읽는다."""

    def __init__(self, repo: SqlitePastNoticeRepository) -> None:
        self._repo = repo

    @staticmethod
    def _base_key(server: str) -> str:
        return f"server:{server}"

    @staticmethod
    def _archive_key(server: str) -> str:
        return f"server:{server}:archive"

    @staticmethod
    def _live_key(server: str) -> str:
        return f"server:{server}:live"

    def is_archive_paused(self, state: ProgressState, server: str, now: float) -> bool:
        return float(state.get(self._base_key(server), {}).get("paused_until") or 0) > now

    def is_live_paused(self, state: ProgressState, server: str, now: float) -> bool:
        live = state.get(self._live_key(server))
        if live is not None:
            return float(live.get("paused_until") or 0) > now
        if self._archive_key(server) in state:
            return False
        # 종류를 따로 적기 전의 옛 기록은 짧은 장애 휴식만 실패 횟수를 올렸다
        base = state.get(self._base_key(server), {})
        return int(base.get("fails") or 0) > 0 and float(base.get("paused_until") or 0) > now

    def block_archive(self, server: str, now: float) -> None:
        until = now + BLOCK_PAUSE_S
        self._repo.save_progress(self._archive_key(server), paused_until=until)
        self._repo.save_progress(self._live_key(server), paused_until=0)
        self._repo.save_progress(self._base_key(server), paused_until=until)

    def pause_for_trouble(
        self, server: str, now: float, wait_s: float, fails: int, state: ProgressState
    ) -> None:
        until = now + wait_s
        archive_until = self._archive_until(state, server, now)
        if archive_until > now and self._archive_key(server) not in state:
            self._repo.save_progress(self._archive_key(server), paused_until=archive_until)
        self._repo.save_progress(self._live_key(server), paused_until=until)
        self._repo.save_progress(
            self._base_key(server), fails=fails, paused_until=max(archive_until, until)
        )

    def pause_briefly(self, server: str, now: float, wait_s: float, state: ProgressState) -> None:
        until = now + wait_s
        archive_until = self._archive_until(state, server, now)
        if archive_until > now and self._archive_key(server) not in state:
            self._repo.save_progress(self._archive_key(server), paused_until=archive_until)
        self._repo.save_progress(self._live_key(server), paused_until=until)
        self._repo.save_progress(self._base_key(server), paused_until=max(archive_until, until))

    def clear_live(self, state: ProgressState, server: str, now: float) -> None:
        live = state.get(self._live_key(server))
        base = state.get(self._base_key(server), {})
        live_until = float(live.get("paused_until") or 0) if live is not None else 0.0
        if not base.get("fails") and live_until <= 0:
            return
        archive_until = self._archive_until(state, server, now)
        if live is not None and live_until > 0:
            self._repo.save_progress(self._live_key(server), paused_until=0)
        self._repo.save_progress(self._base_key(server), fails=0, paused_until=archive_until)

    def clear_all(self, state: ProgressState, server: str) -> None:
        for key in (self._archive_key(server), self._live_key(server)):
            if float(state.get(key, {}).get("paused_until") or 0) > 0:
                self._repo.save_progress(key, paused_until=0)
        self._repo.save_progress(self._base_key(server), fails=0, paused_until=0)

    def _archive_until(self, state: ProgressState, server: str, now: float) -> float:
        archive = state.get(self._archive_key(server))
        if archive is not None:
            return float(archive.get("paused_until") or 0)
        if self._live_key(server) in state:
            return 0.0
        base = state.get(self._base_key(server), {})
        until = float(base.get("paused_until") or 0)
        if int(base.get("fails") or 0) == 0 and until > now:
            return until
        return 0.0


class PastNoticeBackfill:
    """`run_round`를 부를 때마다 서버마다 한 쪽씩 읽는다. 어디까지 읽었는지는 DB에 남는다."""

    def __init__(
        self,
        repo: SqlitePastNoticeRepository,
        guard: AllowlistedUrlGuard,
        gate: ServerPolitenessGate,
        *,
        fetch: Callable[[str], StreamFetchResult] | None = None,
        now: Callable[[], float] = time.time,
        since: date = SINCE,
    ) -> None:
        self._repo = repo
        self._rest = ServerRest(repo)
        self._guard = guard
        self._gate = gate
        self._fetch = fetch or self._download
        self._now = now
        self._since = since
        self._redactor = PiiRedactor()
        self._main = MainKwBoardParser()
        self._dept = DepartmentBoardParser()

    def _download(self, url: str) -> StreamFetchResult:
        try:
            return stream_validated_url(
                url=url, guard=self._guard, politeness=None, user_agent=USER_AGENT
            )
        except httpx.HTTPError:
            return StreamFetchResult(status="broken", reason="transport")

    def run_round(self) -> list[tuple[str, int, str, int]]:
        """(게시판, 쪽, 결과, 새로 넣은 수). 쉬는 서버와 다 읽은 게시판은 건너뛴다."""
        state = self._repo.progress()
        out = []
        for server in dict.fromkeys(b.server for b in BOARDS):
            now = self._now()
            waiting = [
                b
                for b in BOARDS
                if b.server == server
                and not state.get(b.key, {}).get("done_reason")
                and float(state.get(b.key, {}).get("paused_until") or 0) <= now
            ]
            if self._rest.is_archive_paused(state, server, now) or not waiting:
                continue
            # 모든 게시판이 최근 것부터 고르게 채워지도록 덜 읽은 게시판을 먼저 읽는다
            board = min(waiting, key=lambda b: int(state.get(b.key, {}).get("next_page") or 1))
            if not self._gate.try_acquire_past(server, PAGE_GAP_S):
                continue
            out.append(self._step(board, state))
        return out

    def read_body(self, notice_id: str, url: str) -> str | None:
        """지난 공지 하나의 본문. 그 서버에 물어본 지 1분이 안 됐거나 쉬는 중이면 None."""
        board = next((b for b in BOARDS if f"//{b.host}{b.path}?" in url), None)
        if board is None:
            return ""
        now = self._now()
        state = self._repo.progress()
        if self._rest.is_archive_paused(
            state, board.server, now
        ) or not self._gate.try_acquire_past(board.server, PAGE_GAP_S):
            return None
        res = self._fetch(url)
        if res.status != "ok":
            reason = res.reason or res.status
            if _is_server_trouble(reason):
                self._rest_server(board, reason, self._repo.progress())
                return None
            return ""
        html = decode_html_bytes(
            res.content, res.content_type, "cp949" if board.key == "english" else "utf-8"
        )
        if board.group == "JW":
            return self._main.parse_detail(html, url).body_text
        return self._dept.parse_detail(html, url, group=board.group).body_text

    def _step(self, board: Board, state: dict[str, dict[str, object]]) -> tuple[str, int, str, int]:
        mine = state.get(board.key, {})
        page = int(mine.get("next_page") or 1)
        res = self._fetch(board.url(page))
        if res.status != "ok":
            return self._failed(board, page, res.reason or res.status, mine, state)
        html = decode_html_bytes(
            res.content, res.content_type, "cp949" if board.key == "english" else "utf-8"
        )
        items = self._parse(board, html)
        if not items:
            return self._failed(board, page, "empty", mine, state)

        ids = " ".join(sorted(i.notice_id for i in items))
        rows = [
            (i.source_board, self._to_past(board, i))
            for i in items
            if i.posted_at and not looks_like_ad(i.title)
        ]
        added = self._repo.add_all(rows)
        dated = [i.posted_at[:10] for i in items if i.posted_at and not i.is_pinned]
        done, repeats = "", 0
        if set(ids.split()) <= set(str(mine.get("prev_ids") or "").split()):
            # 밤사이 새 글이 한 쪽만큼 밀려도 같은 쪽이 한 번 나온다. 두 번 이어질 때만 끝이다
            repeats = int(mine.get("fails") or 0) + 1
            done = "end" if repeats >= 2 else ""
        elif dated and max(dated) < self._since.isoformat():
            done = "since"
        elif page >= MAX_PAGES:
            done = "max_pages"
        self._repo.save_progress(
            board.key,
            next_page=page + 1,
            prev_ids=ids,
            oldest=min(dated, default=str(mine.get("oldest") or "")),
            fails=repeats,
            done_reason=done,
        )
        self._rest.clear_all(state, board.server)
        return board.key, page, done or "ok", added

    def _failed(
        self,
        board: Board,
        page: int,
        reason: str,
        mine: dict[str, object],
        state: dict[str, dict[str, object]],
    ) -> tuple[str, int, str, int]:
        if _is_server_trouble(reason):
            self._rest_server(board, reason, state)
        else:  # 빈 쪽이나 없는 쪽. 점검 화면일 수도 있어 하루 뒤에 다시 보고 세 번째에 끝낸다
            fails = int(mine.get("fails") or 0) + 1
            self._repo.save_progress(
                board.key,
                fails=fails,
                paused_until=self._now() + 86400.0,
                done_reason=reason if fails >= FAILS_TO_END else "",
            )
        return board.key, page, reason, 0

    def _rest_server(self, board: Board, reason: str, state: dict[str, dict[str, object]]) -> None:
        server = f"server:{board.server}"
        now = self._now()
        if reason in {"http_403", "http_429"}:
            self._gate.record_block(board.server, hard=True)  # 새 공지 수집도 함께 쉰다
            self._rest.block_archive(board.server, now)
            return
        if reason == "relay":  # 학교 서버는 멀쩡하다. 중계가 돌아왔는지 곧 다시 본다
            self._rest.pause_briefly(board.server, now, RELAY_PAUSE_S, state)
            return
        fails = int(state.get(server, {}).get("fails") or 0) + 1
        wait = min(SOFT_PAUSE_S * 2 ** (fails - 1), SOFT_PAUSE_MAX_S)
        self._rest.pause_for_trouble(board.server, now, wait, fails, state)

    def read_first_page(self, board: Board) -> list[RawNoticeListItem] | None:
        """새 글을 보러 첫 쪽을 읽는다. 서버가 쉬는 중이면 None. 지난 공지에도 함께 쌓는다."""
        state = self._repo.progress()
        now = self._now()
        if self._rest.is_live_paused(state, board.server, now) or not self._gate.try_acquire_past(
            board.server, PAGE_GAP_S
        ):
            return None
        res = self._fetch(board.url(1))
        if res.status != "ok":
            reason = res.reason or res.status
            if _is_server_trouble(reason):
                self._rest_server(board, reason, state)
            return []
        encoding = "cp949" if board.key == "english" else "utf-8"
        self._rest.clear_live(state, board.server, now)
        items = self._parse(board, decode_html_bytes(res.content, res.content_type, encoding))
        self.note_empty_list(board.key, bool(items), state)
        self._repo.add_all(
            (i.source_board, self._to_past(board, i))
            for i in items
            if i.posted_at and not looks_like_ad(i.title)
        )
        return [self._as_listed(board, i) for i in items]

    def _as_listed(self, board: Board, item: RawNoticeListItem) -> RawNoticeListItem:
        """새 공지 수집이 쓰는 번호, 게시판, 제목으로 맞춘다. 다르면 같은 글을 못 알아본다."""
        if board.key != "aicon":
            return item
        past = self._to_past(board, item)
        return replace(
            item,
            notice_id=past.id,
            source_board="aicon",
            title=past.title,
            department=past.department,
            college=board.label,
        )

    def note_empty_list(self, key: str, found: bool, state: dict[str, dict[str, object]]) -> None:
        """글이 있던 게시판이 비어 왔는지 센다. 구조가 바뀌면 오류 없이 0건이 된다."""
        empty = 0 if found else int(state.get(f"live:{key}", {}).get("fails") or 0) + 1
        self._repo.save_progress(f"live:{key}", fails=empty, read_at=self._now())
        if empty:
            print(f"[board] {key} 목록이 비어 왔다({empty}번째)", flush=True)

    def _parse(self, board: Board, html: str) -> list[RawNoticeListItem]:
        if board.group == "JW":
            return self._main.parse_list(html, source_board=board.key, board_label=board.label)
        return self._dept.parse_list(
            html,
            board_key=board.key,
            board_label=board.label,
            host=board.host,
            path=board.path,
            group=board.group,
        )

    def _to_past(self, board: Board, item: RawNoticeListItem) -> PastNotice:
        title = self._redactor.redact(item.title)
        notice_id, url = item.notice_id, item.source_url
        department = board.department or item.department
        if board.key == "aicon":  # 이 게시판은 제목 앞에 학부 이름을 붙인다
            school = next((s for s in AiconWidgetParser.SCHOOLS if title.startswith(s)), "")
            title = title[len(school) :].strip() or title
            department = school or board.label
            notice_id = notice_id.replace("dept-aicon-", "aicon-")
        return PastNotice(
            id=notice_id,
            title=title,
            department=department,
            source_url=url,
            posted_at=item.posted_at[:10],
            series_key=series_key(title),
            category=item.category_hint,
        )
