"""도메인 패키지."""

from app.domain.campus import AcademicEvent, BookingLink, DailyCafeteriaMenu, MealCorner
from app.domain.eligibility import EligibilityCriteria
from app.domain.notice import (
    AttachmentDeliveryMode,
    DeadlineKind,
    DeadlineSpec,
    MergedSourceRef,
    Notice,
    NoticeAttachment,
    NoticeImage,
    NoticePurpose,
)
from app.domain.ranking import NoticeDeduplicator, NoticeRanker, RankedNotice
from app.domain.student import BookmarkItem, StudentProfile

__all__ = [
    "AcademicEvent",
    "AttachmentDeliveryMode",
    "BookmarkItem",
    "BookingLink",
    "DailyCafeteriaMenu",
    "DeadlineKind",
    "DeadlineSpec",
    "EligibilityCriteria",
    "MealCorner",
    "MergedSourceRef",
    "Notice",
    "NoticeAttachment",
    "NoticeDeduplicator",
    "NoticeImage",
    "NoticePurpose",
    "NoticeRanker",
    "RankedNotice",
    "StudentProfile",
]
