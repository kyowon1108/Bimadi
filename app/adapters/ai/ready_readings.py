"""밖에서 미리 읽어 둔 답. AI에게 묻는 대신 쓰고, 원문과 견주는 검사는 똑같이 거친다."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

SPARE_RULES = 2  # 첨부 하나를 못 읽어 조건 한둘이 빠지는 것은 봐준다
SEED = Path(__file__).resolve().parents[2] / "seed" / "readings.json"


@dataclass(frozen=True, slots=True)
class ReadyReading:
    """미리 읽은 답 하나와 그때 원문의 지문, 원문 대조를 통과한 마감과 조건의 수."""

    answer: dict[str, Any]
    mark: str
    days: int
    rules: int
    duties: int = 0
    pays: bool = False  # 혜택이 적혀 있었는가
    by: str = "seed"  # 배포에 든 답이면 seed, 배포 없이 넣은 고침이면 fix
    id: str = ""  # 고침의 지문. 같은 고침을 두 번 넣지 않는다

    def still_fits(self, days: int, rules: int) -> bool:
        """원문이 그대로인데도 여기서만큼 통과하지 못하면 답이나 검사가 잘못된 것이다."""
        return days >= self.days and rules >= self.rules - SPARE_RULES

    def missing(self, days: int, rules: int) -> int:
        """원문에서 찾지 못한 값의 수."""
        return max(0, self.days - days) + max(0, self.rules - rules)

    def is_whole(self, rules: int, duties: int, pays: bool) -> bool:
        """읽은 그대로 통과했는가. 첨부를 못 읽어 줄었으면 옛 값을 지우지 않는다."""
        return rules >= self.rules and duties >= self.duties and (pays or not self.pays)


class NoReadyAnswerError(RuntimeError):
    """넣은 고침이 대조에서 떨어졌다. AI에게 묻지 않고 앞의 값을 둔다."""

    def __init__(self, answer_id: str, why: str) -> None:
        super().__init__(why)
        self.answer_id, self.why = answer_id, why


class Fixes(Protocol):
    """배포 없이 넣은 고침들."""

    def find(self, key: str, mark: str) -> ReadyReading | None: ...

    def refuse(self, reasons: Mapping[str, str]) -> None: ...


class ReadyReadings:
    """공지의 제목과 올린 날로 찾고, 원문이 읽을 때 그대로일 때만 준다. 고침이 먼저다.

    학교가 마감을 늘리거나 조건을 더한 글에 옛 답을 쓰지 않는다. 제목이 같은 다른 글도 걸러진다.
    """

    def __init__(self, path: Path = SEED, fixes: Fixes | None = None) -> None:
        self._path = path
        self._fixes = fixes
        self._answers: dict[str, ReadyReading] | None = None

    @property
    def edition(self) -> str:
        """파일이 바뀌면 달라지는 이름. 같은 답을 두 번 넣지 않게 한다."""
        try:
            return hashlib.sha256(self._path.read_bytes()).hexdigest()[:10]
        except FileNotFoundError:
            return ""

    def find(self, title: str, posted_at: str, mark: str) -> ReadyReading | None:
        key = reading_key(title, posted_at)
        if self._fixes and (fix := self._fixes.find(key, mark)):
            return fix
        ready = self._all().get(key)
        return ready if ready is not None and ready.mark == mark else None

    def refuse(self, fix: ReadyReading, why: str) -> None:
        if self._fixes:
            self._fixes.refuse({fix.id: why})

    def _all(self) -> dict[str, ReadyReading]:
        if self._answers is None:
            try:
                rows = json.loads(self._path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                rows = []
            self._answers = {
                r["key"]: ReadyReading(
                    r["answer"], r["mark"], r["days"], r["rules"], r["duties"], r["pays"]
                )
                for r in rows
            }
        return self._answers


def reading_key(title: str, posted_at: str) -> str:
    """제목에는 상을 받은 학생의 이름이 들기도 한다. 저장소에 남지 않게 지문만 쓴다."""
    plain = f"{posted_at[:10]} {''.join(title.split())}"
    return hashlib.sha256(plain.encode()).hexdigest()[:20]
