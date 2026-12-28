"""지난 공지의 마감과 금액. 원문을 미리 읽어 둔 것이라 켜질 때 빈 칸만 채운다."""

from __future__ import annotations

import json
from pathlib import Path

_FILE = Path(__file__).with_name("past_facts.json")


def past_facts() -> dict[str, tuple[str, str]]:
    """공지 번호마다 (마감, 금액). 없으면 빈 글자다."""
    raw = json.loads(_FILE.read_text(encoding="utf-8"))
    return {notice_id: (ends_at, benefit) for notice_id, (ends_at, benefit) in raw.items()}
