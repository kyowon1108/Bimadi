"""공지의 그림 가운데 표지로 쓸 포스터를 고른다."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from app.adapters.ai.image_prep import PictureLook, picture_look
from app.adapters.crawler.asset_reader import SafeImageCache
from app.adapters.crawler.body_images import says_poster
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.domain.notice import NoticeImage


def looks_like_poster(look: PictureLook) -> bool:
    """세로로 길고 바탕에 색이 있는 디자인. 흰 문서, 표 캡처, 로고, 가로 띠, 사진은 아니다."""
    colored = look.colorful >= 0.1 or look.white < 0.15
    return 1.2 <= look.ratio <= 4 and look.white < 0.55 and colored and look.is_drawn


def _is_blank_document(look: PictureLook) -> bool:
    return look.white >= 0.7 and look.colorful < 0.1


class CoverPicker:
    """AI가 고른 것, 포스터라고 이름 붙은 것, 포스터처럼 생긴 것 차례로 본다.

    AI가 못 읽은 공지에도 표지가 있어야 하고, 글이 많은 포스터는 AI가 문서로 보고 넘기기도 한다.
    받아 둔 그림에서만 골라 열리지 않는 그림이 표지가 되지 않는다.
    """

    def __init__(self, cache: SafeImageCache, guard: AllowlistedUrlGuard) -> None:
        self._cache = cache
        self._guard = guard

    def mark(self, images: Sequence[NoticeImage], ai_choice: int = -1) -> tuple[NoticeImage, ...]:
        chosen = ai_choice if 0 <= ai_choice < len(images) else self._by_look(images)
        return tuple(replace(img, is_poster=(i == chosen)) for i, img in enumerate(images))

    def _by_look(self, images: Sequence[NoticeImage]) -> int:
        looks: dict[int, PictureLook] = {}
        for i, img in enumerate(images):
            if not self._guard.can_open(img.source_url):
                continue
            kept = self._cache.get(self._guard.validate(img.source_url, asset=True))
            if kept is not None and (look := picture_look(kept[0])) is not None:
                looks[i] = look
        for i, look in looks.items():
            if says_poster(images[i].alt) and look.ratio >= 0.5 and not _is_blank_document(look):
                return i
        return next((i for i, look in looks.items() if looks_like_poster(look)), -1)
