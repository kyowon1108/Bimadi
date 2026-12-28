"""공지 원문의 지문. 글이나 딸린 파일이 하나라도 바뀌면 달라진다."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable

from app.domain.mail_address import drop_mail


def source_mark(body_text: str, attachment_ids: Iterable[str], image_ids: Iterable[str]) -> str:
    """띄어쓰기와 부호는 보지 않는다. 화면에 맞게 줄을 다시 나눈 것은 바뀐 것이 아니다."""
    # 화면에 내며 메일을 가린 글로 만든 지문도 원문으로 만든 지문과 같아야 한다
    text = re.sub(r"[∼～〜]", "~", drop_mail(body_text).lower())
    text = re.sub(r"(?<=\d)\s*[./]\s*(?=\d)", ".", text)  # `1. 22.`와 `12. 2.`는 다른 날이다
    letters = re.sub(r"[^0-9a-z가-힣~.]|(?<!\d)\.|\.(?!\d)", "", text)
    parts = [letters, *sorted(attachment_ids), "|", *sorted(image_ids)]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]
