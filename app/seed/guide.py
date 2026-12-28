"""가이드의 상황별 순서와, 답을 한눈에 보이게 옮긴 모양.

모양은 옮길 때 본 답의 지문을 함께 적어 둔다. 답이 바뀌면 지문이 달라져 원래 글을 보인다.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

from app.domain.journeys import Journey, JourneyBook


def _read(name: str) -> Any:
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))


@cache
def journeys() -> JourneyBook:
    return JourneyBook(Journey.of(raw) for raw in _read("journeys.json"))


@cache
def _shapes() -> dict[str, dict[str, Any]]:
    return _read("answer_shapes.json")


def shape_of(question_id: str, fingerprint: str) -> dict[str, Any] | None:
    found = _shapes().get(question_id)
    return found if found is not None and found["of"] == fingerprint else None
