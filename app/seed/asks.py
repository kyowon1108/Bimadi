"""전화하거나 메일을 보낼 때 그대로 쓰는 글. 내용은 `asks.json`에 있다.

쓸 때 본 답의 지문을 함께 적어 둔다. 답이 바뀌면 지문이 달라져 내보내지 않는다.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path


@cache
def _asks() -> dict[str, dict[str, str]]:
    return json.loads(Path(__file__).with_name("asks.json").read_text(encoding="utf-8"))


def ask_of(question_id: str, fingerprint: str) -> str:
    found = _asks().get(question_id)
    return found["text"] if found is not None and found["of"] == fingerprint else ""
