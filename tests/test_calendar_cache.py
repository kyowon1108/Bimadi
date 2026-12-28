from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from app.adapters.calendar.korean_holidays import KoreanHolidays
from app.adapters.db.connection import SqliteManager
from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.adapters.db.repositories import (
    CARD_BODY_CHARS,
    SqliteBookmarkRepository,
    SqliteCampusInfoRepository,
    SqliteNoticeRepository,
    SqliteStudentRepository,
)
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice, NoticePurpose
from app.domain.student import BookmarkItem, StudentProfile
from app.services.campus_services import NoticeFeedService, ScheduleService
from app.services.notice_copies import NoticeCopies
from tests.support.notices import due, make_notice


def _notice(notice_id: str, ends_at: str, label: str = "신청") -> Notice:
    return make_notice(
        notice_id,
        f"{notice_id}번 문주장학재단 장학생 모집",
        due(label, ends_at),
        board_label="광운대 메인 공지",
        body_text="아주 긴 본문",
        posted_at="2030-01-02",
        purpose=NoticePurpose.MONEY,
        detail_fetched=True,
    )


def test_the_calendar_follows_a_corrected_deadline(db: SqliteManager) -> None:
    notices, bookmarks = SqliteNoticeRepository(db), SqliteBookmarkRepository(db)
    student = SqliteStudentRepository(db).save(StudentProfile(id="s1", nickname="학생"))
    notices.upsert_many([_notice("1", "2030-01-10")])
    bookmarks.save(
        BookmarkItem(
            student_id=student.id,
            notice_id="1",
            selected_deadline_label="신청",
            selected_ends_at="2030-01-10",
            memo="",
            created_at="",
        )
    )
    notices.upsert_many([_notice("1", "2030-01-05")])
    schedule = ScheduleService(
        notices,
        bookmarks,
        SqliteCampusInfoRepository(db),
        NoticeCopies(notices),
        KoreanHolidays(),
    )
    saved = schedule.get_calendar_view(student)["saved_deadlines"]
    assert [row["ends_at"] for row in saved] == ["2030-01-05"]
    ics = schedule.export_ics(student, "https://x")
    assert "20300105" in ics and "20300110" not in ics


def test_the_feed_is_rebuilt_only_when_a_notice_changes(db: SqliteManager) -> None:
    notices = SqliteNoticeRepository(db)
    loads = 0
    original = notices.list_cards

    def counted() -> list[Notice]:
        nonlocal loads
        loads += 1
        return original()

    notices.list_cards = counted  # type: ignore[method-assign]
    feed = NoticeFeedService(
        notices, SqliteStudentRepository(db), SqliteBookmarkRepository(db), NoticeCopies(notices)
    )
    notices.upsert_many([_notice("1", "2030-01-10")])
    for _ in range(5):
        assert feed.get_feed(None)["total"] == 1
        feed.get_related("1", None)
    assert loads == 1
    notices.upsert_many([replace(_notice("2", "2030-01-10"), title="하림장학재단 장학생")])
    assert feed.get_feed(None)["total"] == 2
    notices.upsert_many([replace(_notice("2", "2030-01-12"), title="하림장학재단 장학생")])
    shown = {item["id"]: item["primary_deadline"] for item in feed.get_feed(None)["items"]}
    assert shown["2"]["ends_at"] == "2030-01-12"
    assert loads == 3


def test_lists_carry_only_the_head_of_the_body(db: SqliteManager) -> None:
    notices = SqliteNoticeRepository(db)
    long = "아주 긴 본문 " * 1000
    notices.upsert_many([replace(_notice("1", "2030-01-10"), body_text=long)])
    assert len(notices.list_cards()[0].body_text) == CARD_BODY_CHARS
    assert notices.get_by_id("1").body_text == long  # type: ignore[union-attr]


def test_a_renamed_deadline_never_moves_later(db: SqliteManager) -> None:
    first = _notice("1", "2030-01-05")
    later = DeadlineSpec(label="서류 제출", kind=DeadlineKind.APPLY, ends_at="2030-01-20")
    notice = replace(first, deadlines=(*first.deadlines, later))
    saved = BookmarkItem(
        student_id="s",
        notice_id="1",
        selected_deadline_label="신청 마감",
        selected_ends_at="2030-01-10",
        memo="",
        created_at="",
    )
    now = datetime(2030, 1, 2)
    assert notice.saved_deadline(saved, now).ends_at == "2030-01-05"  # type: ignore[union-attr]
    unknown = replace(saved, selected_deadline_label="온라인 등록")
    assert notice.saved_deadline(unknown, now).ends_at == "2030-01-05"  # type: ignore[union-attr]


def test_an_older_archive_table_gets_the_new_column(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE past_notices (id TEXT PRIMARY KEY, source_board TEXT, title TEXT, "
            "department TEXT, source_url TEXT, posted_at TEXT, series_key TEXT, category TEXT, "
            "benefit_text TEXT, ends_at TEXT, facts_read INTEGER)"
        )
    manager = SqliteManager(path)
    manager.initialize()
    assert SqlitePastNoticeRepository(manager).without_facts(["1"], "2030-01-01") == []


def test_removed_features_leave_no_personal_records(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as old:
        old.execute(
            "CREATE TABLE students (id TEXT PRIMARY KEY, kakao_id TEXT, nickname TEXT,"
            " grade INTEGER, phone_number TEXT, alimtalk_opt_in INTEGER)"
        )
        old.execute("INSERT INTO students VALUES ('s', NULL, '학우', 2, '010-0000-0000', 1)")
        old.execute("CREATE TABLE hidden_notices (student_id TEXT, notice_id TEXT)")
        old.execute("CREATE TABLE reservations (id TEXT, phone_masked TEXT)")
        old.execute("INSERT INTO hidden_notices VALUES ('s', '1')")
        old.execute("INSERT INTO reservations VALUES ('r', '010-****-0000')")
    SqliteManager(path).initialize()
    with sqlite3.connect(path) as now:
        kept = now.execute("SELECT id, grade, phone_number, alimtalk_opt_in FROM students")
        assert kept.fetchall() == [("s", 2, "", 0)]
        for table in ("hidden_notices", "reservations"):
            assert now.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,)
