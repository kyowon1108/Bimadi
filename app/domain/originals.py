"""공지의 원문을 지금도 읽을 수 있는가."""

from __future__ import annotations

from datetime import date
from urllib.parse import urlsplit

from app.domain.newer_notice import HEADQUARTERS

# 학교 본부 공지는 올라온 지 1년이 지나면 주소는 열리지만 내용 없이 틀만 나온다.
# 2026-12-28에 584건을 열어 보니 364일까지는 모두 있었고 366일부터 비어 있었다(채용 등 7건만 남음).
# 취업게시판과 학과 게시판은 그보다 오래된 글도 내용이 남아 있다.
KEPT_DAYS = 365


def readable_url(url: str, posted_at: str, today: date) -> str:
    """읽을 수 있으면 그 주소, 내용이 비었으면 빈 글자."""
    parts = urlsplit(url)
    if (parts.netloc, parts.path) != HEADQUARTERS:
        return url
    try:
        age = today - date.fromisoformat(posted_at[:10])
    except ValueError:
        return url
    return url if age.days < KEPT_DAYS else ""
