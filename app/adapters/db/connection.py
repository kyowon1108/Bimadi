"""SQLite 연결 및 마이그레이션 관리자 (WAL 모드, 스레드 안전)."""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS notices (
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
    -- 마감 번호의 장부(`domain/deadline_ledger.py`)와, 틀리게 물려줬을 때 되짚을 바로 앞 판
    deadline_ids_json TEXT NOT NULL DEFAULT '{}',
    attachments_json TEXT NOT NULL DEFAULT '[]',
    images_json TEXT NOT NULL DEFAULT '[]',
    merged_sources_json TEXT NOT NULL DEFAULT '[]',
    confidence REAL NOT NULL DEFAULT 0.0,
    is_pinned INTEGER NOT NULL DEFAULT 0,
    is_sample INTEGER NOT NULL DEFAULT 0,
    topics_json TEXT NOT NULL DEFAULT '[]',
    content_hash TEXT NOT NULL DEFAULT '',
    analysis_source TEXT NOT NULL DEFAULT 'rule',
    fetched_at TEXT NOT NULL DEFAULT '',
    detail_fetched INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS notice_bodies (
    notice_id TEXT PRIMARY KEY REFERENCES notices(id) ON DELETE CASCADE,
    body_json TEXT NOT NULL,
    version INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_notices_posted ON notices(posted_at DESC);
CREATE INDEX IF NOT EXISTS idx_notices_sample ON notices(is_sample);

CREATE TABLE IF NOT EXISTS analysis_cache (
    content_hash TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS students (
    id TEXT PRIMARY KEY,
    kakao_id TEXT UNIQUE,
    nickname TEXT NOT NULL,
    auth_mode TEXT NOT NULL DEFAULT 'guest',
    college TEXT NOT NULL DEFAULT '',
    department TEXT NOT NULL DEFAULT '',
    second_department TEXT NOT NULL DEFAULT '',
    second_college TEXT NOT NULL DEFAULT '',
    enrollment TEXT NOT NULL DEFAULT '',
    grade INTEGER NOT NULL DEFAULT 0,
    purposes_json TEXT NOT NULL DEFAULT '[]',
    phone_number TEXT NOT NULL DEFAULT '',  -- 쓰지 않는다. 앞 판으로 되돌릴 때 필요하다
    alimtalk_opt_in INTEGER NOT NULL DEFAULT 0,  -- 위와 같다
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    terms_version TEXT NOT NULL DEFAULT '',
    terms_agreed_at TEXT NOT NULL DEFAULT '',
    grade_saved_on TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS bookmarks (
    student_id TEXT NOT NULL,
    notice_id TEXT NOT NULL,
    selected_deadline_label TEXT NOT NULL DEFAULT '',
    selected_ends_at TEXT NOT NULL DEFAULT '',
    memo TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    applied_at TEXT NOT NULL DEFAULT '',
    more_json TEXT NOT NULL DEFAULT '[]', -- 함께 고른 다른 마감 [[이름, 때], ...]
    -- 등록한 마감의 번호 {[이름, 때]: `공지:번호`}. `more_json`에 함께 넣으면 앞 판이 못 읽는다
    pick_ids_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (student_id, notice_id)
);

-- 마감 알림을 켠 기기. 주소와 열쇠는 브라우저가 만든다
CREATE TABLE IF NOT EXISTS push_subscriptions (
    endpoint TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_push_student ON push_subscriptions(student_id);

-- 기기마다 이미 알린 마감. 마감이 연장되면 날짜가 달라져 다시 알린다
CREATE TABLE IF NOT EXISTS push_sent (
    endpoint TEXT NOT NULL,
    student_id TEXT NOT NULL,
    notice_id TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    days_left INTEGER NOT NULL,
    sent_on TEXT NOT NULL,
    PRIMARY KEY (endpoint, notice_id, ends_on, days_left)
);

-- 공지를 마지막으로 다 읽은 때의 원문과 마감. 다음에 읽은 것과 견준다
CREATE TABLE IF NOT EXISTS deadline_readings (
    notice_id TEXT PRIMARY KEY,
    content_hash TEXT NOT NULL,
    images_json TEXT NOT NULL,
    body TEXT NOT NULL,
    files TEXT NOT NULL,
    has_all_files INTEGER NOT NULL,
    edition TEXT NOT NULL,
    deadlines_json TEXT NOT NULL,
    raw_deadlines TEXT NOT NULL
);

-- 원문에서 바뀐 마감. 누가 등록했는지는 적지 않는다
CREATE TABLE IF NOT EXISTS deadline_changes (
    notice_id TEXT NOT NULL,
    name TEXT NOT NULL,
    before_at TEXT NOT NULL,
    after_at TEXT NOT NULL,
    noticed_at TEXT NOT NULL,
    -- 0 알릴 것, 1 등록한 마감에 모두 옮긴 것, 2 다시 읽어 달라졌을 뿐이라 알리지 않는 것
    is_closed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (notice_id, name, noticed_at)
);

-- 올라오면 알려 달라고 한 공지. 지난번 공지의 id와 연도를 뗀 이름
CREATE TABLE IF NOT EXISTS opening_watches (
    student_id TEXT NOT NULL,
    watched_id TEXT NOT NULL,
    name_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expected_on TEXT NOT NULL,
    PRIMARY KEY (student_id, watched_id)
);

-- 이번 학기 할 일에서 끝낸 단계. 찜한 공지의 신청은 bookmarks.applied_at 한 곳에만 적는다
CREATE TABLE IF NOT EXISTS term_steps (
    student_id TEXT NOT NULL,
    task_key TEXT NOT NULL,  -- `tuition/national:2027-1`
    step TEXT NOT NULL,
    done_at TEXT NOT NULL,
    PRIMARY KEY (student_id, task_key, step)
);

-- 학생이 알려 준 오류와 의견. 누가 보냈는지는 적지 않는다
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    notice_id TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    checked_at TEXT NOT NULL DEFAULT ''  -- 운영자가 확인한 때
);

-- 분마다 한 줄. 숫자, 주소 틀, 화면 이름만 있고 누가 왔는지는 없다. 14일 뒤 지운다
CREATE TABLE IF NOT EXISTS traffic_minutes (
    minute INTEGER PRIMARY KEY,  -- 1970년부터 센 분
    requests INTEGER NOT NULL,
    ok INTEGER NOT NULL,
    moved INTEGER NOT NULL,
    refused INTEGER NOT NULL,
    failed INTEGER NOT NULL,
    files INTEGER NOT NULL,
    visitors INTEGER NOT NULL,
    peak INTEGER NOT NULL,
    memory_mb REAL NOT NULL,
    timings_json TEXT NOT NULL,
    routes_json TEXT NOT NULL,
    pages_json TEXT NOT NULL,
    up_seconds REAL NOT NULL DEFAULT 60,  -- 이 1분 가운데 서버가 켜져 있던 시간
    route_timings_json TEXT NOT NULL DEFAULT '{}',
    server_json TEXT NOT NULL DEFAULT '{}'  -- CPU, 메모리, 스레드풀 같은 서버의 상태
);

-- 서버가 켜지고 꺼진 때, 알림이 켜지고 꺼진 때. 14일 뒤 지운다
CREATE TABLE IF NOT EXISTS ops_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at REAL NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    value REAL
);
CREATE INDEX IF NOT EXISTS idx_ops_events ON ops_events(kind, at);

-- 다시 켜도 이어서 보일 값. 작업의 마지막 실행, 학교 서버의 마지막 성공, AI 토큰
CREATE TABLE IF NOT EXISTS ops_state (
    name TEXT PRIMARY KEY,
    body_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cafeteria_menus (
    week_key TEXT PRIMARY KEY,
    days_json TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS academic_calendar (
    year INTEGER PRIMARY KEY,
    events_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS politeness_state (
    server_key TEXT PRIMARY KEY,
    last_request_ts REAL NOT NULL DEFAULT 0,
    cooldown_until_ts REAL NOT NULL DEFAULT 0,
    day_kst TEXT NOT NULL DEFAULT '',
    day_count INTEGER NOT NULL DEFAULT 0,
    detail_day_count INTEGER NOT NULL DEFAULT 0,
    consecutive_blocks INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS notice_sync_state (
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
    needs_reread INTEGER NOT NULL DEFAULT 0,
    reread_can_wait INTEGER NOT NULL DEFAULT 0,  -- 학교가 고친 것이 아니라 우리가 다시 받으려는 것
    last_error TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sync_flags (name TEXT PRIMARY KEY);

-- 공지의 지금 값을 누가 읽었는가. 다시 읽기와 고침이 기다리고 되돌아가는 자리다
CREATE TABLE IF NOT EXISTS notice_readings (
    notice_id TEXT PRIMARY KEY,
    read_by TEXT NOT NULL DEFAULT '',     -- ai, seed, fix, rule
    read_at TEXT NOT NULL DEFAULT '',
    answer_id TEXT NOT NULL DEFAULT '',   -- 들어 있는 고침의 지문
    asked_for TEXT NOT NULL DEFAULT '',   -- 기다리는 일. reread, fix. 읽고 나면 비운다
    asked_at TEXT NOT NULL DEFAULT '',
    kept_json TEXT NOT NULL DEFAULT '',   -- 바로잡기 앞의 공지
    kept_by TEXT NOT NULL DEFAULT '',
    refused_id TEXT NOT NULL DEFAULT '',  -- 원문 대조에서 떨어진 고침의 지문
    refused_why TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS operator (
    id INTEGER PRIMARY KEY CHECK (id=1),
    student_id TEXT NOT NULL DEFAULT '',
    code_mark TEXT NOT NULL DEFAULT '',
    code_until REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS past_notices (
    id TEXT PRIMARY KEY,
    source_board TEXT NOT NULL,
    title TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL,
    posted_at TEXT NOT NULL,
    series_key TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    benefit_text TEXT NOT NULL DEFAULT '',
    ends_at TEXT NOT NULL DEFAULT '',
    facts_read INTEGER NOT NULL DEFAULT 0,
    facts_tried_on TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_past_series ON past_notices(series_key, posted_at);
CREATE INDEX IF NOT EXISTS idx_past_posted ON past_notices(posted_at);

CREATE TABLE IF NOT EXISTS past_progress (
    board TEXT PRIMARY KEY,
    next_page INTEGER NOT NULL DEFAULT 1,
    prev_ids TEXT NOT NULL DEFAULT '',
    oldest TEXT NOT NULL DEFAULT '',
    fails INTEGER NOT NULL DEFAULT 0,
    done_reason TEXT NOT NULL DEFAULT '',
    paused_until REAL NOT NULL DEFAULT 0,
    read_at REAL NOT NULL DEFAULT 0
);

-- 끊긴 것으로 보이는 게시판. board_watch.py가 한 시간마다 다시 본다
CREATE TABLE IF NOT EXISTS board_troubles (
    board TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    since REAL NOT NULL,
    told_at REAL NOT NULL DEFAULT 0,
    last_post TEXT NOT NULL DEFAULT ''
);

-- 재수강처럼 규정으로 답하는 카드의 근거. rule_reader.py가 날마다 새로 읽는다
CREATE TABLE IF NOT EXISTS rule_texts (
    key TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    text TEXT NOT NULL,
    checked_on TEXT NOT NULL
);

-- KW Campus가 서명해 내보낸 질문 자료. 새 판을 받으면 통째로 바꾼다
CREATE TABLE IF NOT EXISTS question_files (
    name TEXT PRIMARY KEY,
    version INTEGER NOT NULL,
    body BLOB NOT NULL
);

-- 답이 인용한 규정의 지금 판 번호. 인용한 판보다 크면 그 뒤에 개정된 것이다
CREATE TABLE IF NOT EXISTS rule_editions (
    seq INTEGER PRIMARY KEY,
    edition INTEGER NOT NULL,
    checked_on TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- 공지가 바뀔 때마다 올라가는 번호. 화면용 목록을 다시 만들지 정한다
CREATE TABLE IF NOT EXISTS notice_revision (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    value INTEGER NOT NULL
);
INSERT OR IGNORE INTO notice_revision (id, value) VALUES (1, 0);
CREATE TRIGGER IF NOT EXISTS notices_added AFTER INSERT ON notices
BEGIN UPDATE notice_revision SET value = value + 1; END;
CREATE TRIGGER IF NOT EXISTS notices_changed AFTER UPDATE ON notices
BEGIN UPDATE notice_revision SET value = value + 1; END;
CREATE TRIGGER IF NOT EXISTS notices_removed AFTER DELETE ON notices
BEGIN UPDATE notice_revision SET value = value + 1; END;
"""


class SqliteManager:
    """DATA_DIR 아래의 단일 SQLite WAL 데이터베이스를 안전하게 관리한다."""

    def __init__(
        self, db_path: Path, *, observe: Callable[[float, float], None] | None = None
    ) -> None:
        """`observe`는 연결을 닫을 때마다 (잠금을 기다린 초, 붙잡고 있던 초)를 받는다."""
        self._db_path = db_path
        self._observe = observe
        self._lock = threading.RLock()
        self._initialized = False

    @property
    def db_path(self) -> Path:
        return self._db_path

    def initialize(self) -> None:
        with self._lock:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = self._open_raw()
            try:
                # 표마다 따로 디스크에 적지 않게 한 번에 만든다
                conn.executescript(f"BEGIN;\n{SCHEMA_SQL}\nCOMMIT;")
                self._migrate(conn)
                conn.commit()
                if conn.execute("PRAGMA user_version").fetchone()[0] < 1:
                    # secure_delete를 켜기 전에 지운 내용이 빈 자리에 남지 않게 한 번 다시 쓴다
                    # 자리가 모자라거나 잠겨 있으면 다음에 켤 때 다시 한다
                    try:
                        conn.execute("VACUUM")
                        conn.execute("PRAGMA user_version=1")
                        conn.commit()
                    except sqlite3.OperationalError as exc:
                        print(f"[db] 정리를 미룬다: {exc}", flush=True)
                self._initialized = True
            finally:
                conn.close()

    @staticmethod
    def _forget_removed_features(conn: sqlite3.Connection) -> None:
        """없앤 기능(숨기기, 알림톡 예약)이 모아 둔 개인 기록을 비운다.

        자리는 남긴다. 바로 앞 판으로 되돌려도 서버가 돌아야 한다.
        """
        tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master")}
        for table in ("hidden_notices", "alimtalk_outbox", "reservations"):
            if table in tables:
                conn.execute(f"DELETE FROM {table}")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(students)")}
        if "phone_number" in columns:
            conn.execute("UPDATE students SET phone_number='' WHERE phone_number!=''")
        if "alimtalk_opt_in" in columns:
            conn.execute("UPDATE students SET alimtalk_opt_in=0 WHERE alimtalk_opt_in!=0")

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        SqliteManager._forget_removed_features(conn)
        # 현장실습지원팀 글은 원문을 읽지 않아 분류가 학사로 남아 있었다
        conn.execute(
            "UPDATE notices SET purpose='career'"
            " WHERE source_board='internship' AND purpose!='career'"
        )
        # 몇 해 전 글을 고쳐 다시 쓴 공지는 고친 날을 올린 날로 본다(notice.py의 posted_day)
        conn.execute(
            "UPDATE notices SET posted_at=updated_at WHERE length(posted_at)>=10"
            " AND julianday(substr(updated_at,1,10))-julianday(substr(posted_at,1,10))>180"
        )
        # 예전에는 여러 번 실패한 공지를 영영 다시 읽지 않았다
        conn.execute(
            "UPDATE notice_sync_state SET next_attempt_at='', ai_attempts=min(ai_attempts, 4),"
            " asset_retries=min(asset_retries, 2) WHERE next_attempt_at LIKE '9999%'"
        )
        student_cols = {row["name"] for row in conn.execute("PRAGMA table_info(students)")}
        if "enrollment" not in student_cols:
            conn.execute("ALTER TABLE students ADD COLUMN enrollment TEXT NOT NULL DEFAULT ''")
            # 예전에는 학년 5가 휴학이었다.
            conn.execute("UPDATE students SET enrollment='leave', grade=0 WHERE grade=5")
        for column in ("second_department", "second_college", "terms_version", "terms_agreed_at"):
            if column not in student_cols:
                conn.execute(f"ALTER TABLE students ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        if "grade_saved_on" not in student_cols:
            conn.execute("ALTER TABLE students ADD COLUMN grade_saved_on TEXT NOT NULL DEFAULT ''")
            if "updated_at" in student_cols:
                conn.execute(
                    "UPDATE students SET grade_saved_on=COALESCE(substr(updated_at,1,10),'')"
                    " WHERE grade>0"
                )

        saved_cols = {row["name"] for row in conn.execute("PRAGMA table_info(bookmarks)")}
        if saved_cols and "applied_at" not in saved_cols:
            conn.execute("ALTER TABLE bookmarks ADD COLUMN applied_at TEXT NOT NULL DEFAULT ''")
        if saved_cols and "more_json" not in saved_cols:
            conn.execute("ALTER TABLE bookmarks ADD COLUMN more_json TEXT NOT NULL DEFAULT '[]'")
        if saved_cols and "pick_ids_json" not in saved_cols:
            conn.execute(
                "ALTER TABLE bookmarks ADD COLUMN pick_ids_json TEXT NOT NULL DEFAULT '{}'"
            )

        traffic_cols = {row["name"] for row in conn.execute("PRAGMA table_info(traffic_minutes)")}
        for column, kind in (
            ("up_seconds", "REAL NOT NULL DEFAULT 60"),
            ("route_timings_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("server_json", "TEXT NOT NULL DEFAULT '{}'"),
        ):
            if column not in traffic_cols:
                conn.execute(f"ALTER TABLE traffic_minutes ADD COLUMN {column} {kind}")

        report_cols = {row["name"] for row in conn.execute("PRAGMA table_info(reports)")}
        if report_cols and "checked_at" not in report_cols:
            conn.execute("ALTER TABLE reports ADD COLUMN checked_at TEXT NOT NULL DEFAULT ''")

        notice_cols = {row["name"] for row in conn.execute("PRAGMA table_info(notices)")}
        if notice_cols and "topics_json" not in notice_cols:
            conn.execute("ALTER TABLE notices ADD COLUMN topics_json TEXT NOT NULL DEFAULT '[]'")
        if notice_cols and "deadline_ids_json" not in notice_cols:
            conn.execute(
                "ALTER TABLE notices ADD COLUMN deadline_ids_json TEXT NOT NULL DEFAULT '{}'"
            )

        progress_cols = {row["name"] for row in conn.execute("PRAGMA table_info(past_progress)")}
        if progress_cols and "read_at" not in progress_cols:
            conn.execute("ALTER TABLE past_progress ADD COLUMN read_at REAL NOT NULL DEFAULT 0")

        past_cols = {row["name"] for row in conn.execute("PRAGMA table_info(past_notices)")}
        if past_cols and "facts_tried_on" not in past_cols:
            conn.execute(
                "ALTER TABLE past_notices ADD COLUMN facts_tried_on TEXT NOT NULL DEFAULT ''"
            )

        politeness_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(politeness_state)")
        }
        if politeness_cols and "detail_day_count" not in politeness_cols:
            conn.execute(
                "ALTER TABLE politeness_state "
                "ADD COLUMN detail_day_count INTEGER NOT NULL DEFAULT 0"
            )

        sync_cols = {row["name"] for row in conn.execute("PRAGMA table_info(notice_sync_state)")}
        if sync_cols and "needs_reread" not in sync_cols:
            conn.execute(
                "ALTER TABLE notice_sync_state ADD COLUMN needs_reread INTEGER NOT NULL DEFAULT 0"
            )
        if sync_cols and "reread_can_wait" not in sync_cols:
            conn.execute(
                "ALTER TABLE notice_sync_state "
                "ADD COLUMN reread_can_wait INTEGER NOT NULL DEFAULT 0"
            )

    def _open_raw(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA secure_delete=ON")  # 지운 개인정보가 파일에 남지 않게 덮어쓴다
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        asked = time.perf_counter()
        with self._lock:
            got = time.perf_counter()
            if not self._initialized:
                self.initialize()
            conn = self._open_raw()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
                if self._observe is not None:
                    self._observe(got - asked, time.perf_counter() - got)
