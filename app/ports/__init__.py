"""포트 패키지."""

from app.ports.gateways import (
    AnalysisResult,
    NoticeAIAnalyzer,
    OAuthProviderGateway,
)
from app.ports.repositories import (
    BookmarkRepository,
    CampusInfoRepository,
    NoticeRepository,
    StudentRepository,
)

__all__ = [
    "AnalysisResult",
    "BookmarkRepository",
    "CampusInfoRepository",
    "NoticeAIAnalyzer",
    "NoticeRepository",
    "OAuthProviderGateway",
    "StudentRepository",
]
