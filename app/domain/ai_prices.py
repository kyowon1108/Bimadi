"""AI 호출의 어림 비용. 단가는 여기에만 둔다.

출처: https://platform.claude.com/docs/en/models/sonnet-5-6/overview (2026-12-27 확인)
단위는 백만 토큰에 달러. 표에 없는 모델은 비용을 말하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Price:
    input: float
    output: float
    cache_write: float
    cache_read: float


PRICES: dict[str, Price] = {
    "claude-sonnet-5-6": Price(input=2.0, output=10.0, cache_write=2.5, cache_read=0.10),
}


def cost_usd(
    model: str, *, input: int, output: int, cache_write: int = 0, cache_read: int = 0
) -> float | None:
    price = PRICES.get(model)
    if price is None:
        return None
    return (
        input * price.input
        + output * price.output
        + cache_write * price.cache_write
        + cache_read * price.cache_read
    ) / 1_000_000
