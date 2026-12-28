"""학교 밖 서버의 작은 게시판(총학생회, 총동문회, 현장실습). 읽는 법은 KW Campus에서 옮겼다."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from html import unescape
from urllib.parse import unquote, urljoin
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup, NavigableString

from app.adapters.crawler.board_parsers import RawNoticeDetail, RawNoticeListItem
from app.adapters.crawler.body_blocks import read_body, read_plain
from app.domain.notice import NoticeImage

KST = ZoneInfo("Asia/Seoul")


@dataclass(frozen=True, slots=True)
class SmallBoard:
    key: str
    name: str
    url: str
    server: str


COUNCIL = SmallBoard(
    "council", "총학생회", "https://www.kwu-studentcouncil.co.kr/notices", "council"
)
# robots.txt가 첫 화면만 허용해 최신 글 목록만 읽는다
INTERNSHIP = SmallBoard(
    "internship", "현장실습지원팀", "https://internship.kw.ac.kr/index.do", "internship"
)
ALUMNI = SmallBoard(
    "alumni", "총동문회", "https://www.kwuaa.com/bbs/board.php?bo_table=notice", "kwuaa"
)
SMALL_BOARDS = (COUNCIL, INTERNSHIP, ALUMNI)

_PUSH = re.compile(r"self\.__next_f\.push\((\[.*?\])\)\s*</script>", re.DOTALL)
_LISTS = re.compile(r'"(?:pinnedNotices|notices)":\[')
_POST_ID = re.compile(r"[a-z0-9]{8,40}")
_ALUMNI_LINK = re.compile(r"board\.php\?bo_table=notice&wr_id=(\d{1,9})(?![\d&])")
_ALUMNI_DATE = re.compile(r"(?<!\d)(?:(\d{4}|\d{2})[-./])?(\d{1,2})[-./](\d{1,2})(?!\d)")
_ALUMNI_FULL = re.compile(r"[?&]fn=(/data/[^&]+)")
# 이사회, 골프대회처럼 동문만 보는 글은 받지 않는다
_FOR_STUDENTS = re.compile(r"장학생|재학생|학부생|후배사랑|아침밥|멘토")
_CLOCK = re.compile(r"(?<!\d)\d{1,2}:\d{2}(?!\d)")
_INTERNSHIP_LINK = re.compile(r"^/home/notice/view\.do\?bbsSeq=(\d{1,9})(?:&page=\d{1,4})?$")


def _day(value: object) -> str:
    text = str(value or "").removeprefix("$D")
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        try:
            return date.fromisoformat(text[:10]).isoformat()
        except ValueError:
            return ""
    return (when.astimezone(KST) if when.tzinfo else when).date().isoformat()


def _council_posts(html: str) -> list[dict]:
    """화면 자료(self.__next_f.push) 안의 글을 스크립트를 돌리지 않고 읽는다."""
    parts = []
    for raw in _PUSH.findall(html):
        try:
            chunk = json.loads(raw)
        except ValueError:
            continue
        if isinstance(chunk, list) and len(chunk) == 2 and isinstance(chunk[1], str):
            parts.append(chunk[1])
    stream, decoder = "".join(parts), json.JSONDecoder()
    found: dict[str, dict] = {}
    for match in _LISTS.finditer(stream):
        try:
            posts, _ = decoder.raw_decode(stream, match.end() - 1)
        except ValueError:
            continue
        for post in posts if isinstance(posts, list) else []:
            pid = str(post.get("id") or "") if isinstance(post, dict) else ""
            if _POST_ID.fullmatch(pid):
                found.setdefault(pid, post)
    return list(found.values())


def _item(
    board: SmallBoard, uid: str, title: str, url: str, posted: str, pinned: bool = False
) -> RawNoticeListItem:
    return RawNoticeListItem(
        notice_id=f"{board.key}-{uid}",
        source_board=board.key,
        board_label=board.name,
        department=board.name,
        college="",
        title=title[:240],
        source_url=url,
        posted_at=posted,
        updated_at=posted,
        is_pinned=pinned,
    )


def _parse_council(html: str) -> list[RawNoticeListItem]:
    out = []
    for post in _council_posts(html):
        title = " ".join(str(post.get("title") or "").split())
        posted = _day(post.get("publishedAt")) or _day(post.get("createdAt"))
        if title and posted:
            pid = str(post["id"])
            url = f"{COUNCIL.url}/{pid}"
            out.append(_item(COUNCIL, pid, title, url, posted, bool(post.get("isPinned"))))
    return out


def parse_council_detail(html: str, page_url: str) -> RawNoticeDetail:
    pid = page_url.rstrip("/").rsplit("/", 1)[-1]
    post = next((p for p in _council_posts(html) if str(p["id"]) == pid), {})
    thumb = str(post.get("thumbnailUrl") or "")
    images = (NoticeImage(id="img-thumb", source_url=thumb, alt="", sort_order=0),) if thumb else ()
    return RawNoticeDetail(
        body_text=str(post.get("content") or "")[:12000],
        page=read_plain(str(post.get("content") or "")),
        attachments=(),
        images=images,
        posted_at=_day(post.get("publishedAt")),
    )


def _parse_internship(html: str) -> list[RawNoticeListItem]:
    box = BeautifulSoup(html, "html.parser").select_one(".notice_txt_w")
    out: dict[str, RawNoticeListItem] = {}
    for li in box.find_all("li") if box else []:
        link, shown = li.find("a", href=True), li.select_one("span.date")
        match = _INTERNSHIP_LINK.match(link["href"].strip()) if link else None
        posted = _day(shown.get_text(" ", strip=True)) if shown else ""
        if match is None or not posted:
            continue
        lead = next(
            (c for c in link.children if not (isinstance(c, NavigableString) and not c.strip())),
            None,
        )
        if getattr(lead, "name", None) == "span" and re.fullmatch(
            r"\[.+\]", lead.get_text(strip=True)
        ):
            lead.decompose()  # 앞에 붙은 [전체], [학생]
        title = " ".join(link.get_text(" ").split())
        uid = match.group(1)
        if title:
            url = f"https://internship.kw.ac.kr/home/notice/view.do?bbsSeq={uid}"
            out.setdefault(uid, _item(INTERNSHIP, uid, title, url, posted))
    return list(out.values())


def _alumni_day(text: str, limit: date, today: date) -> date | None:
    """목록은 오늘 글을 `14:06`, 그 밖은 해 없이 `11-24`로 적는다. limit을 넘지 않는 가까운 날."""
    match = _ALUMNI_DATE.search(text)
    if match is None:
        return limit if _CLOCK.search(text) else None
    month, day = int(match[2]), int(match[3])
    years = [int(match[1]) % 100 + 2000] if match[1] else range(limit.year, limit.year - 5, -1)
    for year in years:
        try:
            when = date(year, month, day)
        except ValueError:
            continue
        # 번호와 날짜가 며칠 어긋날 수 있다. 다만 오늘보다 뒤라면 지난해 글이다
        slack = 0 if limit >= today else 7
        if match[1] or when <= min(limit + timedelta(days=slack), today):
            return when
    return None


def _parse_alumni(html: str, today: date) -> list[RawNoticeListItem]:
    rows: dict[int, tuple[str, str]] = {}
    for cell in BeautifulSoup(html, "html.parser").select(".e_subject"):
        link, row = cell.find("a", href=_ALUMNI_LINK), cell.parent
        shown = row.select_one(".e_date") if row else None
        if link is None or shown is None:
            continue
        title = " ".join(link.get_text(" ").split())
        match = _ALUMNI_LINK.search(link["href"])
        if title and match:
            rows.setdefault(int(match[1]), (title, shown.get_text(" ", strip=True)))
    out, limit = [], today
    # 글 번호는 늘기만 한다. 큰 번호부터 거슬러 가며 날짜가 앞 글보다 늦으면 한 해 전으로 본다
    for uid in sorted(rows, reverse=True):
        title, text = rows[uid]
        posted = _alumni_day(text, limit, today)
        if posted is None:
            continue
        limit = min(limit, posted)
        if not _FOR_STUDENTS.search(title):
            continue
        out.append(_item(ALUMNI, str(uid), title, f"{ALUMNI.url}&wr_id={uid}", posted.isoformat()))
    return out


def parse_alumni_detail(html: str, page_url: str) -> RawNoticeDetail:
    """본문만 읽는다. 아래에 붙는 댓글은 동문의 이름과 글이라 가져오지 않는다."""
    body = BeautifulSoup(html, "html.parser").select_one("#bo_v_con")
    if body is None:
        return RawNoticeDetail(body_text="", attachments=(), images=())
    images = []
    for img in body.find_all("img", src=True):
        parent = img.find_parent("a", href=True)
        found = _ALUMNI_FULL.search(unquote(parent["href"])) if parent else None
        # 누르면 열리는 큰 그림이 있으면 그것을 쓴다
        src = urljoin(page_url, found[1] if found else img["src"])
        images.append(NoticeImage(id=f"img-{len(images)}", source_url=src, alt="", sort_order=0))
    return RawNoticeDetail(
        body_text=body.get_text("\n", strip=True)[:12000],
        page=read_body(body, page_url),
        attachments=(),
        images=tuple(images[:12]),
    )


def has_posts(board: SmallBoard, html: str) -> bool:
    """목록에 글이 있는가. 총동문회는 학생에게 온 글만 남겨, 남은 것이 없어도 끊긴 것이 아니다."""
    if board.key == ALUMNI.key:
        return _ALUMNI_LINK.search(unescape(html)) is not None
    return bool(parse_small_board(board, html))


def parse_small_board(
    board: SmallBoard, html: str, today: date | None = None
) -> list[RawNoticeListItem]:
    if board.key == ALUMNI.key:
        return _parse_alumni(html, today or datetime.now(KST).date())
    return _parse_council(html) if board.key == COUNCIL.key else _parse_internship(html)
