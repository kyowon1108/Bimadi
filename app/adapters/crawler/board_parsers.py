"""광운대 공지·학과 게시판·학식·학사일정 HTML 파서 모음."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from app.adapters.crawler.body_blocks import read_body
from app.adapters.crawler.body_images import MAX_NOTICE_IMAGES, find_images, says_poster
from app.domain.campus import AcademicEvent, DailyCafeteriaMenu, MealCorner
from app.domain.notice import (
    AttachmentDeliveryMode,
    NoticeAttachment,
    NoticeImage,
    posted_day,
)

_DATE_YMD = re.compile(r"(20\d{2})\s*(?:[-./]|년)\s*(\d{1,2})\s*(?:[-./]|월)\s*(\d{1,2})")
# 옛 한글 아래아나 다른 나라 가운뎃점은 글꼴에 없어 깨져 보인다
_OLD_DOTS = re.compile("[\u119e\u318d\u2027\u30fb\uff65\u2022\u22c5]")
_DATE_SHORT = re.compile(r"(?<!\d)(\d{2})[-./](\d{1,2})[-./](\d{1,2})(?!\d)")
_DATE_MD = re.compile(r"(\d{1,2})\.(\d{1,2})")
_ROSTER_FILE = re.compile(r"명단|명부|합격|결과|수상|당선|선발자|대상자|입상")
_FILE_EXT = re.compile(r"\.(pdf|hwp|hwpx|docx?|xlsx?|pptx?|zip|txt|csv)\b", re.IGNORECASE)
_TRAILING_BADGE_TOKEN = re.compile(
    r"^(.*?)\s+(신규\s*게시글|새\s*게시글|attachments?|첨부\s*파일)\s*$",
    re.IGNORECASE,
)
_ATTACHMENT_KEEP_PREV = re.compile(r"(?:및|관련|별첨|포함|안내\s*및)$")
_LEADING_ATTACHMENT_BADGE = re.compile(
    r"^(?:attachments?(?:\s*[:\-]\s*|\s+|(?=[가-힣\[\(])))+",
    re.IGNORECASE,
)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def clean_attachment_filename(raw_name: str) -> str:
    """첨부 링크 앞에 붙는 'Attachment' 등 아이콘 대체 글자를 떼어낸다."""
    cleaned = _clean(raw_name)
    if re.fullmatch(r"attachments?", cleaned, flags=re.IGNORECASE):
        return ""
    stripped = _LEADING_ATTACHMENT_BADGE.sub("", cleaned).strip()
    return stripped or cleaned


def clean_notice_title(raw_title: str) -> str:
    """게시판 목록이 제목 끝에 붙이는 '신규게시글', 'Attachment', '첨부파일' 표시만 떼어낸다."""
    # 풀어 쓴 한글(NFD)로 올린 글은 `결과`, `1차` 같은 말을 알아보지 못한다
    raw_title = _OLD_DOTS.sub("·", unicodedata.normalize("NFC", raw_title or ""))
    current = _clean(raw_title)
    while current:
        match = _TRAILING_BADGE_TOKEN.match(current)
        if not match:
            break
        prefix = match.group(1).strip()
        badge = re.sub(r"\s+", "", match.group(2)).lower()
        if not prefix:
            break
        if badge == "첨부파일" and _ATTACHMENT_KEEP_PREV.search(prefix):
            break
        current = prefix
    return current


_MARK = r"(?:new|hot|n|새\s*글|신규\s*게시글|첨부\s*파일)"
_VIEWS = r"조회\s*수?\s*[:：]?\s*\d[\d,]*\s*회?"
# 목록이 제목 앞뒤에 붙였다 떼는 것. 글을 고친 것이 아니다. 견주는 두 제목에서 함께 떼므로
# `RENEW`처럼 제목의 일부를 떼어도 된다
_LIST_MARKS = re.compile(
    rf"^(?:[\[(]\s*{_MARK}\s*[\])]|{_MARK}(?=[\s\[(])|[\[(]\s*{_VIEWS}\s*[\])]|{_VIEWS}\s)\s*"
    rf"|\s*(?:[\[(]\s*{_MARK}\s*[\])]|{_MARK}|[\[(]\s*{_VIEWS}\s*[\])]|\s{_VIEWS})$",
    re.IGNORECASE,
)


def _title_key(title: str) -> str:
    """제목을 견줄 때만 쓰는 꼴. 띄어쓰기, 풀어 쓴 한글, 전각 글자, 새 글 표시를 없앤다."""
    current = unicodedata.normalize("NFKC", clean_notice_title(title))
    while (shorter := _LIST_MARKS.sub("", current)) and shorter != current:
        current = shorter
    return "".join(c for c in current if not c.isspace() and unicodedata.category(c) != "Cf")


def is_same_title(seen: str, kept: str, *, on_front_page: bool = False) -> bool:
    """목록에서 본 제목이 저장한 제목과 같은 글자인가.

    인공지능융합대학 첫 화면에서는 올린 날과 제목이 한 줄로 온다. 양끝의 부호와, 제목에서 함께
    떨어진 날짜는 달라도 같은 글로 본다. 다르다고 보면 게시판과 번갈아 고친 글이 된다.
    """
    if not on_front_page:
        return _title_key(seen) == _title_key(kept)
    if not _DATE_YMD.search(seen):
        kept = _DATE_YMD.sub("", kept)
    return _title_key(seen).strip("-|.") == _title_key(kept).strip("-|.")


def _parse_date(raw: str, fallback: str = "") -> str:
    match = _DATE_YMD.search(raw or "")
    if match:
        y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
        try:
            return date(y, m, d).isoformat()
        except ValueError:
            return fallback
    return fallback


def _parse_posted(raw: str) -> str:
    """게시일 칸. 화학과처럼 연도를 두 자리로 적는 게시판도 있다."""
    found = _parse_date(raw)
    match = None if found else _DATE_SHORT.search(raw)
    return _parse_date(f"20{match.group(1)}-{match.group(2)}-{match.group(3)}") if match else found


def _short_id(prefix: str, value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]
    return f"{prefix}-{digest}"


@dataclass(frozen=True, slots=True)
class RawNoticeListItem:
    notice_id: str
    source_board: str
    board_label: str
    department: str
    college: str
    title: str
    source_url: str
    posted_at: str
    updated_at: str
    is_pinned: bool = False
    category_hint: str = ""


@dataclass(frozen=True, slots=True)
class RawNoticeDetail:
    body_text: str
    attachments: tuple[NoticeAttachment, ...]
    images: tuple[NoticeImage, ...]
    posted_at: str = ""
    page: dict[str, Any] = field(default_factory=dict)  # 화면에 보일 문단과 표
    only_images: bool = False  # 글 없이 그림만 있는 글. 그림을 열 수 없어 버렸어도 참이다
    embedded: tuple[tuple[str, bytes], ...] = ()  # 글 안에 통째로 든 그림의 이름과 내용


def _only_images(body: Tag | None) -> bool:
    if body is None or body.name in {"article", "main", "body"}:
        return False  # 본문 자리를 못 찾았으면 점검 화면일 수 있다
    return body.find("img", src=True) is not None and not body.get_text(strip=True)


def _extract_attachments_and_images(
    container, file_container, page_url: str, *, session_only: bool = False
) -> tuple[tuple[NoticeAttachment, ...], tuple[NoticeImage, ...], tuple[tuple[str, bytes], ...]]:
    attachments: list[NoticeAttachment] = []
    seen_files: set[str] = set()
    if file_container is not None:
        for a in file_container.select("a[href]"):
            href = a.get("href", "").strip()
            if not href or href.startswith("javascript:") or href == "#":
                continue
            try:
                full_url = urljoin(page_url, href)
                parsed_path = urlsplit(full_url).path
            except ValueError:
                continue
            if full_url in seen_files:
                continue
            name = clean_attachment_filename(a.get_text(" ")) or parsed_path.rsplit("/", 1)[-1]
            ext_match = _FILE_EXT.search(name) or _FILE_EXT.search(full_url)
            if not ext_match and not any(
                kw in full_url.lower() for kw in ("download", "filedown", "attach", "/file/")
            ):
                continue
            seen_files.add(full_url)
            ext = ext_match.group(1).lower() if ext_match else "file"
            is_roster = bool(_ROSTER_FILE.search(name))
            mode = (
                AttachmentDeliveryMode.SOURCE_PAGE_SESSION
                if session_only
                else AttachmentDeliveryMode.DIRECT_REDIRECT
            )
            attachments.append(
                NoticeAttachment(
                    id=_short_id("att", full_url),
                    filename=name[:180],
                    file_ext=ext,
                    source_url=full_url,
                    page_url=page_url,
                    delivery_mode=mode,
                    is_roster_excluded=is_roster,
                )
            )
            if len(attachments) >= 12:
                break

    in_body = find_images(container, page_url)
    seen = {i.url for i in in_body}
    files = [  # 본문에 넣지 않고 파일로만 붙인 포스터
        att
        for att in attachments
        if att.is_picture
        and not att.is_roster_excluded
        and att.delivery_mode == AttachmentDeliveryMode.DIRECT_REDIRECT
        and att.source_url not in seen
    ]
    # 본문 그림이 많아도 포스터라고 이름 붙인 파일의 자리는 남긴다
    posters = sum(says_poster(att.filename) for att in files)
    files.sort(key=lambda att: not says_poster(att.filename))
    in_body = in_body[: max(1, MAX_NOTICE_IMAGES - posters)]
    images = [
        NoticeImage(id=_short_id("img", i.url), source_url=i.url, alt=i.alt, sort_order=i.order)
        for i in in_body
    ]
    for att in files[: MAX_NOTICE_IMAGES - len(images)]:
        images.append(
            NoticeImage(
                id=_short_id("img", att.source_url),
                source_url=att.source_url,
                alt=att.filename[:120],
                sort_order=100 + len(images),
            )
        )
    return tuple(attachments), tuple(images), tuple((i.url, i.data) for i in in_body if i.data)


class MainKwBoardParser:
    """www.kw.ac.kr 메인 공지 및 취업게시판 파서."""

    def parse_list(
        self, html: str, *, source_board: str = "kw-notice", board_label: str = "광운대 메인 공지"
    ) -> list[RawNoticeListItem]:
        soup = BeautifulSoup(html, "html.parser")
        base_path = "/ko/life/job.jsp" if source_board == "kw-job" else "/ko/life/notice.jsp"
        base_url = f"https://www.kw.ac.kr{base_path}"
        items: list[RawNoticeListItem] = []
        seen: set[str] = set()

        for box in soup.select(".board-list-box"):
            rows = box.select("li, tr, .board-row")
            for row in rows:
                link = row.select_one("a[href*='DUID']")
                if link is None:
                    continue
                href = link.get("href", "")
                try:
                    qs = parse_qs(urlsplit(href).query)
                except ValueError:
                    continue
                duid = (qs.get("DUID") or [""])[0].strip()
                if not duid.isdigit() or duid in seen:
                    continue
                seen.add(duid)

                cat_node = row.select_one(".category, strong.category")
                category = _clean(cat_node.get_text(" ")).strip("[] ") if cat_node else ""
                title_node = row.select_one(".board-text a, .subject a, a[href*='DUID']")
                title = clean_notice_title(title_node.get_text(" ")) if title_node else ""
                if category and title.startswith(f"[{category}]"):
                    title = clean_notice_title(title[len(category) + 2 :])
                if not title:
                    continue

                info_text = (
                    _clean(row.select_one("p.info").get_text(" "))
                    if row.select_one("p.info")
                    else ""
                )
                parts = [p.strip() for p in info_text.split("|")]
                posted_part = next(
                    (p for p in parts if "작성일" in p or "등록일" in p),
                    parts[1] if len(parts) > 1 else info_text,
                )
                updated_part = next(
                    (p for p in parts if "수정일" in p),
                    parts[2] if len(parts) > 2 else "",
                )
                posted = _parse_date(posted_part) or _parse_date(info_text)
                updated = _parse_date(updated_part, fallback=posted)
                dept = parts[3] if len(parts) > 3 else ""
                pinned = "top-notice" in " ".join(row.get("class") or []) or "공지" in _clean(
                    row.select_one(".num, .no").get_text(" ") if row.select_one(".num, .no") else ""
                )
                nid = duid if source_board == "kw-notice" else f"{source_board}-{duid}"
                items.append(
                    RawNoticeListItem(
                        notice_id=nid,
                        source_board=source_board,
                        board_label=f"{board_label} [{category}]" if category else board_label,
                        department=dept or "광운대학교",
                        college="",
                        title=title[:240],
                        source_url=f"{base_url}?BoardMode=view&DUID={duid}",
                        posted_at=posted_day(posted, updated),
                        updated_at=updated or posted,
                        is_pinned=pinned,
                        category_hint=category,
                    )
                )
        return items

    def parse_detail(self, html: str, page_url: str) -> RawNoticeDetail:
        soup = BeautifulSoup(html, "html.parser")
        box = soup.select_one("div.board-view-box") or soup
        info_node = box.select_one("p.info, .info, .board-view-head")
        posted = _parse_date(_clean(info_node.get_text(" ")) if info_node else "")
        body_node = box.select_one("li.contents, .contents")
        file_node = box.select_one("li.attachment, .attachment")
        body_text = _clean_multiline(body_node.get_text("\n")) if body_node else ""
        attachments, images, embedded = _extract_attachments_and_images(
            body_node, file_node, page_url
        )
        return RawNoticeDetail(
            body_text=body_text[:12000],
            page=read_body(body_node, page_url),
            attachments=attachments,
            images=images,
            posted_at=posted,
            only_images=_only_images(body_node),
            embedded=embedded,
        )


class AiconWidgetParser:
    """인공지능융합대학 홈 '대학 공지' 위젯 파서."""

    SCHOOLS = ("컴퓨터정보공학부", "소프트웨어학부", "정보융합학부", "로봇학부")
    _LINK_RE = re.compile(r"(?:admin_mode=read&no=)(\d{1,12})")

    def parse_list(self, html: str) -> list[RawNoticeListItem]:
        soup = BeautifulSoup(html, "html.parser")
        items: list[RawNoticeListItem] = []
        seen: set[str] = set()
        for a in soup.select("a[href]"):
            href = a.get("href", "").strip()
            match = self._LINK_RE.search(href)
            if not match:
                continue
            no = match.group(1)
            if no in seen:
                continue
            row = a.find_parent("li") or a
            raw_text = _clean(row.get_text(" "))
            posted, title_part = self._split_date(raw_text)
            school = next((s for s in self.SCHOOLS if title_part.startswith(s)), "")
            title = clean_notice_title(title_part[len(school) :].strip() if school else title_part)
            if not title:
                continue
            seen.add(no)
            items.append(
                RawNoticeListItem(
                    notice_id=f"aicon-{no}",
                    source_board="aicon",
                    board_label="인공지능융합대학",
                    department=school or "인공지능융합대학",
                    college="인공지능융합대학",
                    title=title[:240],
                    source_url=f"https://aicon.kw.ac.kr/administration/notice.php?admin_mode=read&no={no}",
                    posted_at=posted,
                    updated_at=posted,
                )
            )
        return items

    @staticmethod
    def _split_date(text: str) -> tuple[str, str]:
        """(올린 날, 나머지). 올린 날은 줄의 끝이나 앞에 있다. 제목에 적힌 날짜는 남긴다."""
        dates = list(_DATE_YMD.finditer(text))
        if dates and not text[dates[-1].end() :].strip(" ."):
            return _parse_date(dates[-1].group(0)), text[: dates[-1].start()].strip(" -|")
        if dates and dates[0].start() == 0:
            return _parse_date(dates[0].group(0)), text[dates[0].end() :].lstrip(".").strip(" -|")
        return _parse_date(text), _DATE_YMD.sub("", text).strip(" -|")


class DepartmentBoardParser:
    """학과·단과대 공유 PHP 게시판 (Group A/B/C) 목록·상세 파서."""

    _POST_PATTERNS = {
        "A": re.compile(r"[?&]UID=(\d{1,12})(?:&|$)"),
        "B": re.compile(r"[?&]admin_mode=read&no=(\d{1,12})(?:&|$)"),
        "C": re.compile(r"[?&]idx=(\d{1,12})(?:&|$)"),
    }
    _QUERY_PREFIX = {
        "A": "BoardMode=view&UID=",
        "B": "admin_mode=read&no=",
        "C": "viewMode=view&idx=",
    }

    def parse_list(
        self,
        html: str,
        *,
        board_key: str,
        board_label: str,
        host: str,
        path: str,
        group: str,
        college: str = "",
    ) -> list[RawNoticeListItem]:
        soup = BeautifulSoup(html, "html.parser")
        selector = {
            "A": "table.board_table",
            "B": "table.board_list, table.board-list",
            "C": "table.list_tbl",
        }.get(group, "table")
        table = soup.select_one(selector)
        if table is None:
            return []

        pattern = self._POST_PATTERNS.get(group, self._POST_PATTERNS["A"])
        query_prefix = self._QUERY_PREFIX.get(group, "BoardMode=view&UID=")
        items: list[RawNoticeListItem] = []
        seen: set[str] = set()

        for tr in table.select("tbody tr, tr"):
            link = tr.select_one("a[href]")
            if link is None:
                continue
            href = link.get("href", "")
            match = pattern.search(href)
            if not match:
                continue
            uid = match.group(1)
            if uid in seen:
                continue
            title = clean_notice_title(link.get_text(" "))
            if not title:
                continue
            seen.add(uid)
            # 제목에 적힌 날짜를 게시일로 읽지 않도록 제목 칸은 뺀다
            others = [td for td in tr.find_all("td") if link not in td.descendants]
            posted = _parse_posted(_clean(" ".join(td.get_text(" ") for td in others)))
            pinned = "notice_tr" in " ".join(tr.get("class") or [])
            items.append(
                RawNoticeListItem(
                    notice_id=f"dept-{board_key}-{uid}",
                    source_board=f"dept-{board_key}",
                    board_label=board_label,
                    department=board_label,
                    college=college,
                    title=title[:240],
                    source_url=f"https://{host}{path}?{query_prefix}{uid}",
                    posted_at=posted,
                    updated_at=posted,
                    is_pinned=pinned,
                )
            )
        return items

    def parse_detail(self, html: str, page_url: str, *, group: str) -> RawNoticeDetail:
        soup = BeautifulSoup(html, "html.parser")
        header_node = soup.select_one(
            ".view_info, .board_view_info, .table_view_list, #sb-view .info"
        )
        posted = _parse_date(_clean(header_node.get_text(" ")) if header_node else "")
        if group == "A":
            body_node = soup.select_one("div.view_con")
            file_node = soup.select_one("div.view_file")
        elif group == "B":
            body_node = soup.select_one("td.view_td")
            file_node = soup.select_one("ul.table_view_list")
        elif group == "C":
            body_node = soup.select_one("#sb-view .memoWrap")
            file_node = soup.select_one("#sb-view ul.file")
        else:
            body_node = soup.select_one("article, main, body")
            file_node = body_node
        body_text = _clean_multiline(body_node.get_text("\n")) if body_node else ""
        attachments, images, embedded = _extract_attachments_and_images(
            body_node, file_node, page_url
        )
        return RawNoticeDetail(
            body_text=body_text[:12000],
            page=read_body(body_node, page_url),
            attachments=attachments,
            images=images,
            posted_at=posted,
            only_images=_only_images(body_node),
            embedded=embedded,
        )


class CampusPortalParser:
    """함지마루 학식(`facility11.jsp`) 및 공식 학사일정(`list5_detail.jsp`) 파서."""

    _CLOSED_RE = re.compile(r"방학|휴무|휴점|미운영|운영하지\s*않|운영\s*안\s*함|쉽니다")

    def parse_cafeteria(self, html: str) -> tuple[list[DailyCafeteriaMenu], str]:
        soup = BeautifulSoup(html, "html.parser")
        table = soup.select_one("table.tbl-list")
        if table is None:
            page_text = _clean(soup.get_text(" "))
            note = (
                "방학·휴무 등으로 현재 등록된 식단표가 없습니다."
                if self._CLOSED_RE.search(page_text)
                else "식단표가 아직 올라오지 않았습니다."
            )
            return [], note

        day_meta: list[tuple[str, str, list[MealCorner]]] = []
        for th in table.select("thead th")[1:]:
            text = _clean(th.get_text(" "))
            dt_match = _DATE_YMD.search(text)
            if dt_match:
                day_node = th.select_one(".nowDay")
                weekday = _clean(day_node.get_text(" ")) if day_node else ""
                day_meta.append((_parse_date(dt_match.group(0)), weekday, []))

        for row in table.select("tbody tr"):
            cells = row.find_all("td")
            if len(cells) < 2:
                continue
            head = cells[0]
            name = _clean((head.select_one(".dietTitle") or head).get_text(" ")).replace(
                "광운대 ", ""
            )
            price_node = head.select_one(".dietPrice")
            price = _clean(price_node.get_text(" ")).strip("()") if price_node else ""
            time_node = head.select_one(".dietTime")
            op_time = _clean(time_node.get_text(" ")) if time_node else ""
            for (_, _, corners), cell in zip(day_meta, cells[1:], strict=False):
                pre = cell.find("pre")
                raw = pre.get_text("\n") if pre else cell.get_text("\n")
                menu_items = tuple(line.strip() for line in raw.splitlines() if line.strip())
                if menu_items:
                    corners.append(
                        MealCorner(name=name, price=price, operating_time=op_time, items=menu_items)
                    )

        days = [
            DailyCafeteriaMenu(date=d_str, weekday=wk, corners=tuple(corners))
            for d_str, wk, corners in day_meta
        ]
        return days, ""

    def parse_calendar(self, html: str, year: int) -> list[AcademicEvent]:
        soup = BeautifulSoup(html, "html.parser")
        box = soup.select_one(".schedule-this-yearlist") or soup
        events: list[AcademicEvent] = []
        seen: set[tuple[str, str, str]] = set()
        for li in box.select(".list li"):
            strong = li.find("strong")
            p = li.find("p")
            if strong is None or p is None:
                continue
            parts = _DATE_MD.findall(_clean(strong.get_text(" ")))
            title = _clean(p.get_text(" "))
            if not parts or not title:
                continue
            try:
                start = date(year, int(parts[0][0]), int(parts[0][1]))
                if len(parts) > 1:
                    em, ed = int(parts[1][0]), int(parts[1][1])
                    end = date(year + (1 if em < start.month else 0), em, ed)
                else:
                    end = start
            except ValueError:
                continue
            key = (start.isoformat(), end.isoformat(), title)
            if key not in seen:
                seen.add(key)
                events.append(AcademicEvent(start=key[0], end=key[1], title=key[2]))
        events.sort(key=lambda e: (e.start, e.end))
        return events


def _clean_multiline(raw: str) -> str:
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in (raw or "").splitlines()]
    compact = [line for line in lines if line]
    return "\n".join(compact)


def week_monday(day_str: str) -> str:
    try:
        dt = date.fromisoformat(day_str[:10])
    except ValueError:
        dt = date.today()
    return (dt - timedelta(days=dt.weekday())).isoformat()
