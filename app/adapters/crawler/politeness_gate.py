"""학교 서버 예절 게이트 (서버 그룹별 최소 간격, 일일 상한, 상세·자산 40% 예산, 지수 백오프)."""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.adapters.db.connection import SqliteManager
from app.adapters.db.daily_counter import SqliteDailyCounter
from app.domain.board_quiet import CLOSES, OPENS

KST = ZoneInfo("Asia/Seoul")

PAGE_GAP_S = 60.0  # 같은 서버의 쪽 사이. 목록, 원문, 지난 공지가 모두 이 값을 쓴다
ASSET_GAP_S = 3.0  # 한 글에 딸린 그림과 파일 사이
DEFAULT_MIN_INTERVAL_S = PAGE_GAP_S
BLOCKS_TO_REST_A_DAY = 3
DAY_S = 86400.0
UNCAPPED = 1_000_000  # 막지 않고 세기만 할 때
DETAIL_DAILY_BUDGET_RATIO = 0.4
DEFAULT_DAILY_CAPS: dict[str, int] = {
    "www": 72,
    "E1": 44,
    "E2": 44,
    "E3": 44,
    "E4": 40,
    "E5": 40,
    "kwuaa": 12,
    "council": 10,
    "internship": 6,
    "wix-arch": 8,
    "wix-media": 8,
}

# 읽은 글을 하루에 다시 보는 횟수. 하루 한도 안에서 센다
LOOK_AGAIN_CAPS: dict[str, int] = {
    "www": 60,  # 마감이 남은 본부 공지를 날마다 한 번씩 본다
    "E1": 12,
    "E2": 12,
    "E3": 12,
    "E4": 11,
    "E5": 11,
    "kwuaa": 3,
    "council": 2,
    "internship": 1,
    "wix-arch": 2,
    "wix-media": 2,
}

LOOK_AGAIN_DEFAULT = 6
# 어느 서버든 하루에 이만큼은 다시 받을 자리를 떼어 둔다. 쪽 하나, 첨부 셋, 그림 하나라
# 큰 공지도 날마다 그림 하나씩은 나아간다
ONE_BITE = 5
# 넣은 고침이 기다리는 공지의 쪽과 파일. 서버마다 하루에 이만큼은 다른 일에 떼어 둔 자리에서도,
# 한도를 다 쓴 날에도 받는다(사용자가 정함, 2026-12-29)
FIX_FILES_A_DAY = 10

# 평일에 주기 수집이 학과 게시판 목록과 `aicon` 첫 화면을 받는 수. 서버를 다시 켤 때 받는 것을
# 조금 더했다
LISTS_A_DAY: dict[str, int] = {"E1": 17, "E2": 5, "E3": 22, "E4": 4, "E5": 3}
# 평일에 새 글의 쪽, 첨부, 그림을 받는 수. 2026년 12월까지 다섯 주를 센 평균이다
NEW_POSTS_A_DAY: dict[str, int] = {"www": 14, "E1": 7, "E2": 2, "E3": 7}
# 그 다섯 주에 가장 많던 날. 못 받은 첨부를 마저 받는 셋을 더했다
NEW_POSTS_ON_A_BUSY_DAY: dict[str, int] = {"www": 30, "E1": 19, "E2": 12, "E3": 24}

VISITOR_IMAGES_PER_DAY = 300


@dataclass(frozen=True, slots=True)
class _Today:
    """한 서버에 오늘 물은 수와, 앞으로 쓸 데가 정해진 자리."""

    cap: int
    asked: int  # 새 글까지 더한 수
    reread: int  # 그 가운데 우리가 다시 받은 수
    looks_left: int
    lists_left: int
    posts_left: int  # 새 글이 많은 날로 보고 남긴다
    most: int  # 하루에 다시 받는 수의 끝
    usual: int  # 여느 날에 다시 받을 수 있는 수
    least: int  # 목록이 많은 날에도 떼어 두는 수


class ServerPolitenessGate:
    """SQLite 영속 상태를 통해 서버 그룹별 요청 빈도·상세 40% 예산·차단을 통제한다."""

    def __init__(
        self,
        db: SqliteManager,
        min_interval_s: float = DEFAULT_MIN_INTERVAL_S,
        *,
        time_fn: Callable[[], float] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        is_paused: Callable[[], bool] = lambda: False,
    ) -> None:
        """`is_paused`가 참이면 학교에 묻지 않는다. 묻는 쪽은 아직 차례가 아닌 것으로 안다."""
        self._db = db
        self._is_paused = is_paused
        self._min_interval_s = min_interval_s
        self._looks_expected: dict[str, int] = {}
        self._time_fn = time_fn
        self._sleep_fn = sleep_fn

    def _now(self) -> float:
        return self._time_fn() if self._time_fn is not None else time.time()

    def _sleep(self, seconds: float) -> None:
        if self._sleep_fn is not None:
            self._sleep_fn(seconds)
        else:
            time.sleep(seconds)

    def try_acquire(
        self,
        server_key: str,
        *,
        asset: bool = False,
        detail: bool = False,
        min_interval_override: float | None = None,
        max_wait_s: float = 0.0,
    ) -> tuple[bool, str]:
        """주기 수집이 지나는 문. 목록과 거기서 이어 받는 것을 하루 한도에 센다."""
        if self._is_paused():
            return False, "interval"
        cap = DEFAULT_DAILY_CAPS.get(server_key, 24)
        is_detail_budget = asset or detail
        detail_cap = max(1, int(cap * DETAIL_DAILY_BUDGET_RATIO))
        interval = (
            min_interval_override
            if min_interval_override is not None
            else (10.0 if asset else self._min_interval_s)
        )
        now_ts = self._now()
        today = datetime.fromtimestamp(now_ts, tz=KST).strftime("%Y-%m-%d")

        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM politeness_state WHERE server_key=?", (server_key,)
            ).fetchone()
            if row is None:
                init_detail = 1 if is_detail_budget else 0
                conn.execute(
                    """
                    INSERT INTO politeness_state (
                        server_key, last_request_ts, cooldown_until_ts,
                        day_kst, day_count, detail_day_count, consecutive_blocks
                    ) VALUES (?, ?, 0, ?, 1, ?, 0)
                    """,
                    (server_key, now_ts, today, init_detail),
                )
                return True, "ok"

            if float(row["cooldown_until_ts"]) > now_ts:
                return False, "cooldown"
            same_day = row["day_kst"] == today
            day_count = int(row["day_count"]) if same_day else 0
            detail_count = int(row["detail_day_count"]) if same_day else 0
            if day_count >= cap:
                return False, "daily_cap"
            if is_detail_budget and detail_count >= detail_cap:
                return False, "detail_cap"

            prev_last_ts = float(row["last_request_ts"])
            elapsed = now_ts - prev_last_ts
            if elapsed >= interval - 1e-6:
                new_detail = detail_count + (1 if is_detail_budget else 0)
                conn.execute(
                    """
                    UPDATE politeness_state
                    SET last_request_ts=?, day_kst=?, day_count=?, detail_day_count=?
                    WHERE server_key=?
                    """,
                    (now_ts, today, day_count + 1, new_detail, server_key),
                )
                return True, "ok"

            wait_needed = interval - elapsed
            if max_wait_s <= 0.0 or wait_needed > max_wait_s + 1e-6:
                return False, "interval"

        self._sleep(wait_needed)
        if self._is_paused():
            return False, "interval"

        after_ts = self._now()
        after_today = datetime.fromtimestamp(after_ts, tz=KST).strftime("%Y-%m-%d")
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM politeness_state WHERE server_key=?", (server_key,)
            ).fetchone()
            if row is None:
                init_detail = 1 if is_detail_budget else 0
                conn.execute(
                    """
                    INSERT INTO politeness_state (
                        server_key, last_request_ts, cooldown_until_ts,
                        day_kst, day_count, detail_day_count, consecutive_blocks
                    ) VALUES (?, ?, 0, ?, 1, ?, 0)
                    """,
                    (server_key, after_ts, after_today, init_detail),
                )
                return True, "ok"
            if float(row["cooldown_until_ts"]) > after_ts:
                return False, "cooldown"
            same_day = row["day_kst"] == after_today
            day_count = int(row["day_count"]) if same_day else 0
            detail_count = int(row["detail_day_count"]) if same_day else 0
            if day_count >= cap:
                return False, "daily_cap"
            if is_detail_budget and detail_count >= detail_cap:
                return False, "detail_cap"
            cur_last_ts = float(row["last_request_ts"])
            if cur_last_ts != prev_last_ts and (after_ts - cur_last_ts) < interval - 1e-6:
                return False, "interval"
            new_detail = detail_count + (1 if is_detail_budget else 0)
            conn.execute(
                """
                UPDATE politeness_state
                SET last_request_ts=?, day_kst=?, day_count=?, detail_day_count=?
                WHERE server_key=?
                """,
                (after_ts, after_today, day_count + 1, new_detail, server_key),
            )
            return True, "ok"

    def try_acquire_past(self, server_key: str, gap_s: float) -> bool:
        """지난 공지 한 쪽. 횟수는 따로 두고 간격과 휴식은 새 공지 수집과 함께 지킨다."""
        if self._is_paused():
            return False
        now_ts = self._now()
        today = datetime.fromtimestamp(now_ts, tz=KST).strftime("%Y-%m-%d")
        with self._db.connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO politeness_state (server_key, last_request_ts, "
                "cooldown_until_ts, day_kst, day_count, detail_day_count, consecutive_blocks) "
                "VALUES (?, 0, 0, ?, 0, 0, 0)",
                (server_key, today),
            )
            changed = conn.execute(
                "UPDATE politeness_state SET last_request_ts=? "
                "WHERE server_key=? AND last_request_ts<=? AND cooldown_until_ts<=?",
                (now_ts, server_key, now_ts - gap_s, now_ts),
            ).rowcount
        return changed == 1

    def take_detail_turn(self, server_key: str) -> bool:
        """읽은 글을 다시 볼 차례를 하루 한도에서 센다. 간격은 묻는 쪽이 따로 지킨다.

        다시 보는 횟수는 원문과 파일의 몫과 따로 센다. 함께 세면 새 글을 읽은 만큼 못 본다.
        """
        cap = DEFAULT_DAILY_CAPS.get(server_key, 24)
        looks = LOOK_AGAIN_CAPS.get(server_key, LOOK_AGAIN_DEFAULT)
        today, counter = self._start_day(server_key), SqliteDailyCounter(self._db)
        if counter.used(f"looked:{server_key}", today) >= looks:
            return False
        with self._db.connection() as conn:
            changed = conn.execute(
                "UPDATE politeness_state SET day_count=day_count+1 "
                "WHERE server_key=? AND day_count<?",
                (server_key, cap),
            ).rowcount
        if changed == 1:
            counter.take(f"looked:{server_key}", today, UNCAPPED)
        return changed == 1

    def has_reread_room(self, needs: Mapping[str, int]) -> bool:
        """이미 읽은 공지의 쪽과 파일을 오늘 이만큼 더 받아도 되는가.

        오늘 물은 수에 남은 다시 보기와 앞으로 올 새 글을 더해 하루 한도를 넘으면 받지 않는다.
        떼어 둔 수(`ONE_BITE`)를 넘게 받을 때는 앞으로 볼 목록의 자리까지 남긴다. 여느 날에
        다 받을 수 없는 공지는 그날 치가 비어 있을 때 시작한다. 받은 그림은 남아 다음 날 이어진다.
        """
        for server_key, count in needs.items():
            day = self._look_at_today(server_key)
            some = min(count, day.usual)
            total = day.reread + some
            kept = day.looks_left + day.posts_left
            if total > day.least:
                kept += day.lists_left
            if total > day.most or day.asked + kept + some > day.cap:
                return False
        return True

    def has_list_room(self, server_key: str) -> bool:
        """주기 수집이 게시판 목록을 하나 더 보아도 되는가.

        다시 볼 글, 앞으로 올 새 글, 떼어 둔 다시 받을 자리를 빼고 남은 만큼만 본다.
        """
        day = self._look_at_today(server_key)
        kept = day.looks_left + day.posts_left + max(0, day.least - day.reread)
        return day.asked + kept < day.cap

    def _look_at_today(self, server_key: str) -> _Today:
        today, counter = self._today(), SqliteDailyCounter(self._db)
        cap = DEFAULT_DAILY_CAPS.get(server_key, 24)
        looks = LOOK_AGAIN_CAPS.get(server_key, LOOK_AGAIN_DEFAULT)
        most = max(1, cap - looks)
        looks = min(looks, self._looks_expected.get(server_key, looks))
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT day_count FROM politeness_state WHERE server_key=? AND day_kst=?",
                (server_key, today),
            ).fetchone()
        now = datetime.fromtimestamp(self._now(), tz=KST)
        # 게시판을 보는 시간이 남은 만큼만 남긴다. 저녁에는 드물게 올라와 실제보다 넉넉하다
        hours_left = CLOSES - max(OPENS, now.hour + now.minute / 60)
        rest = max(0.0, hours_left) / (CLOSES - OPENS)
        lists, posts = LISTS_A_DAY.get(server_key, 0), NEW_POSTS_A_DAY.get(server_key, 0)
        least = min(ONE_BITE, most)
        return _Today(
            cap=cap,
            asked=(int(row["day_count"]) if row else 0) + counter.used(f"new:{server_key}", today),
            reread=counter.used(f"reread:{server_key}", today),
            looks_left=max(0, looks - counter.used(f"looked:{server_key}", today)),
            lists_left=math.ceil(lists * rest),
            posts_left=math.ceil(NEW_POSTS_ON_A_BUSY_DAY.get(server_key, 0) * rest),
            most=most,
            usual=max(least, min(most, cap - looks - lists - posts)),
            least=least,
        )

    def expect_looks(self, counts: Mapping[str, int]) -> None:
        """서버마다 하루에 다시 볼 글의 수. 모르는 동안에는 정해 둔 몫을 모두 남긴다."""
        self._looks_expected = dict(counts)

    def has_fix_room(self, needs: Mapping[str, int]) -> bool:
        """고침이 기다리는 공지의 쪽과 파일을 오늘 이만큼 더 받아도 되는가."""
        today, counter = self._today(), SqliteDailyCounter(self._db)
        return all(
            counter.used(f"fix:{server_key}", today) + count <= FIX_FILES_A_DAY
            for server_key, count in needs.items()
        )

    def count_reread(self, server_key: str, *, for_fix: bool = False) -> None:
        """다시 받은 쪽이나 파일 하나를 그 서버의 하루 횟수에 더한다."""
        name = "fix" if for_fix else "reread"
        SqliteDailyCounter(self._db).take(
            f"{name}:{server_key}", self._start_day(server_key), UNCAPPED
        )
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE politeness_state SET day_count=day_count+1 WHERE server_key=?",
                (server_key,),
            )

    def count_new(self, server_key: str) -> None:
        """새 글을 읽느라 물은 수. 날마다 다시 보는 몫을 빼앗지 않게 따로 세고, 보일 때 더한다."""
        SqliteDailyCounter(self._db).take(
            f"new:{server_key}", self._start_day(server_key), UNCAPPED
        )

    def _today(self) -> str:
        return datetime.fromtimestamp(self._now(), tz=KST).strftime("%Y-%m-%d")

    def _start_day(self, server_key: str) -> str:
        """날이 바뀌었으면 그 서버의 횟수를 새로 센다. 오늘을 준다."""
        today = self._today()
        with self._db.connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO politeness_state (server_key, last_request_ts, "
                "cooldown_until_ts, day_kst, day_count, detail_day_count, consecutive_blocks) "
                "VALUES (?, 0, 0, ?, 0, 0, 0)",
                (server_key, today),
            )
            conn.execute(
                "UPDATE politeness_state SET day_kst=?, day_count=0, detail_day_count=0 "
                "WHERE server_key=? AND day_kst!=?",
                (today, server_key, today),
            )
        return today

    def is_free(self, server_key: str, gap_s: float) -> bool:
        """지금 물어봐도 되는가. 자리를 잡지는 않는다."""
        if self._is_paused():
            return False
        now_ts = self._now()
        with self._db.connection() as conn:
            busy = conn.execute(
                "SELECT 1 FROM politeness_state "
                "WHERE server_key=? AND (last_request_ts>? OR cooldown_until_ts>?)",
                (server_key, now_ts - gap_s, now_ts),
            ).fetchone()
        return busy is None

    def pause(self, seconds: float) -> None:
        self._sleep(seconds)

    def try_acquire_image(self, server_key: str, cap: int) -> tuple[bool, str]:
        """방문자가 연 그림 한 장. 수집 횟수와 따로 세되, 학교 서버가 막은 동안에는 함께 쉰다."""
        if self._is_paused():
            return False, "interval"
        now_ts = self._now()
        today = datetime.fromtimestamp(now_ts, tz=KST).strftime("%Y-%m-%d")
        with self._db.connection() as conn:
            resting = conn.execute(
                "SELECT 1 FROM politeness_state "
                "WHERE server_key IN (?, ?) AND cooldown_until_ts > ?",
                (server_key, f"image:{server_key}", now_ts),
            ).fetchone()
        if resting:
            return False, "cooldown"
        if not SqliteDailyCounter(self._db).take(f"image:{server_key}", today, cap):
            return False, "daily_cap"
        return True, "ok"

    def board_turn(self) -> int:
        """주기 수집이 다음에 볼 학과 게시판의 차례. 서버를 다시 켜도 이어진다."""
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT next_page FROM past_progress WHERE board='sync:turn'"
            ).fetchone()
        return int(row["next_page"]) if row else 0

    def keep_board_turn(self, turn: int) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT INTO past_progress (board, next_page) VALUES ('sync:turn', ?) "
                "ON CONFLICT(board) DO UPDATE SET next_page=excluded.next_page",
                (turn,),
            )

    def leave_from(self, route: str) -> bool:
        """나가는 주소가 바뀌었으면 예전 주소가 거절당해 쉬던 것을 지운다. 바뀐 때 한 번만."""
        with self._db.connection() as conn:
            changed = conn.execute(
                "INSERT INTO past_progress (board, done_reason) VALUES ('route', ?) "
                "ON CONFLICT(board) DO UPDATE SET done_reason=excluded.done_reason "
                "WHERE done_reason<>excluded.done_reason",
                (route,),
            ).rowcount
            if changed != 1:
                return False
            conn.execute("UPDATE politeness_state SET cooldown_until_ts=0, consecutive_blocks=0")
            conn.execute(
                "UPDATE past_progress SET paused_until=0, fails=0 WHERE board LIKE 'server:%'"
            )
        return True

    def record_success(self, server_key: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE politeness_state "
                "SET consecutive_blocks=0, cooldown_until_ts=0 WHERE server_key=?",
                (server_key,),
            )

    def record_block(self, server_key: str, *, hard: bool) -> None:
        now_ts = self._now()
        today = datetime.fromtimestamp(now_ts, tz=KST).strftime("%Y-%m-%d")
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT consecutive_blocks FROM politeness_state WHERE server_key=?", (server_key,)
            ).fetchone()
            blocks = (int(row["consecutive_blocks"]) if row else 0) + 1
            # 세 번 연달아 거절당하면 하루에 한 번만 묻는다. 풀리면 다음 날 스스로 돌아온다
            if hard and blocks >= BLOCKS_TO_REST_A_DAY:
                cooldown = DAY_S
            else:
                base = 1800.0 if hard else 300.0
                cooldown = min(base * (2 ** min(blocks - 1, 5)), DAY_S if hard else 21600.0)
            conn.execute(
                """
                INSERT INTO politeness_state (
                    server_key, last_request_ts, cooldown_until_ts,
                    day_kst, day_count, detail_day_count, consecutive_blocks
                ) VALUES (?, ?, ?, ?, 0, 0, ?)
                ON CONFLICT(server_key) DO UPDATE SET
                    cooldown_until_ts=excluded.cooldown_until_ts,
                    consecutive_blocks=excluded.consecutive_blocks
                """,
                (
                    server_key,
                    now_ts,
                    now_ts + cooldown,
                    today,
                    blocks,
                ),
            )


class CatchUpGate:
    """밀린 원문을 읽을 때 쓰는 문. 같은 서버의 글은 1분, 한 글에 딸린 파일은 3초 간격을 지킨다.

    하루 횟수는 세지 않지만, 학교 서버가 막으면 수집과 함께 쉰다.
    """

    PAGE_GAP_S = PAGE_GAP_S
    ASSET_GAP_S = ASSET_GAP_S

    def __init__(self, gate: ServerPolitenessGate) -> None:
        self._gate = gate

    def try_acquire(self, server_key: str, *, asset: bool = False, **_: object) -> tuple[bool, str]:
        if not asset:
            ok = self._gate.try_acquire_past(server_key, self.PAGE_GAP_S)
            return ok, "ok" if ok else "interval"
        for _attempt in range(3):
            if self._gate.try_acquire_past(server_key, self.ASSET_GAP_S):
                return True, "ok"
            self._gate.pause(self.ASSET_GAP_S / 2)
        return False, "interval"

    def record_success(self, server_key: str) -> None:
        self._gate.record_success(server_key)

    def record_block(self, server_key: str, *, hard: bool) -> None:
        self._gate.record_block(server_key, hard=hard)


class FirstReadGate(CatchUpGate):
    """새 글과 학교가 고친 글을 읽을 때 쓰는 문. 막지 않고 세기만 한다.

    `paid`는 이미 하루 횟수에 센 수다. 날마다 다시 보는 글은 쪽 하나를 먼저 센다.
    """

    def __init__(self, gate: ServerPolitenessGate, *, paid: int = 0) -> None:
        super().__init__(gate)
        self._paid = paid

    def try_acquire(self, server_key: str, *, asset: bool = False, **_: object) -> tuple[bool, str]:
        ok, why = super().try_acquire(server_key, asset=asset)
        if ok and self._paid:
            self._paid -= 1
        elif ok:
            self._gate.count_new(server_key)
        return ok, why


class RereadGate(CatchUpGate):
    """이미 읽은 공지의 쪽, 첨부, 그림을 우리가 다시 받을 때 쓰는 문.

    간격은 `CatchUpGate`와 같고, 하루 한도에 센다. 몫이 차면 묻지 않고 다음 날로 미룬다.
    새 글과 학교가 고친 글은 이 문을 지나지 않으므로 몫이 차도 막히지 않는다.
    """

    is_spent = False  # 오늘 몫이 차서 거절한 적이 있는가

    def try_acquire(self, server_key: str, *, asset: bool = False, **_: object) -> tuple[bool, str]:
        if not self._gate.has_reread_room({server_key: 1}):
            self.is_spent = True
            return False, "daily_cap"
        ok, why = super().try_acquire(server_key, asset=asset)
        if ok:
            self._gate.count_reread(server_key)
        return ok, why


class FixGate(RereadGate):
    """고침이 기다리는 공지 하나의 쪽, 첨부, 그림이 지날 때 쓰는 문.

    간격과 쉬는 때는 같다. 다시 볼 글과 새 글의 자리를 기다리지 않는 대신 하루 몇 번뿐이다.
    """

    def try_acquire(self, server_key: str, *, asset: bool = False, **_: object) -> tuple[bool, str]:
        if not self._gate.has_fix_room({server_key: 1}):
            self.is_spent = True
            return False, "daily_cap"
        ok, why = CatchUpGate.try_acquire(self, server_key, asset=asset)
        if ok:
            self._gate.count_reread(server_key, for_fix=True)
        return ok, why


class BoardListGate:
    """주기 수집이 학과 게시판 목록을 볼 때 쓰는 문. 다시 볼 글과 다시 받을 것의 자리를 남긴다.

    같은 게시판의 새 글은 `catch_up`이 따로 찾으므로, 자리가 없어 거른 목록은 다음 차례에 본다.
    """

    def __init__(self, gate: ServerPolitenessGate) -> None:
        self._gate = gate

    def try_acquire(self, server_key: str, **how: Any) -> tuple[bool, str]:
        if not self._gate.has_list_room(server_key):
            return False, "daily_cap"
        return self._gate.try_acquire(server_key, **how)

    def record_success(self, server_key: str) -> None:
        self._gate.record_success(server_key)

    def record_block(self, server_key: str, *, hard: bool) -> None:
        self._gate.record_block(server_key, hard=hard)


class VisitorImageGate:
    """방문자가 연 그림을 받을 때 쓰는 문.

    수집이 쉬면 함께 쉰다. 그림 하나가 막혔다고 공지 수집까지 멈추지는 않는다.
    """

    def __init__(self, gate: ServerPolitenessGate, *, daily_cap: int = VISITOR_IMAGES_PER_DAY):
        self._gate = gate
        self._cap = daily_cap

    def try_acquire(self, server_key: str, **_: object) -> tuple[bool, str]:
        return self._gate.try_acquire_image(server_key, self._cap)

    def record_success(self, server_key: str) -> None:
        return None

    def record_block(self, server_key: str, *, hard: bool) -> None:
        self._gate.record_block(f"image:{server_key}", hard=hard)
