"""최근 예외. 메모리에만 두고, 요청에 들어 있던 글자는 지운다."""

from __future__ import annotations

import re
import threading
import time
import traceback
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any

from app.domain.metrics import Counter, Reading

KEEP = 50
FRAMES = 8
MAX_MESSAGE = 300
APP_ROOT = Path(__file__).resolve().parents[3]
_STUDENT_ID = re.compile(r"stu-[0-9a-f]{4,}")
HIDDEN = "[hidden]"


@dataclass(slots=True)
class ErrorGroup:
    type: str
    where: str  # `GET /api/v1/notices/{notice_id}` 또는 `job:sync`
    message: str
    stack: list[str]
    first_at: float
    last_at: float
    count: int = 1


class ErrorLog:
    """같은 곳에서 난 같은 예외는 하나로 묶어 센다."""

    def __init__(
        self, redact: Callable[[str], str], *, clock: Callable[[], float] = time.time
    ) -> None:
        self._redact = redact
        self._clock = clock
        self._lock = threading.Lock()
        self._groups: OrderedDict[tuple[str, str, str], ErrorGroup] = OrderedDict()
        self._fresh = 0

    def record(
        self,
        error: BaseException,
        where: str,
        *,
        secrets: Iterable[str] = (),
        withhold: bool = False,
    ) -> None:
        """`secrets`는 검색어와 쿠키처럼 적으면 안 되는 글자. `withhold`면 말을 아예 적지 않는다."""
        stack = _frames(error.__traceback__)
        kind, now = type(error).__name__, self._clock()
        key = (kind, where, stack[-1] if stack else "")
        message = HIDDEN if withhold else self._clean(str(error), secrets)
        with self._lock:
            self._fresh += 1
            known = self._groups.pop(key, None)
            if known is None:
                known = ErrorGroup(kind, where, message, stack, now, now, 0)
            known.count += 1
            known.last_at, known.message = now, message
            self._groups[key] = known
            while len(self._groups) > KEEP:
                self._groups.popitem(last=False)

    def _clean(self, message: str, secrets: Iterable[str]) -> str:
        for secret in sorted({s for s in secrets if len(s) > 1}, key=len, reverse=True):
            message = message.replace(secret, HIDDEN)
        message = _STUDENT_ID.sub(HIDDEN, message)
        return self._redact(" ".join(message.split()))[:MAX_MESSAGE]

    def read(self) -> Reading:
        """지난번에 읽은 뒤로 난 예외의 수."""
        with self._lock:
            fresh, self._fresh = self._fresh, 0
        return Reading({Counter.EXCEPTIONS: fresh})

    def recent(self) -> list[dict[str, Any]]:
        with self._lock:
            groups = list(reversed(self._groups.values()))
        return [
            {
                "type": g.type,
                "where": g.where,
                "message": g.message,
                "stack": g.stack,
                "first_at": g.first_at,
                "last_at": g.last_at,
                "count": g.count,
            }
            for g in groups
        ]


def _frames(trace: TracebackType | None) -> list[str]:
    """파일, 줄, 함수 이름만. 변수의 값은 보지 않는다. 우리 코드에서 난 줄까지만 남긴다."""
    found = []
    for frame in traceback.extract_tb(trace):
        path = Path(frame.filename)
        mine = path.is_relative_to(APP_ROOT) and ".venv" not in path.parts
        name = path.relative_to(APP_ROOT).as_posix() if mine else "/".join(path.parts[-2:])
        found.append((mine, f"{name}:{frame.lineno} in {frame.name}"))
    last_mine = max((i for i, (mine, _) in enumerate(found) if mine), default=len(found) - 1)
    kept = [text for i, (mine, text) in enumerate(found) if mine or i > last_mine]
    return kept[-FRAMES:]
