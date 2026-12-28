"""운영 달력. 철마다 할 일과 학생이 몰리는 날은 `upkeep.json`에 있다.

`python -m app.seed.upkeep`은 오늘 배포해도 되는지 답한다. 배포 관문(script/check)이 부른다.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import date, datetime
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

FILE = Path(__file__).with_name("upkeep.json")


@dataclass(frozen=True, slots=True)
class SeasonalTask:
    id: str
    starts_on: str
    ends_on: str
    title: str
    url: str


@dataclass(frozen=True, slots=True)
class BusyDay:
    day: str
    title: str


@dataclass(frozen=True, slots=True)
class UpkeepPlan:
    tasks: tuple[SeasonalTask, ...]
    busy_days: tuple[BusyDay, ...]
    deploy_anyway: frozenset[str]

    def busy_on(self, day: date) -> str:
        """학생이 몰리는 날이면 그 이름."""
        return next((b.title for b in self.busy_days if b.day == day.isoformat()), "")

    def blocks_deploy(self, day: date) -> str:
        """배포를 막는 까닭. 꼭 올려야 하는 날은 `deploy_anyway`에 적어 푼다."""
        return "" if day.isoformat() in self.deploy_anyway else self.busy_on(day)


@cache
def plan() -> UpkeepPlan:
    raw = json.loads(FILE.read_text(encoding="utf-8"))
    return UpkeepPlan(
        tuple(
            SeasonalTask(t["id"], t["from"], t["until"], t["title"], t["url"]) for t in raw["tasks"]
        ),
        tuple(BusyDay(b["day"], b["title"]) for b in raw["busy_days"]),
        frozenset(raw["deploy_anyway"]),
    )


def main() -> int:
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    if not (why := plan().blocks_deploy(today)):
        return 0
    print(f"오늘은 배포하지 않는다: {why}")
    print(f"꼭 올려야 하면 {FILE.name}의 deploy_anyway에 {today}를 적고 다시 커밋한다.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
