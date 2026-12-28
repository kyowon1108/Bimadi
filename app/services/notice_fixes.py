"""배포하지 않고 공지 하나를 바로잡는다. `다시 읽기`는 다시 묻기만 하고, `고침`은 답을 넣는다.

고침은 배포에 든 답과 같은 길을 지난다. 원문이 그때와 같고 원문 대조를 지날 때만 들어가고, 파일을
지우면 앞의 값으로 돌아간다. 값은 `read_waiting`이 한 바퀴 돌 때 바뀐다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.adapters.ai.fix_folder import MOST_AT_ONCE, Fix, FixFolder, fixes_of
from app.adapters.ai.llm_analyzers import BudgetedNoticeAnalyzer
from app.adapters.ai.ready_readings import reading_key
from app.adapters.ai.redactor import PiiRedactor
from app.adapters.crawler.body_blocks import body_as_text
from app.adapters.db.reading_log import ReadingNote
from app.adapters.db.repositories import SqliteNoticeRepository
from app.domain.apply_link import pick_apply_link
from app.domain.notice import Notice
from app.domain.plain_words import undot
from app.services.sync_service import LINK_ONLY_BOARDS, CampusSyncService

KST = ZoneInfo("Asia/Seoul")
# 원문에서 읽어 낸 값. 고침을 지우면 이것만 되돌린다
_READ_VALUES = (
    "purpose",
    "summary",
    "benefit_text",
    "apply_method",
    "apply_url",
    "eligibility",
    "deadlines",
    "topics",
    "images",  # 어느 것이 포스터인가
    "confidence",
    "analysis_source",
)
WAIT_S = 3.0  # 다른 공지를 읽는 중이면 이만큼만 기다린다. 못 하면 다음 바퀴에 바뀐다
CHANGED_SOURCE = "원문이 바뀌어 이 고침을 쓰지 않습니다."


@dataclass(frozen=True, slots=True)
class _Placed:
    """고침 한 줄과 그것이 갈 공지."""

    fix: Fix
    notice: Notice | None
    state: str  # used, waiting, rejected, stale
    why: str = ""
    ends: tuple[tuple[str, str], ...] = ()  # 넣은 뒤의 신청 마감(이름, 때)

    @property
    def left_behind(self) -> list[str]:
        """이름도 때도 남지 않은 지금의 마감. 이것을 등록한 학생은 새 마감으로 따라가지 못한다."""
        names, days = {undot(n) for n, _ in self.ends}, {d for _, d in self.ends}
        old = self.notice.actionable_deadlines() if self.notice else ()
        return [d.label for d in old if undot(d.label) not in names and d.ends_at not in days]

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.fix.name,
            "notice_id": self.notice.id if self.notice else self.fix.notice_id,
            "title": self.notice.title if self.notice else "",
            "state": self.state,
            "why": self.why or self.fix.why,
            "added_at": self.fix.added_at,
        }


def _lines(eligibility: Any) -> list[str]:
    """조건 하나가 한 줄. 갈래가 있으면 앞에 이름을 적는다."""
    lines = []
    for program in eligibility["programs"]:
        name = f"[{program['name']}] " if program["name"] else ""
        if program["open_to"]:
            lines.append(f"{name}{program['open_to']}")
        lines += [f"{name}{c['text']}" for c in program["conditions"]]
        lines += [f"{name}예외: {text}" for text in program["exceptions"]]
    return lines


class NoticeFixes:
    def __init__(
        self,
        notices: SqliteNoticeRepository,
        fixes: FixFolder,
        analyzer: BudgetedNoticeAnalyzer,
        sync: CampusSyncService,
        on_corrected: Callable[[Notice, Notice], None],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._notices = notices
        self._log = notices.readings
        self._fixes = fixes
        self._analyzer = analyzer
        self._sync = sync
        self._on_corrected = on_corrected
        self._now = now
        self._redactor = PiiRedactor()
        self._lined_up: object = None
        fixes.refuse(self._log.refused())

    # ── 읽는 바퀴가 부르는 것 ───────────────────────────────────────────
    def line_up(self) -> bool:
        """고침 파일이 바뀌었으면 넣을 것을 줄에 세우고, 지운 것은 되돌린다."""
        fixes = self._fixes.all()
        if self._fixes.version == self._lined_up:
            return False
        self._lined_up = self._fixes.version
        self._undo_removed({f.reading.id for f in fixes})
        waiting: dict[str, list[_Placed]] = defaultdict(list)
        for placed in self._place(fixes):
            if placed.state == "waiting":
                waiting[placed.fix.name].append(placed)
        for name, rows in waiting.items():
            if len(rows) > MOST_AT_ONCE and not rows[0].fix.is_confirmed:
                print(f"[fix] {name}: 공지 {len(rows)}건이 바뀐다. 확인 전이라 넣지 않는다")
                continue
            ids = [p.notice.id for p in rows if p.notice]
            for notice_id in ids:
                self._log.ask(notice_id, "fix", self._now_iso())
            self._read_again(ids)
            print(f"[fix] {name}: {len(ids)}건을 넣는다", flush=True)
        return True

    def settle_days(self, before: Notice) -> None:
        """원문은 그대로인데 마감이 달라졌다. 이미 알린 기기에 또 알리지 않게 한다."""
        after = self._notices.get_by_id(before.id)
        if after is not None and after.deadlines != before.deadlines:
            self._on_corrected(before, after)

    def _undo_removed(self, left: set[str]) -> None:
        for notice_id, answer_id in self._log.fixed().items():
            notice = self._notices.get_by_id(notice_id)
            if answer_id in left or notice is None:
                continue
            note = self._log.of(notice_id)
            if note.kept is not None and note.kept.content_hash == notice.content_hash:
                kept = {name: getattr(note.kept, name) for name in _READ_VALUES}
                self._sync.put_back(replace(notice, **kept))
                print(f"[fix] {notice_id}: 고침을 지워 앞의 값으로 돌아간다", flush=True)
            self._log.note(notice_id, note.kept_by or "ai", self._now_iso())
            self._log.drop_kept(notice_id)
            self.settle_days(notice)

    # ── 관리자 화면이 부르는 것 ─────────────────────────────────────────
    def view(self, notice_id: str) -> dict[str, Any] | None:
        notice = self._notices.get_by_id(notice_id)
        if notice is None or notice.is_ad:
            return None
        note = self._log.of(notice_id)
        state = self._notices.get_sync_state(notice_id)
        is_link_only = notice.source_board in LINK_ONLY_BOARDS
        return {
            "id": notice.id,
            "title": notice.title,
            "source_url": notice.source_url,
            "body": body_as_text(self._notices.body(notice_id)) or notice.body_text,
            "values": self._values(notice),
            "before": self._values(note.kept) if note.kept and not note.asked_for else None,
            "read_by": self._read_by(notice, note),
            "read_at": note.read_at or (state.last_ai_attempt_at if state else ""),
            "reread": self._waiting_for(notice, note),
            # 고침이나 미리 읽은 답이 이기는 공지는 다시 물어도 값이 그대로다
            "can_reread": not is_link_only and not self._sync.has_answer(notice),
            "fix": self._fix_of(notice),
            "budget_left": self._analyzer.budget_left,
        }

    def reread(self, notice_id: str) -> str | None:
        """값을 넣지 않고 다시 묻기만 한다. 받아 둔 원문을 쓰고 학교에 바로 묻지 않는다."""
        notice = self._notices.get_by_id(notice_id)
        if notice is None or notice.is_ad or notice.source_board in LINK_ONLY_BOARDS:
            return None
        if self._analyzer.budget_left <= 0:
            return "no_budget"
        self._log.ask(notice_id, "reread", self._now_iso())
        self._read_again([notice_id])
        return "queued" if self._has_source(notice) else "waiting_source"

    def items(self) -> list[dict[str, str]]:
        placed = [p.to_dict() for p in self._place(self._fixes.all())]
        broken = [
            {"name": name, "notice_id": "", "title": "", "state": "rejected", "why": why}
            | {"added_at": ""}
            for name, why in self._fixes.broken.items()
        ]
        return broken + placed

    def put(self, name: str, rows: Sequence[Any], *, is_confirmed: bool) -> dict[str, Any]:
        """묶음을 넣는다. 원문 대조에서 떨어진 줄은 까닭만 남고 앞의 값이 그대로다."""
        safe, now = [self._masked(row) for row in rows], self._now_iso()
        fixes = fixes_of(name, safe, now)
        self._fixes.forgive(f.reading.id for f in fixes)
        placed = [self._checked(p) for p in self._place(fixes)]
        counts = {s: sum(p.state == s for p in placed) for s in ("used", "waiting")}
        changing = sum(p.state in {"passed", "waiting"} for p in placed)
        rejected = [
            {"key": p.fix.key, "why": p.why} for p in placed if p.state in {"rejected", "stale"}
        ]
        if changing > MOST_AT_ONCE and not is_confirmed:
            asked = {"count": changing}
            nothing = {"used": 0, "waiting": 0, "renamed": []}
            return {**nothing, "rejected": rejected, "needs_confirm": asked}
        self._fixes.put(name, safe, now, is_confirmed=True)
        for p in placed:
            if p.state == "rejected" and p.notice is not None and p.fix.reading.id:
                self._log.refuse(p.notice.id, p.fix.reading.id, p.why)
                self._fixes.refuse({p.fix.reading.id: p.why})
        passed = sum(p.state == "passed" for p in placed)
        renamed = [
            {"notice_id": p.notice.id, "title": p.notice.title, "names": names}
            for p in placed
            if p.notice and p.state in {"passed", "waiting"} and (names := p.left_behind)
        ]
        self._sync.apply_corrections(WAIT_S)
        return {
            "used": counts["used"] + passed,
            "waiting": counts["waiting"],
            "rejected": rejected,
            "needs_confirm": None,
            "renamed": renamed,
        }

    def remove(self, name: str) -> bool:
        """묶음을 통째로 지우고 바로 앞의 값으로 되돌린다."""
        if not self._fixes.remove(name):
            return False
        self._sync.apply_corrections(WAIT_S)
        return True

    def remove_from(self, notice_id: str) -> bool:
        """이 공지의 고침만 지운다. 같은 묶음의 다른 공지는 그대로다."""
        notice = self._notices.get_by_id(notice_id)
        mine = {p.fix.reading.id for p in self._fixes_on(notice)} if notice else set()
        if not mine:
            return False
        self._fixes.drop(mine)
        self._sync.apply_corrections(WAIT_S)
        return True

    def troubles(self) -> dict[str, str]:
        """공지마다 고침을 쓰지 못한 까닭. `다시 볼 공지`에 오른다."""
        return {
            p.notice.id: f"고침을 쓰지 않음: {p.why}"
            for p in self._place(self._fixes.all())
            if p.notice is not None and p.state in {"rejected", "stale"}
        }

    # ── 안에서 쓰는 것 ─────────────────────────────────────────────────
    def _place(self, fixes: Iterable[Fix]) -> list[_Placed]:
        """고침마다 갈 공지와 지금의 상태. 공지의 본문은 이름이 맞는 것만 연다."""
        fixes = list(fixes)
        wanted = {f.key for f in fixes}
        by_key: dict[str, list[Notice]] = defaultdict(list)
        for card in self._notices.list_cards() if wanted else ():
            key = reading_key(card.title, card.posted_at)
            if key in wanted and not card.is_ad and (full := self._notices.get_by_id(card.id)):
                by_key[key].append(full)
        marks = {n.id: self._sync.stored_mark(n) for same in by_key.values() for n in same}
        newest: set[tuple[str, str]] = set()
        out = []
        for fix in fixes:
            same = by_key[fix.key]
            # 제목과 날이 같은 사본은 원문의 지문으로 가른다
            owner = next(
                (n for n in same if marks[n.id] == fix.reading.mark),
                next((n for n in same if n.id == fix.notice_id), same[0] if same else None),
            )
            state, why = self._state_of(fix, owner, marks)
            if owner is not None and state in {"used", "waiting"}:
                if (owner.id, fix.reading.mark) in newest:
                    state, why = "rejected", "나중에 넣은 고침이 있습니다."
                newest.add((owner.id, fix.reading.mark))
            out.append(_Placed(fix, owner, state, why))
        return out

    def _state_of(self, fix: Fix, notice: Notice | None, marks: dict[str, str]) -> tuple[str, str]:
        if notice is None:
            return "rejected", "공지를 찾지 못했습니다."
        if notice.source_board in LINK_ONLY_BOARDS:
            return "rejected", "원문을 읽지 않는 게시판입니다."
        if marks[notice.id] != fix.reading.mark:
            return "stale", CHANGED_SOURCE
        if why := self._fixes.why_refused(fix.reading.id):
            return "rejected", why
        if self._log.of(notice.id).answer_id == fix.reading.id:
            return "used", ""
        return "waiting", "" if self._sync.has_materials(notice) else "원문을 받은 뒤 견줍니다."

    def _checked(self, placed: _Placed) -> _Placed:
        """받아 둔 자료가 다 있으면 넣기 전에 원문과 견준다."""
        fix, notice = placed.fix, placed.notice
        if placed.state != "waiting" or notice is None:
            return placed
        if not self._sync.has_materials(notice):
            told = fix.reading.answer.get("deadlines") or ()
            asked = (d for d in told if d.get("kind") in {"apply", "document"})
            ends = tuple((str(d.get("label")), str(d.get("ends_at"))) for d in asked)
            return replace(placed, ends=ends)
        found, why = self._analyzer.try_fix(fix.reading, **self._sync.asked_of(notice))
        if found is None:
            return _Placed(fix, notice, "rejected", why)
        ends = tuple((d.label, d.ends_at) for d in found.deadlines if d.kind.is_actionable)
        return _Placed(fix, notice, "passed", ends=ends)

    def _read_again(self, notice_ids: list[str]) -> None:
        """분석한 기록이 없는 공지는 원문부터 다시 받아야 읽는다."""
        unmarked = [i for i in notice_ids if self._notices.lacks_ai_mark(i)]
        self._notices.reread_pages(unmarked)
        self._notices.read_again([i for i in notice_ids if i not in unmarked])

    def _has_source(self, notice: Notice) -> bool:
        state = self._notices.get_sync_state(notice.id)
        is_waiting = state is not None and state.needs_reread
        return notice.detail_fetched and not is_waiting and self._sync.has_materials(notice)

    def _fix_of(self, notice: Notice) -> dict[str, Any] | None:
        """이 공지의 고침과, 지우면 값이 되돌아가는 공지의 수(1이나 0)."""
        mine = self._fixes_on(notice)
        if not mine:
            return None
        used, shown = self._log.fixed().get(notice.id), mine[0].to_dict()
        return {
            **{k: shown[k] for k in ("name", "state", "why", "added_at")},
            "count": int(any(p.fix.reading.id == used for p in mine)),
        }

    def _fixes_on(self, notice: Notice) -> list[_Placed]:
        """이 공지에 넣은 고침들. 나중에 넣은 것이 앞이다."""
        key = reading_key(notice.title, notice.posted_at)
        same = self._place([f for f in self._fixes.all() if f.key == key])
        return [p for p in same if p.notice is not None and p.notice.id == notice.id]

    def _waiting_for(self, notice: Notice, note: ReadingNote) -> str | None:
        """화면이 기다릴 것이 있는가. 지운 고침이 아직 되돌아가지 않은 것도 기다린다."""
        if note.read_by == "fix" and note.answer_id not in {
            f.reading.id for f in self._fixes.all()
        }:
            return "queued"
        if note.asked_for != "reread":
            return None
        state = self._notices.get_sync_state(notice.id)
        if state is not None and state.last_error == "ai_fell_back_to_rule":
            return "failed"
        return "queued" if self._has_source(notice) else "waiting_source"

    def _read_by(self, notice: Notice, note: ReadingNote) -> str:
        if note.read_by:
            return note.read_by
        if notice.analysis_source == "rule":
            return "rule"
        mark = self._sync.stored_mark(notice)
        is_seed = self._analyzer.seed_for(notice.title, notice.posted_at, mark)
        return "seed" if is_seed else "ai"

    def _values(self, notice: Notice) -> dict[str, Any]:
        """학생의 공지 화면에 나오는 것과 같은 모양."""
        shown = notice.to_detail_dict(now=self._now().astimezone(KST).replace(tzinfo=None))
        body = self._notices.body(notice.id)
        found = pick_apply_link(
            (body or {}).get("links", ()),
            notice.apply_method,
            body=body,
            body_text=notice.body_text,
        )
        return {
            "deadlines": shown["deadlines"],
            "benefit_text": shown["benefit_text"],
            "apply_url": found or notice.apply_url,
            "eligibility": _lines(shown["eligibility"]),
        }

    def _masked(self, value: Any) -> Any:
        """저장하기 전에 개인 전화번호와 메일을 가린다."""
        if isinstance(value, str):
            return self._redactor.redact(value)
        if isinstance(value, list):
            return [self._masked(v) for v in value]
        if isinstance(value, dict):
            return {k: self._masked(v) for k, v in value.items()}
        return value

    def _now_iso(self) -> str:
        return self._now().astimezone(UTC).isoformat(timespec="seconds")
