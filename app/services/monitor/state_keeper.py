"""배포로 다시 켜져도 이어 볼 값을 맡아 둔다."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from app.ports.ops import OpsRepository


class Keepable(Protocol):
    def dump(self) -> dict[str, Any]: ...

    def load(self, saved: dict[str, Any]) -> None: ...


class StateKeeper:
    def __init__(self, repo: OpsRepository, parts: Mapping[str, Keepable]) -> None:
        self._repo = repo
        self._parts = parts
        self._saved: dict[str, dict[str, Any]] = {}

    def restore(self) -> None:
        for name, part in self._parts.items():
            try:
                if saved := self._repo.load_state(name):
                    part.load(saved)
            except (TypeError, ValueError, AttributeError) as error:
                # 칸이 바뀐 옛 기록이다. 비운 채로 시작한다
                print(f"[monitor] {name} 기록을 버린다: {type(error).__name__}", flush=True)

    def save(self) -> None:
        """바뀐 것만 적는다."""
        now = {name: part.dump() for name, part in self._parts.items()}
        changed = {name: body for name, body in now.items() if body != self._saved.get(name)}
        if changed:
            self._repo.save_states(changed)
            self._saved = now
