"""학교 게시판에 올라온 광고 글을 가려낸다."""

from __future__ import annotations

import re

_AD_WORDS = re.compile(
    r"마사지|스웨디시|안마방|출장\s*안마|출장\s*(?:샵|케어|서비스)|방문\s*테라피|카지노|바카라|토토\s*사이트|홀덤"
    r"|작업\s*대출|유흥|콜걸|비아그라|시알리스"
)
_CONTACT_ID = re.compile(
    r"(?:라인|텔레(?:그램)?|카톡|위챗)\s*(?:아이디|ID|id)?\s*[:：]?\s*@?[A-Za-z]{2,}\d{2,}"
)


def looks_like_ad(title: str) -> bool:
    """제목만 보고 확실한 광고를 가린다. 애매한 글은 AI가 본문을 읽고 정한다."""
    return bool(_AD_WORDS.search(title) or _CONTACT_ID.search(title))
