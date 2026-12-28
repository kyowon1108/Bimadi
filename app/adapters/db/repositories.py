"""SQLite 기반 공지·학생·북마크·예약·캠퍼스 정보 리포지토리 구현체."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from app.adapters.ai.redactor import PiiRedactor
from app.adapters.crawler.board_parsers import clean_attachment_filename, clean_notice_title
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.adapters.db.connection import SqliteManager
from app.adapters.db.push_repository import drop_untold, leave_untold, pick_mark
from app.adapters.db.reading_log import ReadingLog
from app.domain.campus import AcademicEvent, DailyCafeteriaMenu, MealCorner
from app.domain.deadline_change import MovedDeadline
from app.domain.deadline_ledger import Fate, Ledger, carry_ids
from app.domain.notice import (
    AttachmentDeliveryMode,
    DeadlineKind,
    DeadlineSpec,
    EligibilityCriteria,
    MergedSourceRef,
    Notice,
    NoticeAttachment,
    NoticeImage,
    NoticePurpose,
)
from app.domain.spam import looks_like_ad
from app.domain.student import BookmarkItem, PickedDeadline, StudentProfile
from app.ports.repositories import (
    BookmarkRepository,
    CampusInfoRepository,
    NoticeRepository,
    StudentRepository,
)

KST = ZoneInfo("Asia/Seoul")


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


_GUARD = AllowlistedUrlGuard()
_EMPTY_ELIG_JSON = json.dumps(EligibilityCriteria().to_dict(), ensure_ascii=False)


@dataclass(slots=True)
class NoticeSyncState:
    """공지별 상세·자산·AI 시도 영속 상태."""

    notice_id: str
    attempt_count: int = 0
    next_attempt_at: str = ""
    last_analyzed_hash: str = ""
    assets_complete: bool = True
    ai_attempt_hash: str = ""
    ai_attempts: int = 0
    ai_succeeded: bool = False
    last_ai_attempt_at: str = ""
    asset_retry_hash: str = ""
    asset_retries: int = 0
    needs_reread: bool = False
    reread_can_wait: bool = False  # 우리가 다시 받으려는 것. 학교가 고친 글은 기다리지 않는다
    last_error: str = ""
    updated_at: str = ""


def _sync_state_from_row(row) -> NoticeSyncState:
    has_reread = "needs_reread" in row.keys()
    return NoticeSyncState(
        notice_id=str(row["notice_id"]),
        attempt_count=int(row["attempt_count"]),
        next_attempt_at=str(row["next_attempt_at"] or ""),
        last_analyzed_hash=str(row["last_analyzed_hash"] or ""),
        assets_complete=bool(row["assets_complete"]),
        ai_attempt_hash=str(row["ai_attempt_hash"] or ""),
        ai_attempts=int(row["ai_attempts"]),
        ai_succeeded=bool(row["ai_succeeded"]),
        last_ai_attempt_at=str(row["last_ai_attempt_at"] or ""),
        asset_retry_hash=str(row["asset_retry_hash"] or ""),
        asset_retries=int(row["asset_retries"]),
        needs_reread=bool(row["needs_reread"]) if has_reread else False,
        reread_can_wait=bool(row["reread_can_wait"]),
        last_error=str(row["last_error"] or ""),
        updated_at=str(row["updated_at"] or ""),
    )


def _deadlines_from(raw: str) -> tuple[DeadlineSpec, ...]:
    return tuple(
        DeadlineSpec(
            label=str(d["label"]),
            kind=DeadlineKind(d.get("kind", "event")),
            ends_at=str(d["ends_at"]),
            starts_at=d.get("starts_at"),
            is_dept_priority=bool(d.get("is_dept_priority", False)),
            evidence_quote=str(d.get("evidence_quote", "")),
            from_image=bool(d.get("from_image", False)),
            written_on=str(d.get("written_on", "")),
            id=str(d.get("id", "")),
            who=tuple(str(w) for w in d.get("who", ())),
        )
        for d in json.loads(raw or "[]")
    )


def _deadlines_json(deadlines: Iterable[DeadlineSpec]) -> str:
    return json.dumps(
        [
            {
                "label": d.label,
                "kind": d.kind.value,
                "starts_at": d.starts_at,
                "ends_at": d.ends_at,
                "is_dept_priority": d.is_dept_priority,
                "evidence_quote": d.evidence_quote,
                "from_image": d.from_image,
                **({"written_on": d.written_on} if d.written_on else {}),
                **({"id": d.id, "who": list(d.who)} if d.id else {}),
            }
            for d in deadlines
        ],
        ensure_ascii=False,
    )


def _ledger_from(row) -> Ledger:
    raw = row["deadline_ids_json"] if "deadline_ids_json" in row.keys() else ""
    return Ledger.from_dict(json.loads(raw or "{}"))


def _notice_from_row(row) -> Notice:
    eligibility = EligibilityCriteria.from_dict(json.loads(row["eligibility_json"] or "{}"))
    deadlines = _deadlines_from(row["deadlines_json"])
    attachments = tuple(
        NoticeAttachment(
            id=str(a["id"]),
            filename=str(a["filename"]),
            file_ext=str(a.get("file_ext", "")),
            source_url=str(a["source_url"]),
            page_url=str(a.get("page_url", a["source_url"])),
            delivery_mode=AttachmentDeliveryMode(a.get("delivery_mode", "direct_redirect")),
            is_roster_excluded=bool(a.get("is_roster_excluded", False)),
            extracted_preview=str(a.get("extracted_preview", "")),
            read_state=str(a.get("read_state", "")),
        )
        for a in json.loads(row["attachments_json"] or "[]")
    )
    images = tuple(
        NoticeImage(
            id=str(i["id"]),
            source_url=str(i["source_url"]),
            alt=str(i.get("alt", "")),
            sort_order=int(i.get("sort_order", 0)),
            is_poster=bool(i.get("is_poster", False)),
        )
        for i in json.loads(row["images_json"] or "[]")
        if _GUARD.can_open(str(i["source_url"]))
    )
    merged = tuple(
        MergedSourceRef(
            notice_id=str(m["notice_id"]),
            board_label=str(m["board_label"]),
            title=str(m["title"]),
            source_url=str(m["source_url"]),
            posted_at=str(m.get("posted_at", "")),
        )
        for m in json.loads(row["merged_sources_json"] or "[]")
    )
    topics_raw = row["topics_json"] if "topics_json" in row.keys() else "[]"
    topics = tuple(str(t) for t in json.loads(topics_raw or "[]") if str(t).strip())
    try:
        purpose = NoticePurpose(row["purpose"])
    except ValueError:
        purpose = NoticePurpose.ACADEMIC
    return Notice(
        id=row["id"],
        source_board=row["source_board"],
        board_label=row["board_label"],
        department=row["department"],
        college=row["college"],
        title=row["title"],
        summary=row["summary"],
        body_text=row["body_text"],
        source_url=row["source_url"],
        posted_at=row["posted_at"],
        updated_at=row["updated_at"],
        purpose=purpose,
        benefit_text=row["benefit_text"],
        apply_method=row["apply_method"],
        apply_url=row["apply_url"],
        eligibility=eligibility,
        deadlines=deadlines,
        attachments=attachments,
        images=images,
        merged_sources=merged,
        confidence=float(row["confidence"]),
        is_pinned=bool(row["is_pinned"]),
        is_sample=bool(row["is_sample"]),
        topics=topics,
        content_hash=row["content_hash"],
        analysis_source=row["analysis_source"],
        fetched_at=row["fetched_at"],
        detail_fetched=bool(row["detail_fetched"]),
        ledger=_ledger_from(row),
    )


def _masked_link(
    link: dict[str, Any],
    raw_blocks: list[dict[str, Any]],
    masked_blocks: list[dict[str, Any]],
    redact: Callable[[str], str],
) -> dict[str, Any] | None:
    """가린 글에서 링크의 자리를 다시 센다. 못 찾으면 가린 글자가 새지 않게 링크를 뺀다."""
    raw, masked = (_link_piece(b[link["block"]], link) for b in (raw_blocks, masked_blocks))
    if raw == masked:
        return link
    text = redact(link["text"])
    if "nth" not in link:
        return {**link, "text": text} if text in masked else None
    at = -1
    for _ in range(link["nth"] + 1):
        at = raw.index(link["text"], at + 1)
    start = len(redact(raw[:at]))
    if not masked.startswith(text, start):
        start = len(masked) - len(text + redact(raw[at + len(link["text"]) :]))
        if start < 0 or not masked.startswith(text, start):
            return None
    return {**link, "text": text, "nth": sum(masked.startswith(text, i) for i in range(start))}


def _link_piece(block: dict[str, Any], link: dict[str, Any]) -> str:
    if "rows" not in block:
        return block["text"]
    if "row" in link:
        return block["rows"][link["row"]][link["col"]]["text"]
    return "\n".join(c["text"] for row in block["rows"] for c in row)


# 본문을 문단과 표로 옮기는 방식(body_blocks.py)을 고치면 올린다. 예전 글을 다시 읽는다
BODY_VERSION = 2


CARD_BODY_CHARS = 600  # 카드 한 줄은 본문 첫머리에서만 고른다
SEARCHED_BODY_CHARS = 10_000  # 가장 긴 공지가 7천 자쯤이다


@dataclass(frozen=True, slots=True)
class Renumbered:
    before: Ledger
    was: tuple[DeadlineSpec, ...]
    now: tuple[DeadlineSpec, ...]
    again: tuple[DeadlineSpec, ...]


class SqliteNoticeRepository(NoticeRepository):
    def __init__(self, db: SqliteManager, *, follows_ids: bool = True) -> None:
        self._db = db
        self._redactor = PiiRedactor()
        self._follows_ids = follows_ids
        self.readings = ReadingLog(db, self._notice)

    def _notice(self, row: sqlite3.Row) -> Notice:
        return replace(_notice_from_row(row), follows_ids=self._follows_ids)

    def upsert_many(self, notices: list[Notice], *, may_erase: bool = False) -> int:
        """빈 값은 예전 값을 덮지 않는다. `may_erase`면 원문에서 없어진 마감과 금액을 지운다."""
        if not notices:
            return 0
        redactor = self._redactor
        with self._db.connection() as conn:
            for n in notices:
                before = conn.execute("SELECT * FROM notices WHERE id=?", (n.id,)).fetchone()
                cleaned_title = redactor.redact(clean_notice_title(n.title) or n.title)
                is_spam = n.analysis_source == "spam"
                if is_spam:
                    conn.execute("DELETE FROM notice_bodies WHERE notice_id=?", (n.id,))
                if is_spam:
                    summary = ""
                    body_text = ""
                    benefit_text = ""
                    apply_method = ""
                    apply_url = ""
                    elig_json = "{}"
                    deadlines_json = "[]"
                    attachments_json = "[]"
                    images_json = "[]"
                    topics_json = "[]"
                    detail_flag = 1
                    confidence = 0.0
                else:
                    summary = redactor.redact(n.summary)
                    body_text = redactor.redact(n.body_text)
                    benefit_text = redactor.redact(n.benefit_text)
                    apply_method = redactor.redact(n.apply_method)
                    apply_url = n.apply_url
                    elig_json = json.dumps(
                        n.eligibility.map_text(redactor.redact).to_dict(), ensure_ascii=False
                    )
                    deadlines_json = _deadlines_json(
                        replace(
                            d,
                            label=redactor.redact(d.label),
                            evidence_quote=redactor.redact(d.evidence_quote),
                            id="",
                            who=(),
                        )
                        for d in n.deadlines
                    )
                    attachments_json = json.dumps(
                        [
                            {
                                "id": a.id,
                                "filename": redactor.redact(
                                    clean_attachment_filename(a.filename) or a.filename
                                ),
                                "file_ext": a.file_ext,
                                "source_url": a.source_url,
                                "page_url": a.page_url,
                                "delivery_mode": a.delivery_mode.value,
                                "is_roster_excluded": a.is_roster_excluded,
                                "extracted_preview": redactor.redact(a.extracted_preview),
                                "read_state": a.read_state,
                            }
                            for a in n.attachments
                        ],
                        ensure_ascii=False,
                    )
                    images_json = json.dumps(
                        [
                            {
                                "id": i.id,
                                "source_url": i.source_url,
                                "alt": i.alt,
                                "sort_order": i.sort_order,
                                "is_poster": bool(i.is_poster),
                            }
                            for i in n.images
                        ],
                        ensure_ascii=False,
                    )
                    topics_json = json.dumps(
                        [str(t) for t in n.topics if str(t).strip()],
                        ensure_ascii=False,
                    )
                    detail_flag = int(n.detail_fetched)
                    confidence = n.confidence
                merged_json = json.dumps(
                    [m.to_dict() for m in n.merged_sources], ensure_ascii=False
                )
                conn.execute(
                    """
                    INSERT INTO notices (
                        id, source_board, board_label, department, college, title, summary,
                        body_text, source_url, posted_at, updated_at, purpose, benefit_text,
                        apply_method, apply_url, eligibility_json, deadlines_json,
                        attachments_json, images_json, merged_sources_json, confidence,
                        is_pinned, is_sample, topics_json, content_hash, analysis_source,
                        fetched_at, detail_fetched
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    ON CONFLICT(id) DO UPDATE SET
                        board_label=excluded.board_label,
                        department=excluded.department,
                        college=excluded.college,
                        title=excluded.title,
                        summary=CASE
                            WHEN excluded.analysis_source='spam' THEN ''
                            WHEN excluded.detail_fetched=1 OR notices.detail_fetched=0
                                THEN excluded.summary
                            ELSE notices.summary END,
                        body_text=CASE
                            WHEN excluded.analysis_source='spam' THEN ''
                            WHEN notices.is_sample=1 AND excluded.is_sample=0
                                THEN excluded.body_text
                            WHEN (excluded.detail_fetched=1 OR notices.detail_fetched=0)
                                 AND (excluded.body_text != '' OR notices.body_text = '')
                            THEN excluded.body_text
                            ELSE notices.body_text END,
                        source_url=excluded.source_url,
                        posted_at=CASE
                            WHEN notices.is_sample=1 AND excluded.is_sample=0
                                THEN excluded.posted_at
                            WHEN excluded.posted_at != '' THEN excluded.posted_at
                            ELSE notices.posted_at END,
                        updated_at=CASE
                            WHEN notices.is_sample=1 AND excluded.is_sample=0
                                THEN excluded.updated_at
                            WHEN excluded.updated_at != '' THEN excluded.updated_at
                            ELSE notices.updated_at END,
                        purpose=CASE WHEN excluded.detail_fetched=1 OR notices.detail_fetched=0
                                     THEN excluded.purpose ELSE notices.purpose END,
                        benefit_text=CASE
                            WHEN excluded.analysis_source='spam' THEN ''
                            WHEN notices.is_sample=1 AND excluded.is_sample=0
                                THEN excluded.benefit_text
                            WHEN (excluded.detail_fetched=1 OR notices.detail_fetched=0)
                                 AND (excluded.benefit_text != '' OR notices.benefit_text = ''
                                     OR ((MAY_ERASE OR notices.analysis_source='rule')
                                         AND excluded.analysis_source NOT IN
                                         ('', 'pending', 'rule', 'seed', 'spam', 'kw-campus')))
                            THEN excluded.benefit_text ELSE notices.benefit_text END,
                        apply_method=CASE
                            WHEN excluded.analysis_source='spam' THEN ''
                            WHEN excluded.detail_fetched=1 OR notices.detail_fetched=0
                                THEN excluded.apply_method
                            ELSE notices.apply_method END,
                        apply_url=CASE
                            WHEN excluded.analysis_source='spam' THEN ''
                            WHEN excluded.detail_fetched=1 OR notices.detail_fetched=0
                                THEN excluded.apply_url
                            ELSE notices.apply_url END,
                        eligibility_json=CASE
                            WHEN excluded.analysis_source='spam' THEN '{}'
                            WHEN notices.is_sample=1 AND excluded.is_sample=0
                                THEN excluded.eligibility_json
                            WHEN (excluded.detail_fetched=1 OR notices.detail_fetched=0)
                                 AND (
                                     excluded.eligibility_json NOT IN ('{}', ?)
                                     OR notices.eligibility_json IN ('{}', ?)
                                     OR ((MAY_ERASE OR notices.analysis_source='rule')
                                         AND excluded.analysis_source NOT IN
                                         ('', 'pending', 'rule', 'seed', 'spam', 'kw-campus'))
                                 )
                                THEN excluded.eligibility_json
                            ELSE notices.eligibility_json END,
                        deadlines_json=CASE
                            WHEN excluded.analysis_source='spam' THEN '[]'
                            WHEN notices.is_sample=1 AND excluded.is_sample=0
                                THEN excluded.deadlines_json
                            WHEN (excluded.detail_fetched=1 OR notices.detail_fetched=0)
                                 AND (
                                     excluded.deadlines_json != '[]'
                                     OR notices.deadlines_json = '[]'
                                     OR ((MAY_ERASE OR notices.analysis_source='rule')
                                         AND excluded.analysis_source NOT IN
                                         ('', 'pending', 'rule', 'seed', 'spam', 'kw-campus'))
                                 )
                            THEN excluded.deadlines_json ELSE notices.deadlines_json END,
                        attachments_json=CASE
                            WHEN excluded.analysis_source='spam' THEN '[]'
                            WHEN notices.is_sample=1 AND excluded.is_sample=0
                                THEN excluded.attachments_json
                            WHEN (excluded.detail_fetched=1 OR notices.detail_fetched=0)
                                 AND (
                                     excluded.attachments_json != '[]'
                                     OR notices.attachments_json = '[]'
                                     OR excluded.content_hash NOT IN ('', notices.content_hash)
                                 )
                            THEN excluded.attachments_json ELSE notices.attachments_json END,
                        images_json=CASE
                            WHEN excluded.analysis_source='spam' THEN '[]'
                            WHEN notices.is_sample=1 AND excluded.is_sample=0
                                THEN excluded.images_json
                            WHEN (excluded.detail_fetched=1 OR notices.detail_fetched=0)
                                 AND (excluded.images_json != '[]' OR notices.images_json = '[]'
                                      OR excluded.content_hash NOT IN ('', notices.content_hash))
                            THEN excluded.images_json ELSE notices.images_json END,
                        merged_sources_json=CASE
                            WHEN excluded.merged_sources_json != '[]'
                            THEN excluded.merged_sources_json ELSE notices.merged_sources_json END,
                        confidence=CASE
                            WHEN excluded.analysis_source='spam' THEN 0.0
                            WHEN excluded.detail_fetched=1 OR notices.detail_fetched=0
                                THEN excluded.confidence
                            ELSE notices.confidence END,
                        is_pinned=excluded.is_pinned,
                        is_sample=excluded.is_sample,
                        topics_json=CASE
                            WHEN excluded.analysis_source='spam' THEN '[]'
                            WHEN notices.is_sample=1 AND excluded.is_sample=0
                                THEN excluded.topics_json
                            WHEN (excluded.detail_fetched=1 OR notices.detail_fetched=0)
                                 AND (
                                     excluded.topics_json != '[]'
                                     OR notices.topics_json = '[]'
                                     OR ((MAY_ERASE OR notices.analysis_source='rule')
                                         AND excluded.analysis_source NOT IN
                                         ('', 'pending', 'rule', 'seed', 'spam', 'kw-campus'))
                                 )
                                THEN excluded.topics_json
                            ELSE notices.topics_json END,
                        content_hash=CASE WHEN excluded.content_hash != ''
                                          THEN excluded.content_hash ELSE notices.content_hash END,
                        analysis_source=CASE
                            WHEN excluded.analysis_source='spam' THEN 'spam'
                            WHEN excluded.detail_fetched=1 OR notices.detail_fetched=0
                                THEN excluded.analysis_source
                            ELSE notices.analysis_source END,
                        fetched_at=excluded.fetched_at,
                        detail_fetched=MAX(notices.detail_fetched, excluded.detail_fetched)
                    """.replace("MAY_ERASE", "1" if may_erase else "0"),
                    (
                        n.id,
                        n.source_board,
                        n.board_label,
                        n.department,
                        n.college,
                        cleaned_title,
                        summary,
                        body_text,
                        n.source_url,
                        n.posted_at,
                        n.updated_at,
                        n.purpose.value,
                        benefit_text,
                        apply_method,
                        apply_url,
                        elig_json,
                        deadlines_json,
                        attachments_json,
                        images_json,
                        merged_json,
                        confidence,
                        int(n.is_pinned),
                        int(n.is_sample),
                        topics_json,
                        n.content_hash,
                        n.analysis_source,
                        n.fetched_at or _now_iso(),
                        detail_flag,
                        _EMPTY_ELIG_JSON,
                        _EMPTY_ELIG_JSON,
                    ),
                )
                self._number(conn, n.id, before)
        return len(notices)

    @staticmethod
    def _number(conn: sqlite3.Connection, notice_id: str, before: sqlite3.Row | None) -> None:
        """방금 적은 마감에 번호를 물려준다. `before`는 적기 전의 줄이다.

        물려준 결과(`links`)와 바로 앞 판의 마감(`last`)을 함께 남긴다. 틀리게 물려줬으면 그 공지만
        앞 판에서 다시 견줄 수 있다. `text`는 이 마감을 읽은 원문의 지문이다.
        """
        row = conn.execute("SELECT * FROM notices WHERE id=?", (notice_id,)).fetchone()
        now = _deadlines_from(row["deadlines_json"])
        if before is not None and before["is_sample"] != row["is_sample"]:
            before = None  # 예시가 실제 공지로 바뀌었다
        was = _deadlines_from(before["deadlines_json"]) if before is not None else ()
        ledger: dict[str, Any] = {}
        if row["analysis_source"] == "spam":  # 광고로 가린 글은 내용을 남기지 않는다
            now = ()
        elif row["deadlines_json"] == (before or row)["deadlines_json"] and all(d.id for d in now):
            return
        else:
            kept = json.loads(before["deadline_ids_json"]) if before is not None else {}
            known, text = Ledger.from_dict(kept), row["content_hash"]
            read_from = kept.get("text", before["content_hash"] if before is not None else "")
            if any(not d.id for d in was):  # 번호가 생기기 전이거나, 앞 판의 코드가 적은 것이다
                was, known = carry_ids(known, was, same_text=True)
            now, carried = carry_ids(
                known, now, same_text=not text or not read_from or text == read_from
            )
            is_same = now == was and [d.id for d in now] == [d.id for d in was]
            at = _now_iso()
            if is_same and "last" in kept:
                carried, last = replace(carried, links=known.links), kept["last"]
                at = kept.get("at", at)
            else:
                last = json.loads(_deadlines_json(was))
            ledger = carried.to_dict() | {"last": last, "text": text, "at": at}
        conn.execute(
            "UPDATE notices SET deadlines_json=?, deadline_ids_json=? WHERE id=?",
            (_deadlines_json(now), json.dumps(ledger, ensure_ascii=False), notice_id),
        )

    def numbers_handed_down(self, since: str) -> dict[str, int]:
        """이때(UTC) 뒤로 다시 읽혀 번호를 물려준 결과의 수. 그대로인 것은 세지 않는다."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT json_extract(deadline_ids_json, '$.links') AS links FROM notices "
                "WHERE json_extract(deadline_ids_json, '$.at')>=?",
                (since,),
            ).fetchall()
        fates = Counter(how for r in rows for *_, how in json.loads(r["links"] or "[]"))
        return {how: n for how, n in fates.items() if how not in (Fate.SAME, Fate.NEW)}

    def renumber(self, notice_id: str, pairs: Mapping[str, int], *, write: bool) -> Renumbered:
        """앞 판에서 번호를 다시 물려준다. `pairs`는 사람이 정한 (옛 번호, 지금 마감의 차례)다.

        차례가 -1이면 지금의 어느 마감도 아니다. `write`가 아니면 보기만 한다.
        """
        with self._db.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM notices WHERE id=?", (notice_id,)).fetchone()
            kept = json.loads(row["deadline_ids_json"]) if row else {}
            if not kept.get("last"):
                raise LookupError("앞 판이 없는 공지다")
            was, now = (
                _deadlines_from(json.dumps(kept["last"])),
                _deadlines_from(row["deadlines_json"]),
            )
            ledger = Ledger.from_dict(kept)
            before = ledger.before(was)
            if any(not before.has(k) for k in pairs) or any(j >= len(now) for j in pairs.values()):
                raise LookupError("없는 번호나 차례다")
            again, carried = carry_ids(before, now, same_text=False, pairs=pairs)
            if write:
                kept |= carried.to_dict() | {"at": _now_iso()}
                conn.execute(
                    "UPDATE notices SET deadlines_json=?, deadline_ids_json=? WHERE id=?",
                    (_deadlines_json(again), json.dumps(kept, ensure_ascii=False), notice_id),
                )
        return Renumbered(before, was, now, again)

    def number_deadlines(self, at_once: int = 20) -> int:
        """번호가 없는 마감에 번호를 붙인다. 붙인 공지의 수를 돌려준다. 0이면 남은 것이 없다.

        그동안 다른 요청이 모두 기다리므로 조금씩 한다. 화면에 보이는 것은 그대로라 공지의 판은
        올리지 않는다. 올리면 홈과 검색을 그때마다 다시 만든다.
        """
        with self._db.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                "SELECT * FROM notices WHERE EXISTS (SELECT 1 FROM json_each(deadlines_json) d "
                "WHERE COALESCE(json_extract(d.value, '$.id'), '')='') LIMIT ?",
                (at_once,),
            ).fetchall()
            if not rows:
                return 0
            revision = conn.execute("SELECT value FROM notice_revision").fetchone()["value"]
            for row in rows:
                self._number(conn, row["id"], row)
            conn.execute("UPDATE notice_revision SET value=?", (revision,))
        return len(rows)

    def save_body(self, notice_id: str, page: dict[str, Any]) -> None:
        """화면에 보일 문단과 표. 개인 전화번호와 메일은 가리고, 그것이 든 주소는 뺀다."""
        r = self._redactor.redact
        blocks = self._redactor.redact_blocks(page)
        links = [
            placed
            for x in page.get("links", [])
            if r(unquote(x["url"])) == unquote(x["url"])
            and (placed := _masked_link(x, page["blocks"], blocks, r))
        ]
        with self._db.connection() as conn:
            conn.execute(
                "INSERT INTO notice_bodies (notice_id, body_json, version) VALUES (?, ?, ?) "
                "ON CONFLICT(notice_id) DO UPDATE SET "
                "body_json=excluded.body_json, version=excluded.version",
                (
                    notice_id,
                    json.dumps({"blocks": blocks, "links": links}, ensure_ascii=False),
                    BODY_VERSION,
                ),
            )

    def body(self, notice_id: str) -> dict[str, Any] | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT b.body_json FROM notice_bodies b JOIN notices n ON n.id=b.notice_id "
                "WHERE n.id=? AND n.analysis_source!='spam'",
                (notice_id,),
            ).fetchone()
        found = json.loads(row["body_json"]) if row else {}
        return found if found.get("blocks") else None

    def list_without_body(self) -> list[Notice]:
        """원문은 읽었지만 문단과 표가 없거나 예전 방식으로 옮긴 공지."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT n.* FROM notices n LEFT JOIN notice_bodies b ON b.notice_id=n.id "
                "WHERE COALESCE(b.version, 0) < ? AND n.is_sample=0 AND n.detail_fetched=1 "
                "AND n.analysis_source!='spam' AND n.body_text!='' "
                # 예전 방식으로라도 보이는 것보다 아예 없는 것이 먼저다
                "ORDER BY b.notice_id IS NOT NULL, n.posted_at DESC, n.id DESC",
                (BODY_VERSION,),
            ).fetchall()
        return [self._notice(r) for r in rows]

    def list_all(self, *, include_sample: bool = True) -> list[Notice]:
        with self._db.connection() as conn:
            if include_sample:
                rows = conn.execute(
                    "SELECT * FROM notices ORDER BY posted_at DESC, id DESC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM notices WHERE is_sample=0 ORDER BY posted_at DESC, id DESC"
                ).fetchall()
        return [self._notice(r) for r in rows]

    def list_cards(self) -> list[Notice]:
        with self._db.connection() as conn:
            names = [r["name"] for r in conn.execute("PRAGMA table_info(notices)")]
            head = f"substr(body_text, 1, {CARD_BODY_CHARS}) AS body_text"
            # 카드는 번호만으로 찾지 못하는 것이 있을 때만 장부를 본다
            lost = (
                """CASE WHEN deadline_ids_json GLOB '*"lost": "[a-z]*' """
                """OR deadline_ids_json GLOB '*"was_asked": true*' """
                "THEN deadline_ids_json ELSE '{}' END AS deadline_ids_json"
            )
            short = {"body_text": head, "deadline_ids_json": lost}
            fields = ", ".join(short.get(n, n) for n in names)
            rows = conn.execute(
                f"SELECT {fields} FROM notices WHERE is_sample=0 ORDER BY posted_at DESC, id DESC"
            ).fetchall()
        return [self._notice(r) for r in rows]

    def list_from(self, analysis_source: str) -> list[Notice]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM notices WHERE is_sample=0 AND analysis_source=? "
                "ORDER BY posted_at DESC, id DESC",
                (analysis_source,),
            ).fetchall()
        return [self._notice(r) for r in rows]

    def sync_states(self) -> dict[str, NoticeSyncState]:
        with self._db.connection() as conn:
            rows = conn.execute("SELECT * FROM notice_sync_state").fetchall()
        return {r["notice_id"]: _sync_state_from_row(r) for r in rows}

    def list_body_texts(self) -> dict[str, str]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT id, substr(body_text, 1, ?) AS text FROM notices WHERE is_sample=0",
                (SEARCHED_BODY_CHARS,),
            ).fetchall()
        return {r["id"]: r["text"] for r in rows}

    def revision(self) -> int:
        with self._db.connection() as conn:
            return int(conn.execute("SELECT value FROM notice_revision").fetchone()["value"])

    def get_many(self, notice_ids: Collection[str]) -> dict[str, Notice]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM notices WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(sorted(notice_ids)),),
            ).fetchall()
        return {r["id"]: self._notice(r) for r in rows}

    def get_by_id(self, notice_id: str) -> Notice | None:
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM notices WHERE id=?", (notice_id,)).fetchone()
        return self._notice(row) if row else None

    def count_real(self) -> int:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM notices WHERE is_sample=0 AND analysis_source!='spam'"
            ).fetchone()
        return int(row["cnt"]) if row else 0

    def count_detailed_real(self) -> int:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM notices "
                "WHERE is_sample=0 AND detail_fetched=1 AND analysis_source!='spam'"
            ).fetchone()
        return int(row["cnt"]) if row else 0

    def list_pending_details(
        self, *, limit: int = 50, now_iso: str = "", max_attempts: int = 5
    ) -> list[Notice]:
        with self._db.connection() as conn:
            if now_iso:
                rows = conn.execute(
                    """
                    SELECT n.* FROM notices n
                    LEFT JOIN notice_sync_state s ON s.notice_id = n.id
                    WHERE n.is_sample=0
                      AND n.detail_fetched=0
                      AND n.analysis_source!='spam'
                      AND (s.attempt_count IS NULL OR s.attempt_count < ?)
                      AND (
                          s.next_attempt_at IS NULL
                          OR s.next_attempt_at=''
                          OR s.next_attempt_at <= ?
                      )
                    ORDER BY n.posted_at DESC, n.id DESC LIMIT ?
                    """,
                    (max_attempts, now_iso, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM notices "
                    "WHERE is_sample=0 AND detail_fetched=0 AND analysis_source!='spam' "
                    "ORDER BY posted_at DESC, id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [self._notice(r) for r in rows]

    def find_by_source_url(self, source_url: str) -> Notice | None:
        if not source_url:
            return None
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM notices WHERE source_url=? LIMIT 1", (source_url,)
            ).fetchone()
        return self._notice(row) if row else None

    def forget(self, notice_id: str) -> None:
        """가려 둔 글을 지운다. 다음에 목록에서 보면 새 글로 읽는다. 찜은 남긴다."""
        with self._db.connection() as conn:
            conn.execute("DELETE FROM notices WHERE id=? AND analysis_source='spam'", (notice_id,))
            conn.execute("DELETE FROM notice_sync_state WHERE notice_id=?", (notice_id,))

    def mark_listed(self, notice_ids: list[str], now_iso: str, before: str) -> None:
        """목록에서 본 때를 적는다. 공지가 바뀐 셈이 되므로 `before` 뒤에 적은 것은 그대로 둔다."""
        with self._db.connection() as conn:
            conn.executemany(
                "UPDATE notices SET fetched_at=? WHERE id=? AND fetched_at<?",
                [(now_iso, notice_id, before) for notice_id in notice_ids],
            )

    def purge_samples(self) -> int:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT id FROM notices WHERE is_sample=1 OR analysis_source='seed'"
            ).fetchall()
            sample_ids = [r["id"] for r in rows]
            if not sample_ids:
                return 0
            placeholders = ",".join("?" for _ in sample_ids)
            conn.execute(f"DELETE FROM bookmarks WHERE notice_id IN ({placeholders})", sample_ids)
            conn.execute(
                f"DELETE FROM notice_sync_state WHERE notice_id IN ({placeholders})", sample_ids
            )
            cur = conn.execute(f"DELETE FROM notices WHERE id IN ({placeholders})", sample_ids)
            return cur.rowcount

    def get_sync_state(self, notice_id: str) -> NoticeSyncState | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM notice_sync_state WHERE notice_id=?", (notice_id,)
            ).fetchone()
        return _sync_state_from_row(row) if row else None

    def save_sync_state(self, state: NoticeSyncState) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO notice_sync_state (
                    notice_id, attempt_count, next_attempt_at, last_analyzed_hash,
                    assets_complete, ai_attempt_hash, ai_attempts, ai_succeeded,
                    last_ai_attempt_at, asset_retry_hash, asset_retries, needs_reread,
                    reread_can_wait, last_error, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(notice_id) DO UPDATE SET
                    attempt_count=excluded.attempt_count,
                    next_attempt_at=excluded.next_attempt_at,
                    last_analyzed_hash=excluded.last_analyzed_hash,
                    assets_complete=excluded.assets_complete,
                    ai_attempt_hash=excluded.ai_attempt_hash,
                    ai_attempts=excluded.ai_attempts,
                    ai_succeeded=excluded.ai_succeeded,
                    last_ai_attempt_at=excluded.last_ai_attempt_at,
                    asset_retry_hash=excluded.asset_retry_hash,
                    asset_retries=excluded.asset_retries,
                    needs_reread=excluded.needs_reread,
                    reread_can_wait=excluded.reread_can_wait,
                    last_error=excluded.last_error,
                    updated_at=excluded.updated_at
                """,
                (
                    state.notice_id,
                    int(state.attempt_count),
                    state.next_attempt_at,
                    state.last_analyzed_hash,
                    int(state.assets_complete),
                    state.ai_attempt_hash,
                    int(state.ai_attempts),
                    int(state.ai_succeeded),
                    state.last_ai_attempt_at,
                    state.asset_retry_hash,
                    int(state.asset_retries),
                    int(state.needs_reread),
                    int(state.reread_can_wait),
                    state.last_error,
                    state.updated_at or _now_iso(),
                ),
            )

    def list_reread_notices(
        self, *, now_iso: str, max_attempts: int = 5, limit: int = 24
    ) -> list[Notice]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT n.* FROM notices n
                JOIN notice_sync_state s ON s.notice_id = n.id
                WHERE n.is_sample=0
                  AND n.analysis_source!='spam'
                  AND n.detail_fetched=1
                  AND s.needs_reread=1
                  AND s.attempt_count < ?
                  AND (s.next_attempt_at='' OR s.next_attempt_at <= ?)
                ORDER BY n.updated_at DESC, n.posted_at DESC, n.id DESC
                LIMIT ?
                """,
                (max_attempts, now_iso, limit),
            ).fetchall()
        return [self._notice(r) for r in rows]

    def list_incomplete_asset_notices(
        self, *, now_iso: str, max_retries: int = 3, limit: int = 24
    ) -> list[Notice]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT n.* FROM notices n
                JOIN notice_sync_state s ON s.notice_id = n.id
                WHERE n.is_sample=0
                  AND n.analysis_source!='spam'
                  AND n.detail_fetched=1
                  AND s.assets_complete=0
                  AND s.needs_reread=0
                  AND s.last_error!='incomplete_assets_on_reanalysis'
                  AND s.asset_retries < ?
                  AND (s.next_attempt_at='' OR s.next_attempt_at <= ?)
                ORDER BY n.posted_at DESC, n.id DESC
                LIMIT ?
                """,
                (max_retries, now_iso, limit),
            ).fetchall()
        return [self._notice(r) for r in rows]

    def resume_cut_reads(self, now_iso: str, in_an_hour: str) -> int:
        """읽는 도중에 서버가 꺼져 쉬고 있는 공지를 다시 줄에 세운다. 서버를 켤 때 부른다.

        처음 끊긴 것은 바로, 거듭 끊긴 것은 한 시간 뒤에 읽는다. 읽을 때마다 서버를 죽이는
        공지가 있어도 잇달아 죽지 않는다. 횟수는 그대로 두어 끝이 있다.
        """
        with self._db.connection() as conn:
            return conn.execute(
                """
                UPDATE notice_sync_state SET
                    -- 한 번 읽은 글은 원문부터 다시 견준다. 그대로면 AI를 부르지 않는다
                    reread_can_wait=CASE WHEN needs_reread=1 OR assets_complete=0
                        THEN reread_can_wait ELSE 0 END,
                    needs_reread=CASE WHEN last_error='in_progress' AND EXISTS (
                        SELECT 1 FROM notices n WHERE n.id=notice_id AND n.detail_fetched=1
                    ) THEN 1 ELSE needs_reread END,
                    next_attempt_at=CASE WHEN max(attempt_count, ai_attempts) <= 1
                        THEN '' ELSE min(next_attempt_at, ?) END,
                    last_ai_attempt_at='',
                    last_error='cut'
                WHERE last_error IN ('in_progress', 'ai_in_progress') AND next_attempt_at > ?
                """,
                (in_an_hour, now_iso),
            ).rowcount

    def _is_first(self, flag: str) -> bool:
        with self._db.connection() as conn:
            done = conn.execute("INSERT OR IGNORE INTO sync_flags (name) VALUES (?)", (flag,))
            return done.rowcount == 1

    def read_again_once(self, flag: str, notice_ids: list[str]) -> int:
        """고른 공지를 AI가 다시 읽게 한다. 같은 이름으로는 한 번만 한다."""
        return self.read_again(notice_ids) if self._is_first(flag) else 0

    def read_again(self, notice_ids: list[str]) -> int:
        """고른 공지를 다시 읽을 줄에 세운다. 미리 읽은 답이 있으면 그것을 쓴다."""
        with self._db.connection() as conn:
            return sum(
                conn.execute(
                    "UPDATE notice_sync_state SET ai_succeeded=0, ai_attempts=0, "
                    "last_ai_attempt_at='', next_attempt_at='', last_error='', asset_retries=0, "
                    "ai_attempt_hash=(SELECT content_hash FROM notices WHERE id=notice_id) "
                    # 학교가 막았거나 내린 글은 쉬게 둔다
                    "WHERE notice_id=? AND last_error NOT LIKE '%http_403%' AND last_error!='gone'",
                    (notice_id,),
                ).rowcount
                for notice_id in notice_ids
            )

    def lacks_ai_mark(self, notice_id: str) -> bool:
        """무엇을 분석했는지 적혀 있지 않아 AI가 다시 읽을 줄에 들지 못하는가. 막힌 글은 뺀다."""
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM notices n LEFT JOIN notice_sync_state s ON s.notice_id = n.id "
                "WHERE n.id=? AND (n.content_hash='' OR s.notice_id IS NULL) "
                "AND COALESCE(s.last_error, '') NOT LIKE '%http_403%' "
                "AND COALESCE(s.last_error, '') != 'gone'",
                (notice_id,),
            ).fetchone()
        return row is not None

    def reread_pages_once(self, flag: str, notice_ids: list[str]) -> int:
        """고른 공지의 원문을 다시 받게 한다. 내용이 그대로면 AI는 부르지 않는다. 한 번만 한다."""
        return self.reread_pages(notice_ids) if self._is_first(flag) else 0

    def reread_pages(self, notice_ids: list[str]) -> int:
        with self._db.connection() as conn:
            return sum(
                conn.execute(
                    "INSERT INTO notice_sync_state "
                    "(notice_id, needs_reread, reread_can_wait, updated_at) "
                    "VALUES (?, 1, 1, ?) ON CONFLICT(notice_id) DO UPDATE SET "
                    # 학교가 고쳐 이미 줄에 선 글은 계속 먼저다
                    "reread_can_wait=(needs_reread=0 OR reread_can_wait=1), needs_reread=1, "
                    "attempt_count=0, next_attempt_at='', asset_retries=0",
                    (notice_id, _now_iso()),
                ).rowcount
                for notice_id in notice_ids
            )

    def list_ai_retry_candidates(
        self, *, now_iso: str, max_ai_attempts: int = 5, limit: int = 20, since: str = ""
    ) -> list[Notice]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT n.* FROM notices n
                LEFT JOIN notice_sync_state s ON s.notice_id = n.id
                WHERE n.is_sample=0
                  AND n.analysis_source!='spam'
                  AND n.detail_fetched=1
                  AND n.posted_at >= ?
                  AND (s.next_attempt_at IS NULL OR s.next_attempt_at='' OR s.next_attempt_at <= ?)
                  AND (s.assets_complete IS NULL OR s.assets_complete=1 OR s.asset_retries < 3)
                  AND (s.needs_reread IS NULL OR s.needs_reread=0 OR s.attempt_count >= 5)
                  AND (
                      n.analysis_source='rule'
                      OR (
                          s.ai_attempt_hash != ''
                          AND s.ai_attempt_hash = n.content_hash
                          AND s.ai_succeeded=0
                      )
                  )
                  AND (
                      s.ai_attempt_hash IS NULL
                      OR s.ai_attempt_hash != n.content_hash
                      OR s.ai_attempts < ?
                  )
                ORDER BY (n.analysis_source='rule' OR n.deadlines_json='[]') DESC,
                         -- 마감이 가까운 공지부터. 학생이 고칠 틈 없이 지나가지 않게 한다
                         (SELECT MIN(json_extract(d.value, '$.ends_at'))
                            FROM json_each(n.deadlines_json) d
                           WHERE json_extract(d.value, '$.kind') IN ('apply', 'document')
                             AND json_extract(d.value, '$.ends_at') >= ?) ASC NULLS LAST,
                         n.posted_at DESC, n.id DESC
                LIMIT ?
                """,
                (since, now_iso, max_ai_attempts, now_iso[:10], limit),
            ).fetchall()
        return [self._notice(r) for r in rows]

    def sanitize_stored_notices(self) -> int:
        """시작 시 기존 저장된 공지의 개인정보를 가리고 광고 글·제목 꼬리표를 정리한다."""
        redactor = self._redactor
        updated_count = 0
        with self._db.connection() as conn:
            conn.execute(
                "DELETE FROM notice_bodies WHERE notice_id IN "
                "(SELECT id FROM notices WHERE analysis_source='spam')"
            )
            rows = conn.execute(
                "SELECT id, title, summary, body_text, apply_method, eligibility_json, "
                "deadlines_json, deadline_ids_json, attachments_json, images_json, topics_json, "
                "benefit_text, "
                "analysis_source, detail_fetched FROM notices"
            ).fetchall()
            for row in rows:
                nid = row["id"]
                orig_title = row["title"] or ""
                cleaned_title = redactor.redact(clean_notice_title(orig_title) or orig_title)

                if row["analysis_source"] == "spam" or looks_like_ad(cleaned_title):
                    needs_spam_scrub = (
                        row["analysis_source"] != "spam"
                        or cleaned_title != orig_title
                        or bool(row["body_text"])
                        or bool(row["summary"])
                        or bool(row["benefit_text"])
                        or row["deadlines_json"] != "[]"
                        or row["attachments_json"] != "[]"
                        or row["images_json"] != "[]"
                        or row["topics_json"] != "[]"
                    )
                    if needs_spam_scrub:
                        conn.execute(
                            """
                            UPDATE notices SET
                                title=?, summary='', body_text='', benefit_text='',
                                apply_method='', apply_url='', eligibility_json='{}',
                                deadlines_json='[]', attachments_json='[]', images_json='[]',
                                topics_json='[]', confidence=0.0, analysis_source='spam',
                                deadline_ids_json='{}',
                                detail_fetched=1
                            WHERE id=?
                            """,
                            (cleaned_title, nid),
                        )
                        updated_count += 1
                    continue

                new_body = redactor.redact(row["body_text"] or "")
                new_summary = redactor.redact(row["summary"] or "")
                new_apply = redactor.redact(row["apply_method"] or "")
                new_benefit = redactor.redact(row["benefit_text"] or "")

                elig_changed = False
                new_elig_json = row["eligibility_json"] or "{}"
                try:
                    who = EligibilityCriteria.from_dict(json.loads(new_elig_json))
                    hidden = who.map_text(redactor.redact)
                    if hidden != who:
                        elig_changed = True
                        new_elig_json = json.dumps(hidden.to_dict(), ensure_ascii=False)
                except ValueError:
                    pass

                deadlines_changed = False
                new_deadlines_json = row["deadlines_json"] or "[]"
                try:
                    d_list = json.loads(new_deadlines_json)
                    if isinstance(d_list, list):
                        for item in d_list:
                            for key in ("evidence_quote", "label"):
                                if isinstance(item, dict) and item.get(key):
                                    rq = redactor.redact(str(item[key]))
                                    if rq != item[key]:
                                        item[key] = rq
                                        deadlines_changed = True
                        if deadlines_changed:
                            new_deadlines_json = json.dumps(d_list, ensure_ascii=False)
                except ValueError:
                    pass

                ids = json.loads(row["deadline_ids_json"] or "{}")
                new_ids = ids | Ledger.from_dict(ids).map_text(redactor.redact).to_dict()
                for item in new_ids.get("last", []):
                    for key in ("evidence_quote", "label"):
                        item[key] = redactor.redact(str(item.get(key, "")))
                new_ids_json = json.dumps(new_ids, ensure_ascii=False) if ids else "{}"
                deadlines_changed |= new_ids_json != (row["deadline_ids_json"] or "{}")

                atts_changed = False
                new_atts_json = row["attachments_json"] or "[]"
                try:
                    a_list = json.loads(new_atts_json)
                    if isinstance(a_list, list):
                        for item in a_list:
                            if isinstance(item, dict):
                                if item.get("filename"):
                                    cf = redactor.redact(
                                        clean_attachment_filename(str(item["filename"]))
                                        or str(item["filename"])
                                    )
                                    if cf != item["filename"]:
                                        item["filename"] = cf
                                        atts_changed = True
                                if item.get("extracted_preview"):
                                    rp = redactor.redact(str(item["extracted_preview"]))
                                    if rp != item["extracted_preview"]:
                                        item["extracted_preview"] = rp
                                        atts_changed = True
                        if atts_changed:
                            new_atts_json = json.dumps(a_list, ensure_ascii=False)
                except ValueError:
                    pass

                if (
                    cleaned_title != orig_title
                    or new_body != (row["body_text"] or "")
                    or new_summary != (row["summary"] or "")
                    or new_apply != (row["apply_method"] or "")
                    or new_benefit != (row["benefit_text"] or "")
                    or elig_changed
                    or deadlines_changed
                    or atts_changed
                ):
                    conn.execute(
                        """
                        UPDATE notices SET
                            title=?, summary=?, body_text=?, apply_method=?, benefit_text=?,
                            eligibility_json=?, deadlines_json=?, attachments_json=?,
                            deadline_ids_json=?
                        WHERE id=?
                        """,
                        (
                            cleaned_title,
                            new_summary,
                            new_body,
                            new_apply,
                            new_benefit,
                            new_elig_json,
                            new_deadlines_json,
                            new_atts_json,
                            new_ids_json,
                            nid,
                        ),
                    )
                    updated_count += 1

            cache_rows = conn.execute(
                "SELECT content_hash, payload_json FROM analysis_cache"
            ).fetchall()
            for crow in cache_rows:
                try:
                    payload_obj = json.loads(crow["payload_json"] or "{}")
                except ValueError:
                    continue
                if not isinstance(payload_obj, dict):
                    continue
                raw_atts = payload_obj.get("attachment_texts")
                if not isinstance(raw_atts, list):
                    continue
                cache_changed = False
                for pair in raw_atts:
                    if isinstance(pair, list) and len(pair) == 2 and isinstance(pair[1], str):
                        redacted_txt = redactor.redact(pair[1])
                        if redacted_txt != pair[1]:
                            pair[1] = redacted_txt
                            cache_changed = True
                if cache_changed:
                    conn.execute(
                        "UPDATE analysis_cache SET payload_json=? WHERE content_hash=?",
                        (json.dumps(payload_obj, ensure_ascii=False), crow["content_hash"]),
                    )
                    updated_count += 1
        return updated_count

    def get_cached_analysis(self, content_hash: str) -> dict[str, object] | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM analysis_cache WHERE content_hash=?", (content_hash,)
            ).fetchone()
        if not row:
            return None
        try:
            return json.loads(row["payload_json"])
        except ValueError:
            return None

    def save_cached_analysis(
        self, content_hash: str, source: str, payload: dict[str, object]
    ) -> None:
        sanitized = dict(payload)
        raw_atts = sanitized.get("attachment_texts")
        if isinstance(raw_atts, list):
            cleaned_pairs: list[list[str]] = []
            for item in raw_atts:
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    cleaned_pairs.append([str(item[0]), self._redactor.redact(str(item[1] or ""))])
            sanitized["attachment_texts"] = cleaned_pairs
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO analysis_cache (content_hash, source, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(content_hash) DO UPDATE SET
                    source=excluded.source,
                    payload_json=excluded.payload_json,
                    created_at=excluded.created_at
                """,
                (content_hash, source, json.dumps(sanitized, ensure_ascii=False), _now_iso()),
            )


# 한 사람에 대해 저장하는 표. 새로 만들면 여기에 넣어야 탈퇴할 때 함께 지워진다
_OF_STUDENT = (
    "bookmarks",
    "push_subscriptions",
    "push_sent",
    "opening_watches",
    "term_steps",
)


class SqliteStudentRepository(StudentRepository):
    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def _from_row(self, row) -> StudentProfile:
        purposes: list[NoticePurpose] = []
        for raw in json.loads(row["purposes_json"] or "[]"):
            try:
                purposes.append(NoticePurpose(raw))
            except ValueError:
                continue
        return StudentProfile(
            id=row["id"],
            kakao_id=row["kakao_id"],
            nickname=row["nickname"],
            auth_mode=row["auth_mode"],
            college=row["college"],
            department=row["department"],
            second_department=row["second_department"],
            second_college=row["second_college"],
            enrollment=row["enrollment"],
            grade=int(row["grade"]),
            grade_saved_on=row["grade_saved_on"],
            purposes=tuple(purposes),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            terms_version=row["terms_version"],
            terms_agreed_at=row["terms_agreed_at"],
        )

    def get_by_id(self, student_id: str) -> StudentProfile | None:
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM students WHERE id=?", (student_id,)).fetchone()
        return self._from_row(row) if row else None

    def get_by_kakao_id(self, kakao_id: str) -> StudentProfile | None:
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM students WHERE kakao_id=?", (kakao_id,)).fetchone()
        return self._from_row(row) if row else None

    def save(self, profile: StudentProfile) -> StudentProfile:
        now = _now_iso()
        is_new = not profile.created_at
        profile.created_at = profile.created_at or now
        profile.updated_at = now
        with self._db.connection() as conn:
            if (
                not is_new
                and not conn.execute("SELECT 1 FROM students WHERE id=?", (profile.id,)).fetchone()
            ):
                return profile  # 그사이 탈퇴했다. 다시 만들지 않는다
            conn.execute(
                """
                INSERT INTO students (
                    id, kakao_id, nickname, auth_mode, college, department,
                    second_department, second_college, enrollment, grade, purposes_json,
                    created_at, updated_at, terms_version, terms_agreed_at, grade_saved_on
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    kakao_id=COALESCE(excluded.kakao_id, students.kakao_id),
                    nickname=excluded.nickname,
                    auth_mode=excluded.auth_mode,
                    college=excluded.college,
                    department=excluded.department,
                    second_department=excluded.second_department,
                    second_college=excluded.second_college,
                    enrollment=excluded.enrollment,
                    grade=excluded.grade,
                    purposes_json=excluded.purposes_json,
                    updated_at=excluded.updated_at,
                    terms_version=excluded.terms_version,
                    terms_agreed_at=excluded.terms_agreed_at,
                    grade_saved_on=excluded.grade_saved_on
                """,
                (
                    profile.id,
                    profile.kakao_id,
                    profile.nickname,
                    profile.auth_mode,
                    profile.college,
                    profile.department,
                    profile.second_department,
                    profile.second_college,
                    profile.enrollment,
                    profile.grade,
                    json.dumps([p.value for p in profile.purposes]),
                    profile.created_at,
                    profile.updated_at,
                    profile.terms_version,
                    profile.terms_agreed_at,
                    profile.grade_saved_on,
                ),
            )
        return profile

    def touch(self, student_id: str) -> None:
        with self._db.connection() as conn:
            conn.execute("UPDATE students SET updated_at=? WHERE id=?", (_now_iso(), student_id))

    def delete(self, student_id: str) -> None:
        with self._db.connection() as conn:
            self._delete_all(conn, [student_id])
        # 바뀌기 전 내용이 남는 WAL 파일도 비운다
        with self._db.connection() as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def delete_inactive(self, *, guest_before: str, member_before: str) -> int:
        """오래 쓰지 않은 손님과 회원을 지운다. 지운 사람 수를 돌려준다."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT id FROM students WHERE updated_at < "
                "CASE WHEN kakao_id IS NULL THEN ? ELSE ? END "
                # 기다리는 공지가 있는 손님은 그 기다림이 끝날 때까지 둔다
                "AND NOT (kakao_id IS NULL AND id IN (SELECT student_id FROM opening_watches))",
                (guest_before, member_before),
            ).fetchall()
            ids = [r["id"] for r in rows]
            self._delete_all(conn, ids)
            for table in _OF_STUDENT:
                conn.execute(
                    f"DELETE FROM {table} WHERE student_id NOT IN (SELECT id FROM students)"
                )
        return len(ids)

    @staticmethod
    def _delete_all(conn, student_ids: list[str]) -> None:
        """한 사람에 대해 저장한 것을 한 번에 지운다. 표를 새로 만들면 여기에도 넣는다."""
        for student_id in student_ids:
            for table in _OF_STUDENT:
                conn.execute(f"DELETE FROM {table} WHERE student_id=?", (student_id,))
            conn.execute("DELETE FROM students WHERE id=?", (student_id,))


KEEP_AT_ONCE = 200  # 번호를 한 번에 적는 찜의 수. 적는 동안 다른 요청이 기다린다
PICK_KEY = "notice:"  # `term_steps`에서 등록한 마감의 자리. 가이드의 일은 `상황:학기`다


def _more_json(item: BookmarkItem) -> str:
    return json.dumps([[p.label, p.ends_at] for p in item.more], ensure_ascii=False)


def _pick_ids_json(item: BookmarkItem) -> str:
    ids = {pick_mark(p.label, p.ends_at): p.deadline_id for p in item.picks if p.deadline_id}
    return json.dumps(ids, ensure_ascii=False)


class SqliteBookmarkRepository(BookmarkRepository):
    """찜과 등록한 마감. 맨 앞 마감을 끝낸 때는 `applied_at`에, 나머지는 `term_steps`에 적는다.

    `more_json`에 함께 적으면 되돌린 옛 판이 읽지 못한다.
    """

    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def list_for_student(self, student_id: str) -> list[BookmarkItem]:
        with self._db.connection() as conn:
            return self._read(conn, student_id)

    @staticmethod
    def _read(conn: sqlite3.Connection, student_id: str) -> list[BookmarkItem]:
        rows = conn.execute(
            "SELECT * FROM bookmarks WHERE student_id=? "
            "ORDER BY selected_ends_at ASC, created_at DESC",
            (student_id,),
        ).fetchall()
        marks = conn.execute(
            "SELECT task_key, step, done_at FROM term_steps "
            "WHERE student_id=? AND substr(task_key, 1, ?)=?",
            (student_id, len(PICK_KEY), PICK_KEY),
        ).fetchall()
        done = {(m["task_key"], m["step"]): m["done_at"] for m in marks}
        # 이름과 때로 적어 둔다. 앞 판의 코드가 등록을 바꾸면 옛 번호는 저절로 쓰이지 않는다
        ids = {r["notice_id"]: json.loads(r["pick_ids_json"]) for r in rows}

        def done_at(row: sqlite3.Row, label: str, ends_at: str) -> str:
            # 끝낸 마감이 늘 맨 앞에 선다. 맨 앞이 비었는데 나머지에 표시가 있으면, 되돌린 옛 판이
            # 신청을 물리면서 이 표를 몰라 남겨 둔 것이다
            if not row["applied_at"]:
                return ""
            return done.get((PICK_KEY + row["notice_id"], pick_mark(label, ends_at)), "")

        return [
            BookmarkItem(
                student_id=r["student_id"],
                notice_id=r["notice_id"],
                selected_deadline_label=r["selected_deadline_label"],
                selected_ends_at=r["selected_ends_at"],
                memo=r["memo"],
                created_at=r["created_at"],
                applied_at=r["applied_at"],
                more=tuple(
                    PickedDeadline(
                        label,
                        ends_at,
                        done_at(r, label, ends_at),
                        ids[r["notice_id"]].get(pick_mark(label, ends_at), ""),
                    )
                    for label, ends_at in json.loads(r["more_json"])
                ),
                selected_deadline_id=ids[r["notice_id"]].get(
                    pick_mark(r["selected_deadline_label"], r["selected_ends_at"]), ""
                ),
            )
            for r in rows
        ]

    def set_applied(self, student_id: str, notice_id: str, applied_at: str) -> bool:
        with self._db.connection() as conn:
            cur = conn.execute(
                # 이미 신청한 것을 다시 눌러도 처음 신청한 때를 지킨다
                "UPDATE bookmarks SET applied_at="
                "CASE WHEN :at='' OR applied_at='' OR :at<applied_at THEN :at ELSE applied_at END "
                "WHERE student_id=:student AND notice_id=:notice",
                {"at": applied_at, "student": student_id, "notice": notice_id},
            )
            return cur.rowcount > 0

    def save(self, item: BookmarkItem) -> BookmarkItem:
        with self._db.connection() as conn:
            self._write(conn, item)
            left = [p.label for p in item.picks if not p.done_at]
            drop_untold(conn, item.student_id, item.notice_id, left)
        return item

    @staticmethod
    def _write(conn: sqlite3.Connection, item: BookmarkItem) -> None:
        conn.execute(
            """
            INSERT INTO bookmarks (
                student_id, notice_id, selected_deadline_label,
                selected_ends_at, memo, created_at, applied_at, more_json, pick_ids_json
            ) SELECT id, ?, ?, ?, ?, ?, ?, ?, ? FROM students WHERE id=?
            ON CONFLICT(student_id, notice_id) DO UPDATE SET
                selected_deadline_label=excluded.selected_deadline_label,
                selected_ends_at=excluded.selected_ends_at,
                memo=excluded.memo,
                applied_at=excluded.applied_at,
                more_json=excluded.more_json,
                pick_ids_json=excluded.pick_ids_json
            """,
            (
                item.notice_id,
                item.selected_deadline_label,
                item.selected_ends_at,
                item.memo,
                item.created_at or _now_iso(),
                item.applied_at,
                _more_json(item),
                _pick_ids_json(item),
                item.student_id,
            ),
        )
        key = PICK_KEY + item.notice_id
        conn.execute(
            "DELETE FROM term_steps WHERE student_id=? AND task_key=?", (item.student_id, key)
        )
        conn.executemany(
            "INSERT OR IGNORE INTO term_steps (student_id, task_key, step, done_at) "
            "SELECT id, ?, ?, ? FROM students WHERE id=?",
            [
                (key, pick_mark(p.label, p.ends_at), p.done_at, item.student_id)
                for p in item.more
                if p.done_at
            ],
        )

    def registered_by_student(self) -> Iterator[list[BookmarkItem]]:
        """한 사람이 일정에 등록한 찜. 사람마다 따로 읽어 오래 잠그지 않는다."""
        with self._db.connection() as conn:
            people = conn.execute(
                "SELECT DISTINCT student_id FROM bookmarks WHERE selected_ends_at!=''"
            ).fetchall()
        for row in people:
            yield [bm for bm in self.list_for_student(row["student_id"]) if bm.is_registered]

    def without_ids(self) -> list[BookmarkItem]:
        """번호가 없는 마감이 하나라도 있는 찜."""
        every = (bm for items in self.registered_by_student() for bm in items)
        return [bm for bm in every if any(not p.deadline_id for p in bm.picks)]

    def forget_ids(self, notice_id: str, had: Callable[[str, str, str], bool]) -> int:
        """`had(번호, 이름, 때)`가 아니라고 한 등록에서 번호를 뗀다. 뗀 찜의 수를 돌려준다."""
        changed = []
        for items in self.registered_by_student():
            for bm in items:
                picks = [
                    replace(p, deadline_id="")
                    if p.deadline_id.rpartition(":")[0] == notice_id
                    and not had(p.deadline_id.rpartition(":")[2], p.label, p.ends_at)
                    else p
                    for p in bm.picks
                ]
                if picks != list(bm.picks):
                    changed.append((bm.with_picks(picks), bm))
        return self.keep_ids(changed)

    def keep_ids(self, changed: Sequence[tuple[BookmarkItem, BookmarkItem]]) -> int:
        """번호만 더 적는다. 등록한 이름, 때, 끝낸 표시는 건드리지 않는다. 적은 수를 돌려준다.

        짝은 (적을 찜, 읽었을 때의 찜)이다. 그사이 학생이 등록을 바꿨으면 적지 않는다. 다음에 다시
        잇는다. 찜마다 따로 적으면 그만큼 디스크를 기다리므로 묶어서 적는다.
        """
        rows = [
            (
                _pick_ids_json(item),
                item.student_id,
                item.notice_id,
                was.selected_deadline_label,
                was.selected_ends_at,
                _more_json(was),
            )
            for item, was in changed
        ]
        kept = 0
        for i in range(0, len(rows), KEEP_AT_ONCE):
            with self._db.connection() as conn:
                kept += conn.executemany(
                    "UPDATE bookmarks SET pick_ids_json=? WHERE student_id=? AND notice_id=? "
                    "AND selected_deadline_label=? AND selected_ends_at=? AND more_json=?",
                    rows[i : i + KEEP_AT_ONCE],
                ).rowcount
        return kept

    def students_who_registered(self, notice_ids: Collection[str]) -> list[str]:
        """이 공지들에 마감을 등록한 사람. 알림을 켜지 않은 사람도 든다."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT DISTINCT student_id FROM bookmarks WHERE selected_ends_at!='' "
                "AND notice_id IN (SELECT value FROM json_each(?))",
                (json.dumps(sorted(notice_ids)),),
            ).fetchall()
        return [str(r["student_id"]) for r in rows]

    def notices_registered_on(self, days: Collection[str]) -> set[str]:
        """이날 끝나는 마감을 누군가 등록해 둔 공지."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "WITH days AS (SELECT value AS day FROM json_each(?)) "
                "SELECT notice_id FROM bookmarks "
                "WHERE substr(selected_ends_at, 1, 10) IN (SELECT day FROM days) UNION "
                "SELECT b.notice_id FROM bookmarks b, json_each(b.more_json) m "
                "WHERE substr(json_extract(m.value, '$[1]'), 1, 10) IN (SELECT day FROM days)",
                (json.dumps(sorted(days)),),
            ).fetchall()
        return {str(r["notice_id"]) for r in rows}

    def move_deadlines(
        self,
        student_id: str,
        saved_as: Collection[str],
        moved: Sequence[MovedDeadline],
        notice_id: str,
        day: str,
    ) -> None:
        """등록한 마감을 새 날로 옮기고, 기기마다 알릴 것을 적는다. 둘은 함께 남거나 함께 없다.

        `saved_as`는 이 공지와 사본들이다. 지금 옛 날로 적혀 있는 것만 옮긴다. 옮길 것을 고른 뒤에
        지운 찜은 되살리지 않고, 끝냈거나 다시 고른 마감은 건드리지 않는다.
        """
        news = {(m.label, m.known): m.now for m in moved}
        old: dict[str, str] = {}

        def follow(pick: PickedDeadline) -> PickedDeadline:
            now = news.get((pick.label, pick.ends_at))
            if now is None or pick.done_at:
                return pick
            old[pick.label] = pick.ends_at
            return replace(pick, ends_at=now)

        with self._db.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for item in self._read(conn, student_id):
                if item.notice_id not in saved_as:
                    continue
                picks = tuple(follow(p) for p in item.picks)
                if picks != item.picks:
                    self._write(conn, item.with_picks(picks))
            leave_untold(conn, student_id, notice_id, old, day)

    def delete(self, student_id: str, notice_id: str) -> bool:
        with self._db.connection() as conn:
            cur = conn.execute(
                "DELETE FROM bookmarks WHERE student_id=? AND notice_id=?",
                (student_id, notice_id),
            )
            conn.execute(
                "DELETE FROM term_steps WHERE student_id=? AND task_key=?",
                (student_id, PICK_KEY + notice_id),
            )
            drop_untold(conn, student_id, notice_id)
            return cur.rowcount > 0


def _menu_days(days_json: str) -> list[DailyCafeteriaMenu]:
    days = []
    for raw_day in json.loads(days_json or "[]"):
        corners = tuple(
            MealCorner(
                name=str(c.get("name", "")),
                price=str(c.get("price", "")),
                operating_time=str(c.get("operating_time", "")),
                items=tuple(str(x) for x in c.get("items", [])),
            )
            for c in raw_day.get("corners", [])
        )
        days.append(
            DailyCafeteriaMenu(
                date=str(raw_day.get("date", "")),
                weekday=str(raw_day.get("weekday", "")),
                corners=corners,
                note=str(raw_day.get("note", "")),
            )
        )
    return days


class SqliteCampusInfoRepository(CampusInfoRepository):
    _SAMPLE_MEAL_MARKERS = (
        "한식 코너 (동기화 대기)",
        "실시간 광운대 식단 수집 대기 중",
        "우측 동기화 버튼으로 즉시 조회 가능",
    )
    _SAMPLE_CALENDAR_EVENTS = frozenset(
        {
            ("2027-02-10", "2027-02-12", "다전공·부전공 신청 기간"),
            ("2027-02-10", "2027-02-26", "2027-1학기 일반휴학 신청 기간"),
            ("2027-02-15", "2027-02-26", "2027-1학기 등록금 본 납부"),
            ("2027-02-18", "2027-02-19", "2~4학년 본 수강신청"),
            ("2027-03-02", "2027-03-02", "2027학년도 1학기 개강"),
            ("2027-03-02", "2027-03-08", "수강신청 확인 및 정정 기간"),
        }
    )

    def __init__(self, db: SqliteManager) -> None:
        self._db = db

    def purge_samples(self) -> None:
        with self._db.connection() as conn:
            meal_rows = conn.execute("SELECT week_key, days_json FROM cafeteria_menus").fetchall()
            for row in meal_rows:
                raw_json = row["days_json"] or ""
                if any(marker in raw_json for marker in self._SAMPLE_MEAL_MARKERS):
                    conn.execute("DELETE FROM cafeteria_menus WHERE week_key=?", (row["week_key"],))

            cal_rows = conn.execute("SELECT year, events_json FROM academic_calendar").fetchall()
            for row in cal_rows:
                try:
                    parsed = json.loads(row["events_json"] or "[]")
                except ValueError:
                    continue
                if not isinstance(parsed, list) or not parsed:
                    continue
                tuples = {
                    (
                        str(item.get("start", "")),
                        str(item.get("end", "")),
                        str(item.get("title", "")),
                    )
                    for item in parsed
                    if isinstance(item, dict)
                }
                if tuples and tuples.issubset(self._SAMPLE_CALENDAR_EVENTS):
                    conn.execute("DELETE FROM academic_calendar WHERE year=?", (row["year"],))

    def replace_meals(self, week_key: str, days: list[DailyCafeteriaMenu], note: str = "") -> None:
        has_any_menu = any(bool(d.corners) for d in days)
        payload = [
            {
                "date": d.date,
                "weekday": d.weekday,
                "note": d.note,
                "corners": [
                    {
                        "name": c.name,
                        "price": c.price,
                        "operating_time": c.operating_time,
                        "items": list(c.items),
                    }
                    for c in d.corners
                ],
            }
            for d in days
        ]
        with self._db.connection() as conn:
            if not has_any_menu:
                existing = conn.execute(
                    "SELECT days_json FROM cafeteria_menus WHERE week_key=?", (week_key,)
                ).fetchone()
                if existing is not None and (existing["days_json"] or "[]") != "[]":
                    return
            conn.execute(
                """
                INSERT INTO cafeteria_menus (week_key, days_json, note, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(week_key) DO UPDATE SET
                    days_json=excluded.days_json,
                    note=excluded.note,
                    updated_at=excluded.updated_at
                """,
                (week_key, json.dumps(payload, ensure_ascii=False), note, _now_iso()),
            )

    def list_meal_weeks(self) -> dict[str, tuple[list[DailyCafeteriaMenu], str]]:
        """받아 둔 모든 주. `{월요일: (날마다의 식단, 받은 때)}`."""
        with self._db.connection() as conn:
            rows = conn.execute("SELECT * FROM cafeteria_menus ORDER BY week_key").fetchall()
        return {r["week_key"]: (_menu_days(r["days_json"]), r["updated_at"]) for r in rows}

    def list_meals(
        self, *, now: datetime | None = None
    ) -> tuple[list[DailyCafeteriaMenu], str, str]:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM cafeteria_menus ORDER BY week_key DESC LIMIT 1"
            ).fetchone()
        if not row:
            return [], "", ""
        ref_dt = now.astimezone(KST) if (now and now.tzinfo) else (now or datetime.now(KST))
        this_monday = (ref_dt.date() - timedelta(days=ref_dt.weekday())).isoformat()
        days = _menu_days(row["days_json"])
        current_days = [d for d in days if d.date >= this_monday]
        if str(row["week_key"]) < this_monday and not current_days:
            return [], "", ""
        if days and not current_days:
            return [], "", ""
        return current_days, row["note"], row["updated_at"]

    def replace_calendar(self, year: int, events: list[AcademicEvent]) -> None:
        payload = [e.to_dict() for e in events]
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO academic_calendar (year, events_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(year) DO UPDATE SET
                    events_json=excluded.events_json,
                    updated_at=excluded.updated_at
                """,
                (year, json.dumps(payload, ensure_ascii=False), _now_iso()),
            )

    def list_calendar(
        self, start: str | None = None, end: str | None = None, query: str = ""
    ) -> list[AcademicEvent]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT events_json FROM academic_calendar ORDER BY year ASC"
            ).fetchall()
        events: list[AcademicEvent] = []
        q_lower = query.strip().lower()
        for row in rows:
            for item in json.loads(row["events_json"] or "[]"):
                ev = AcademicEvent(
                    start=str(item["start"]),
                    end=str(item["end"]),
                    title=str(item["title"]),
                )
                if start and ev.end < start:
                    continue
                if end and ev.start > end:
                    continue
                if q_lower and q_lower not in ev.title.lower():
                    continue
                events.append(ev)
        events.sort(key=lambda e: (e.start, e.end))
        return events

    def record_sync(self, source: str, status: str, summary: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT INTO sync_log (source, status, summary, created_at) VALUES (?, ?, ?, ?)",
                (source, status, summary, _now_iso()),
            )

    def last_sync(self) -> dict[str, str]:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT source, status, summary, created_at FROM sync_log ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if not row:
            return {
                "source": "none",
                "status": "idle",
                "summary": "동기화 대기 중",
                "created_at": "",
            }
        return {
            "source": row["source"],
            "status": row["status"],
            "summary": row["summary"],
            "created_at": row["created_at"],
        }
