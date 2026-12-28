"""알림 규칙표와 그 상태. 문턱은 여기서만 정하고 화면의 색과 문턱선도 같은 표를 쓴다."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum


class Signal(StrEnum):
    """규칙이 보는 값. 어떻게 재는지는 services/monitor/signals.py가 안다."""

    ERROR_SHARE = "error_share"
    P95_MS = "p95_ms"
    SHED = "shed"
    RSS_SHARE = "rss_share"
    CPU_THROTTLED = "cpu_throttled"
    LOOP_LAG_MS = "loop_lag_ms"
    POOL_WAITING = "pool_waiting"
    DISK_FREE = "disk_free"
    WAL_MB = "wal_mb"
    RESTARTS = "restarts"
    CRAWLER_STALE = "crawler_stale"
    JOB_FAILURES = "job_failures"
    AI_CAP_SHARE = "ai_cap_share"
    AI_FAILURES = "ai_failures"
    BUDGET_LEFT = "budget_left"
    REBUILD_S = "rebuild_s"


class Severity(StrEnum):
    WARNING = "warning"
    CRITICAL = "critical"


class AlertStatus(StrEnum):
    OK = "ok"
    PENDING = "pending"
    FIRING = "firing"
    NO_DATA = "no_data"


@dataclass(frozen=True, slots=True)
class AlertRule:
    name: str  # 기록에 남는 이름. 바꾸면 지난 기록과 이어지지 않는다
    title: str
    signal: Signal
    expr: str
    threshold: float
    for_s: float
    severity: Severity
    below: bool = False  # 작을수록 나쁜 값
    warn_at: float | None = None  # 울리기 전에 노랗게 보일 값

    def breaches(self, value: float | None) -> bool:
        return value is not None and _past(value, self.threshold, self.below)

    def level(self, value: float | None) -> AlertStatus | Severity:
        """지금 값만 본 색. 얼마나 이어졌는지는 보지 않는다."""
        if value is None:
            return AlertStatus.NO_DATA
        if self.breaches(value):
            return self.severity
        near = self.warn_at is not None and _past(value, self.warn_at, self.below)
        return Severity.WARNING if near else AlertStatus.OK


def _past(value: float, line: float, below: bool) -> bool:
    return value < line if below else value > line


W, C = Severity.WARNING, Severity.CRITICAL
S = Signal
RULES: tuple[AlertRule, ...] = (
    AlertRule(
        "High5xxRate",
        "오류율 높음",
        S.ERROR_SHARE,
        "5xx / 요청 [5분] > 1%",
        0.01,
        300,
        C,
        False,
        0.005,
    ),
    AlertRule(
        "HighLatencyP95",
        "응답 느림",
        S.P95_MS,
        "응답 시간 p95 [5분] > 1초",
        1000,
        300,
        W,
        False,
        500,
    ),
    AlertRule("LoadShedding", "요청 거절", S.SHED, "거절한 요청 [5분] > 0", 0, 0, C),
    AlertRule(
        "HighMemory", "메모리 부족", S.RSS_SHARE, "RSS / 한도 > 85%", 0.85, 300, C, False, 0.70
    ),
    AlertRule(
        "CPUThrottling",
        "CPU 스로틀링",
        S.CPU_THROTTLED,
        "스로틀된 주기 [5분] > 25%",
        0.25,
        300,
        W,
        False,
        0.10,
    ),
    AlertRule(
        "EventLoopLag",
        "이벤트 루프 지연",
        S.LOOP_LAG_MS,
        "최대 지연 [1분] > 200ms",
        200,
        120,
        W,
        False,
        100,
    ),
    AlertRule(
        "ThreadpoolQueue", "스레드 풀 대기", S.POOL_WAITING, "최대 대기 [1분] > 0", 0, 120, W
    ),
    AlertRule(
        "DiskAlmostFull", "디스크 부족", S.DISK_FREE, "디스크 여유 < 10%", 0.10, 60, C, True, 0.20
    ),
    AlertRule("LargeWAL", "WAL 커짐", S.WAL_MB, "SQLite WAL > 64MB", 64, 60, W, False, 32),
    AlertRule(
        "FrequentRestarts", "잦은 재시작", S.RESTARTS, "시작 [1시간] >= 3", 2, 0, W, False, 1
    ),
    AlertRule(
        "CrawlerStale",
        "수집 멈춤",
        S.CRAWLER_STALE,
        "마지막 성공 > 60분 (9~23시)",
        60,
        0,
        C,
        False,
        45,
    ),
    AlertRule(
        "RebuildHung",
        "갱신 멈춤",
        S.REBUILD_S,
        "화면 자료를 만드는 시간 > 120초",
        120,
        0,
        C,
        False,
        60,
    ),
    AlertRule("JobFailing", "작업 실패", S.JOB_FAILURES, "연속 실패 >= 3", 2, 0, W, False, 0),
    AlertRule("AIFailing", "AI 호출 실패", S.AI_FAILURES, "연속 실패 >= 3", 2, 0, C, False, 0),
    AlertRule(
        "AIDailyCap",
        "AI 한도 임박",
        S.AI_CAP_SHARE,
        "AI 호출 / 하루 한도 > 90%",
        0.90,
        0,
        W,
        False,
        0.75,
    ),
    AlertRule(
        "ErrorBudgetLow",
        "오류 예산 부족",
        S.BUDGET_LEFT,
        "남은 오류 예산 [7일] < 10%",
        0.10,
        0,
        C,
        True,
        0.30,
    ),
)


@dataclass(slots=True)
class AlertState:
    rule: AlertRule
    status: AlertStatus = AlertStatus.NO_DATA
    since: float = 0.0
    value: float | None = None
    unknown_since: float | None = None  # 울리는 중에 값을 모르게 된 때


@dataclass(frozen=True, slots=True)
class AlertChange:
    """켜지거나 꺼진 때. 기록으로 남긴다."""

    name: str
    firing: bool
    at: float
    value: float | None


# 울리던 값을 이만큼 모르면 더는 울린다고 하지 않는다. 밤에 요청이 없으면 아침까지 모른다
UNKNOWN_TOO_LONG = 30 * 60


class AlertTracker:
    """값이 문턱을 넘은 채 `for`만큼 이어지면 울린다."""

    def __init__(self, rules: Sequence[AlertRule], firing: Mapping[str, float]) -> None:
        """`firing`은 끄기 전에 울리던 것과 그때. 다시 켜도 이어서 본다."""
        self.states = [AlertState(rule) for rule in rules]
        for state in self.states:
            if state.rule.name in firing:
                state.status, state.since = AlertStatus.FIRING, firing[state.rule.name]

    def evaluate(
        self,
        now: float,
        values: Mapping[Signal, float | None],
        *,
        keep: Collection[Signal] = (),
    ) -> list[AlertChange]:
        """울리는 중에 값이 없거나 `keep`에 든 값이면 30분까지 그대로 둔다.

        모르는 것은 해소가 아니다.
        """
        changes = []
        for state in self.states:
            value = values.get(state.rule.signal)
            before, state.value = state.status, value
            if state.rule.breaches(value):
                state.unknown_since = None
                if before not in {AlertStatus.PENDING, AlertStatus.FIRING}:
                    state.status, state.since = AlertStatus.PENDING, now
                if state.status is not AlertStatus.FIRING and (
                    now - state.since >= state.rule.for_s
                ):
                    state.status, state.since = AlertStatus.FIRING, now
                    changes.append(AlertChange(state.rule.name, True, now, value))
                continue
            unknown = value is None or state.rule.signal in keep
            if before is AlertStatus.FIRING and unknown:
                state.unknown_since = now if state.unknown_since is None else state.unknown_since
                if now - state.unknown_since < UNKNOWN_TOO_LONG:
                    continue
            state.unknown_since = None
            state.status = AlertStatus.NO_DATA if value is None else AlertStatus.OK
            if before is not state.status:
                state.since = now
            if before is AlertStatus.FIRING:
                changes.append(AlertChange(state.rule.name, False, now, value))
        return changes
