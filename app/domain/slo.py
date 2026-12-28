"""지키려는 가용성(SLO)과 남은 여유(error budget). 숫자는 여기서만 정한다.

1분마다 나빴던 몫을 0에서 1로 매긴다(time-based SLI). 서버가 꺼져 있었으면 1, 켜져 있었으면 그
1분의 5xx 비율이다. 꺼진 시간과 오류를 한 값으로 볼 수 있고, 요청이 적은 밤에 하나가 실패해도
한 분보다 많이 깎이지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass

SLO_TARGET = 0.995
SLO_WINDOW_MINUTES = 7 * 24 * 60
MIN_UP_SECONDS = 30.0  # 1분의 절반도 켜져 있지 않았으면 꺼진 분이다


@dataclass(frozen=True, slots=True)
class Health:
    """`minutes` 가운데 나빴던 몫의 합이 `bad`다. 기록이 시작되기 전은 세지 않는다."""

    minutes: int
    bad: float

    @property
    def availability(self) -> float | None:
        return 1 - self.bad / self.minutes if self.minutes else None

    @property
    def budget_minutes(self) -> float:
        """이레 동안 나빠도 되는 분."""
        return SLO_WINDOW_MINUTES * (1 - SLO_TARGET)

    @property
    def budget_left(self) -> float:
        """1이면 하나도 쓰지 않았고, 0보다 작으면 SLO를 어겼다."""
        return 1 - self.bad / self.budget_minutes
