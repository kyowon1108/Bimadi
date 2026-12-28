"""AI 호출의 성공과 실패, 토큰. 날마다 모델별로 모아 비용을 어림한다. 물은 내용은 보지 않는다."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.adapters.ai.llm_analyzers import BudgetedNoticeAnalyzer
from app.domain.ai_prices import cost_usd
from app.domain.metrics import Counter, Reading

KST = ZoneInfo("Asia/Seoul")
KEEP_DAYS = 14


@dataclass(slots=True)
class Usage:
    ok: int = 0
    failed: int = 0
    input: int = 0
    output: int = 0
    cache_write: int = 0
    cache_read: int = 0


class AiProbe:
    def __init__(self, *, now: Callable[[], datetime] = lambda: datetime.now(KST)) -> None:
        self._now = now
        self._lock = threading.Lock()
        self._days: dict[str, dict[str, Usage]] = {}
        self._fresh = Usage()
        self.last_error = ""
        self.failures_in_a_row = 0

    def attach(self, analyzer: BudgetedNoticeAnalyzer) -> None:
        """Claude에게 묻는 손잡이를 감싼다. 분석기의 코드는 그대로 둔다."""
        reader = analyzer._claude
        if reader is not None:
            reader._client = _MeteredClient(reader._client, self)

    def answered(self, model: str, reply: Any) -> None:
        used = reply.usage
        done = reply.stop_reason == "end_turn"  # 끝까지 답하지 못하면 분석기가 쓰지 않는다
        self._record(
            model=str(reply.model or model),
            seen=Usage(
                ok=int(done),
                failed=int(not done),
                input=used.input_tokens or 0,
                output=used.output_tokens or 0,
                cache_write=used.cache_creation_input_tokens or 0,
                cache_read=used.cache_read_input_tokens or 0,
            ),
            error="" if done else f"stop_reason={reply.stop_reason}",
        )

    def failed(self, model: str, error: Exception) -> None:
        self._record(model=model, seen=Usage(failed=1), error=type(error).__name__)

    def _record(self, *, model: str, seen: Usage, error: str) -> None:
        today = self._now().date()
        with self._lock:
            oldest = (today - timedelta(days=KEEP_DAYS)).isoformat()
            self._days = {day: used for day, used in self._days.items() if day > oldest}
            models = self._days.setdefault(today.isoformat(), {})
            for total in (models.setdefault(model, Usage()), self._fresh):
                for name, value in asdict(seen).items():
                    setattr(total, name, getattr(total, name) + value)
            self.failures_in_a_row = 0 if seen.ok else self.failures_in_a_row + 1
            if error:
                self.last_error = f"{self._now():%m-%d %H:%M} {error}"

    def read(self) -> Reading:
        with self._lock:
            seen, self._fresh = self._fresh, Usage()
        return Reading(
            {
                Counter.AI_OK: seen.ok,
                Counter.AI_FAILED: seen.failed,
                Counter.AI_INPUT: seen.input + seen.cache_write + seen.cache_read,
                Counter.AI_OUTPUT: seen.output,
            }
        )

    def by_day(self) -> dict[str, dict[str, Any]]:
        """날마다 모델을 합친 값. 단가를 모르는 모델이 섞이면 비용은 None이다."""
        with self._lock:
            days = {
                day: {m: asdict(u) for m, u in used.items()} for day, used in self._days.items()
            }
        found = {}
        for day, models in days.items():
            costs = [
                cost_usd(m, **{k: v for k, v in u.items() if k not in {"ok", "failed"}})
                for m, u in models.items()
                if u["input"] or u["output"]
            ]
            found[day] = {
                **{key: sum(u[key] for u in models.values()) for key in asdict(Usage())},
                "cost_usd": None if None in costs else sum(c for c in costs if c is not None),
            }
        return found

    def dump(self) -> dict[str, Any]:
        with self._lock:
            days = {
                day: {m: asdict(u) for m, u in used.items()} for day, used in self._days.items()
            }
        return {"days": days, "last_error": self.last_error}

    def load(self, saved: dict[str, Any]) -> None:
        with self._lock:
            self._days = {
                day: {m: Usage(**u) for m, u in models.items()}
                for day, models in saved.get("days", {}).items()
            }
            self.last_error = str(saved.get("last_error", ""))


class _MeteredClient:
    """`client.beta.messages.create`만 감싼다. 분석기가 쓰는 것은 이것뿐이다."""

    def __init__(self, client: Any, probe: AiProbe) -> None:
        self._client = client
        self._probe = probe

    @property
    def beta(self) -> _MeteredClient:
        return self

    @property
    def messages(self) -> _MeteredClient:
        return self

    def create(self, **request: Any) -> Any:
        model = str(request.get("model", ""))
        try:
            reply = self._client.beta.messages.create(**request)
        except Exception as error:
            self._probe.failed(model, error)
            raise
        try:
            self._probe.answered(model, reply)
        except Exception as error:  # 이미 값을 치른 답이다. 세지 못해도 돌려준다
            print(f"[ai] 토큰을 세지 못했다: {type(error).__name__}", flush=True)
        return reply
