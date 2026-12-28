"""크롤러 어댑터 패키지."""

from app.adapters.crawler.asset_reader import (
    SafeImageCache,
    UnreadableAssetError,
    detect_image_mime,
)
from app.adapters.crawler.board_parsers import (
    AiconWidgetParser,
    CampusPortalParser,
    DepartmentBoardParser,
    MainKwBoardParser,
    RawNoticeDetail,
    RawNoticeListItem,
    week_monday,
)
from app.adapters.crawler.politeness_gate import ServerPolitenessGate
from app.adapters.crawler.url_guard import BOARD_SPECS, AllowlistedUrlGuard, UnsafeUrlError

__all__ = [
    "BOARD_SPECS",
    "AiconWidgetParser",
    "AllowlistedUrlGuard",
    "CampusPortalParser",
    "DepartmentBoardParser",
    "MainKwBoardParser",
    "RawNoticeDetail",
    "RawNoticeListItem",
    "SafeImageCache",
    "ServerPolitenessGate",
    "UnreadableAssetError",
    "UnsafeUrlError",
    "detect_image_mime",
    "week_monday",
]
