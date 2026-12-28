"""컨테이너의 CPU와 메모리 한도, CPU를 못 받고 기다린 횟수(throttling). cgroup v1과 v2."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.domain.metrics import Counter, Reading

MB = 1024 * 1024
NO_LIMIT_MB = 1024 * 1024  # v1은 한도가 없으면 아주 큰 수를 준다


@dataclass(frozen=True, slots=True)
class _Throttle:
    periods: int
    throttled: int


class Cgroup:
    """파일을 못 읽는 곳에서는 None을 준다. 화면에는 No data로 나온다."""

    def __init__(
        self, root: Path = Path("/sys/fs/cgroup"), mine: Path = Path("/proc/self/cgroup")
    ) -> None:
        self._root = root
        self._paths = _own_paths(mine)

    def _read(self, v2: str, v1_controller: str, v1: str) -> str | None:
        own = self._paths.get("", "/").lstrip("/")
        v1_own = self._paths.get(v1_controller, "/").lstrip("/")
        for path in (
            self._root / own / v2,
            self._root / v2,  # 컨테이너 안에서는 제 몫이 꼭대기에 보인다
            self._root / v1_controller / v1_own / v1,
            self._root / v1_controller / v1,
        ):
            try:
                return path.read_text(encoding="ascii")
            except OSError:
                continue
        return None

    def memory_limit_mb(self) -> float | None:
        raw = self._read("memory.max", "memory", "memory.limit_in_bytes")
        try:
            limit = int(raw or "") / MB
        except ValueError:  # 한도가 없으면 "max"라고 적혀 있다
            return None
        return limit if limit < NO_LIMIT_MB else None

    def cpu_limit_cores(self) -> float | None:
        raw = self._read("cpu.max", "cpu", "cpu.cfs_quota_us")
        try:
            if raw and " " in raw.strip():
                quota, period = raw.split()
            else:
                quota, period = raw or "", self._read("-", "cpu", "cpu.cfs_period_us") or ""
            cores = int(quota) / int(period)
        except (ValueError, ZeroDivisionError):
            return None
        return cores if cores > 0 else None  # v1은 한도가 없으면 -1이다

    def throttle(self) -> _Throttle | None:
        raw = self._read("cpu.stat", "cpu", "cpu.stat")
        values = dict(line.split() for line in (raw or "").splitlines() if len(line.split()) == 2)
        try:
            return _Throttle(int(values["nr_periods"]), int(values["nr_throttled"]))
        except (KeyError, ValueError):
            return None


def _own_paths(mine: Path) -> dict[str, str]:
    """컨트롤러 → 이 프로세스의 자리. v2는 빈 이름이다."""
    try:
        lines = mine.read_text(encoding="ascii").splitlines()
    except OSError:
        return {}
    found = {}
    for line in lines:
        _, controllers, path = line.split(":", 2)
        found |= dict.fromkeys(controllers.split(","), path)
    return found


class ThrottleProbe:
    def __init__(self, cgroup: Cgroup) -> None:
        self._cgroup = cgroup
        self._last = cgroup.throttle()

    def read(self) -> Reading:
        now, last = self._cgroup.throttle(), self._last
        self._last = now
        if now is None or last is None or not now.periods:
            return Reading()
        return Reading(
            {
                Counter.CPU_PERIODS: max(now.periods - last.periods, 0),
                Counter.CPU_THROTTLED_PERIODS: max(now.throttled - last.throttled, 0),
            }
        )
