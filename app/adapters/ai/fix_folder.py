"""배포하지 않고 넣는 고침. `DATA_DIR/readings/`의 파일 하나가 한 묶음이고, 지우면 되돌아간다.

줄 하나는 `app/seed/readings.json`과 같은 모양이다. 쓰기 전에 거치는 검사도 똑같다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.adapters.ai.ready_readings import ReadyReading

MOST_BYTES = 1024 * 1024
MOST_FILES = 30
MOST_AT_ONCE = 20  # 한 묶음이 이보다 많은 공지를 바꾸면 운영자에게 묻는다
_NAME = re.compile(r"[A-Za-z0-9_-]{1,60}")
_NUMBERS = ("days", "rules", "duties")


class BadFixError(ValueError):
    """고침 파일의 이름이나 모양이 틀렸다."""


@dataclass(frozen=True, slots=True)
class Fix:
    """고침 한 줄."""

    name: str  # 들어 있는 파일
    key: str  # 공지의 제목과 올린 날의 지문
    reading: ReadyReading
    why: str
    added_at: str
    notice_id: str = ""  # 제목과 날이 같은 공지가 둘일 때 어느 것인가
    is_confirmed: bool = False


class FixFolder:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._lock = threading.Lock()
        self._writing = threading.Lock()
        self._seen: tuple[tuple[str, int, int], ...] | None = None
        self._fixes: tuple[Fix, ...] = ()
        self._refused: dict[str, str] = {}
        self.broken: dict[str, str] = {}  # 읽지 못한 파일. 건너뛰고 알린다

    def look(self) -> bool:
        """파일이 바뀌었으면 다시 읽고 True. 바퀴마다 부르므로 내용은 바뀌었을 때만 연다."""
        now = tuple(
            (p.name, stat.st_mtime_ns, stat.st_size)
            for p in sorted(self._root.glob("*.json"))
            if (stat := p.stat())
        )
        with self._lock:
            if now == self._seen:
                return False
            self._seen, found = now, []
            self.broken = {}
            for name, _, size in now:
                stem = name.removesuffix(".json")
                try:
                    if size > MOST_BYTES * 2:  # 넣을 때 이미 쟀다. 손으로 놓은 파일을 막는다
                        raise BadFixError("파일이 너무 큽니다.")
                    found += _fixes_in(stem, json.loads((self._root / name).read_bytes()))
                except (OSError, ValueError) as exc:
                    self.broken[stem] = str(exc) if isinstance(exc, BadFixError) else "읽지 못함"
                    print(f"[fix] {stem} 파일을 건너뛴다: {type(exc).__name__}", flush=True)
            # 같은 공지에 고침이 둘이면 나중에 넣은 것이 이긴다
            self._fixes = tuple(sorted(found, key=lambda f: f.added_at, reverse=True))
        return True

    @property
    def version(self) -> object:
        """파일이 바뀌면 달라지는 값."""
        return self._seen

    def all(self) -> tuple[Fix, ...]:
        self.look()
        return self._fixes

    def find(self, key: str, mark: str) -> ReadyReading | None:
        """이 공지에 지금 쓸 고침. 원문이 그때와 다르거나 대조에서 떨어진 것은 없는 것과 같다."""
        return next(
            (
                f.reading
                for f in self._fixes
                if f.key == key and f.reading.mark == mark and f.reading.id not in self._refused
            ),
            None,
        )

    def refuse(self, reasons: Mapping[str, str]) -> None:
        """원문 대조에서 떨어진 고침. 답의 지문마다 까닭."""
        self._refused.update(reasons)

    def forgive(self, answer_ids: Iterable[str]) -> None:
        """다시 넣은 고침은 처음부터 견준다. 그사이 대조하는 규칙이 나아졌을 수 있다."""
        for answer_id in answer_ids:
            self._refused.pop(answer_id, None)

    def why_refused(self, answer_id: str) -> str:
        return self._refused.get(answer_id, "")

    def put(self, name: str, rows: Sequence[Any], added_at: str, *, is_confirmed: bool) -> None:
        saved = {"added_at": added_at, "confirmed": is_confirmed, "rows": list(rows)}
        _fixes_in(check_name(name), saved)
        with self._writing:
            self._root.mkdir(parents=True, exist_ok=True)
            is_new = not (self._root / f"{name}.json").exists()
            if is_new and len(list(self._root.glob("*.json"))) >= MOST_FILES:
                raise BadFixError(f"고침 파일은 {MOST_FILES}개까지입니다.")
            self._write(name, saved)

    def _write(self, name: str, saved: Any) -> None:
        target = self._root / f"{name}.json"
        draft = target.with_suffix(".new")
        draft.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        os.replace(draft, target)  # 쓰다 만 파일을 읽지 않게 한다

    def remove(self, name: str) -> bool:
        target = self._root / f"{check_name(name)}.json"
        with self._writing:
            if not target.is_file():
                return False
            target.unlink()
        return True

    def drop(self, answer_ids: Collection[str]) -> None:
        """이 고침들만 지운다. 함께 넣은 다른 줄은 넣은 때까지 그대로 둔다."""
        with self._writing:
            for name in {f.name for f in self.all() if f.reading.id in answer_ids}:
                target = self._root / f"{name}.json"
                saved = json.loads(target.read_bytes())
                rows = saved if isinstance(saved, list) else saved["rows"]
                fixes = _fixes_in(name, saved)
                left = [
                    row
                    for row, fix in zip(rows, fixes, strict=True)
                    if fix.reading.id not in answer_ids
                ]
                if left:
                    self._write(name, left if isinstance(saved, list) else {**saved, "rows": left})
                else:
                    target.unlink()


def check_name(name: str) -> str:
    if not _NAME.fullmatch(name):
        raise BadFixError("이름은 영문, 숫자, -, _ 60자까지입니다.")
    return name


def fixes_of(name: str, rows: Sequence[Any], added_at: str) -> list[Fix]:
    """아직 넣지 않은 줄들. 넣어도 되는지 미리 견줄 때 쓴다."""
    return _fixes_in(check_name(name), {"added_at": added_at, "rows": list(rows)})


def _fixes_in(name: str, saved: Any) -> list[Fix]:
    if isinstance(saved, list):  # `readings.json`을 그대로 놓은 파일
        saved = {"rows": saved}
    if not isinstance(saved, dict) or not isinstance(saved.get("rows"), list):
        raise BadFixError("고침은 줄의 목록이어야 합니다.")
    return [
        _fix_of(name, row, str(saved.get("added_at", "")), bool(saved.get("confirmed")))
        for row in saved["rows"]
    ]


def _fix_of(name: str, row: Any, added_at: str, is_confirmed: bool) -> Fix:
    if not isinstance(row, dict):
        raise BadFixError("고침 한 줄의 모양이 다릅니다.")
    texts = all(isinstance(row.get(k), str) and row[k] for k in ("key", "mark"))
    counts = all(type(row.get(k)) is int and row[k] >= 0 for k in _NUMBERS)
    if not (texts and counts and isinstance(row.get("answer"), dict)):
        raise BadFixError(
            "고침 한 줄에 key, mark, answer, days, rules, duties, pays가 있어야 합니다."
        )
    kept = {k: row.get(k) for k in ("key", "mark", "answer", *_NUMBERS, "pays")}
    answer_id = hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest()[:16]
    counted = (row[k] for k in _NUMBERS)
    reading = ReadyReading(
        row["answer"], row["mark"], *counted, bool(row.get("pays")), "fix", answer_id
    )
    why, notice_id = str(row.get("why", ""))[:300], str(row.get("for", ""))[:80]
    return Fix(name, row["key"], reading, why, added_at, notice_id, is_confirmed)
