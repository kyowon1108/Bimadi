"""첨부가 많을 때 무엇부터 읽을지 정한다. 채워서 내는 양식에는 마감과 자격이 적혀 있지 않다."""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

from app.domain.notice import AttachmentDeliveryMode, NoticeAttachment

_TELLS = re.compile(r"요강|공고|안내|계획|개요|일정|시행|지침|기준|내규|포스터")
_FORM = re.compile(
    r"서식|양식|신청서|지원서|이력서|동의서|서약서|추천서|확인서|체크리스트|예시|매뉴얼"
)

# AI에게 줄 첨부의 글에 붙이는 말
UNREAD_NOTE = "(열지 못했다)"
CUT_NOTE = "(뒤는 읽지 못했다)"

# 글 쪽에서 누른 것이 아니면 빈 파일을 주는 사이트. 2026-12-29에 견줘 보고 확인했다
OPENS_FROM_ITS_PAGE = frozenset(
    f"{name}.kw.ac.kr"
    for name in (
        *("snme", "electric", "elcomm", "ee", "semicon", "ei"),
        *("kwlife", "kwgame", "kwsee", "kwsports", "job"),
    )
)


def link_of(attachment: NoticeAttachment) -> str:
    """학생이 누르면 열 주소. 파일로 바로 갈 수 없으면 그 파일이 걸린 글이다."""
    is_direct = attachment.delivery_mode is AttachmentDeliveryMode.DIRECT_REDIRECT
    if is_direct and urlsplit(attachment.source_url).netloc not in OPENS_FROM_ITS_PAGE:
        return attachment.source_url
    return attachment.page_url


def telling_first(attachments: Iterable[NoticeAttachment]) -> list[NoticeAttachment]:
    """요강과 공고, 이름만으로 모르는 것, 양식 차례. 같은 종류끼리는 학교가 둔 차례를 지킨다."""

    def rank(attachment: NoticeAttachment) -> int:
        if _TELLS.search(attachment.filename):
            return 0  # `모집요강 및 지원서`처럼 함께 묶은 것도 여기다
        return 2 if _FORM.search(attachment.filename) else 1

    return sorted(attachments, key=rank)
