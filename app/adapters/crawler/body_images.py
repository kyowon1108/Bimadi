"""본문에 놓인 그림의 주소를 찾는다.

한글이나 워드에서 붙여 넣은 글은 그림이 주소 없이 글 안에 통째로(`data:`) 들어 있다.
이런 그림은 `원문 주소&embedded=지문`이라는 이름으로 다른 그림과 같은 길에 보관한다.
보관한 것이 지워지면 원문에서 다시 꺼낸다.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from app.adapters.ai.image_prep import picture_size
from app.adapters.crawler.asset_reader import detect_image_mime
from app.adapters.crawler.url_guard import AllowlistedUrlGuard

MAX_NOTICE_IMAGES = 6
MIN_EMBEDDED_SIDE = 80  # 이보다 작으면 글머리 그림이나 이모티콘이다
_GUARD = AllowlistedUrlGuard()
_DECORATIVE = re.compile(
    r"/board/img/|/images?/(common|icon|btn)|ico_|ico-|btn_|bullet|blank\.gif|spacer|pixel|counter|emoticon",
    re.IGNORECASE,
)
# 블로그 글을 붙여 넣으면 src에는 흐린 그림이 오고 진짜 주소는 여기 있다
_REAL_ADDRESS = ("data-lazy-src", "data-original", "data-src", "src")
_EMBEDDED = re.compile(r"data:image/[\w.+-]+;base64,(.+)", re.IGNORECASE | re.DOTALL)
_EMBEDDED_NAME = re.compile(r"[?&]embedded=([0-9a-f]{16})$")
_POSTER_NAME = re.compile(r"포스터|웹\s*자보|홍보물|poster", re.IGNORECASE)


def says_poster(name: str) -> bool:
    """포스터라고 이름 붙였는가. 긴 대체 글은 본문을 옮긴 것이라 이름으로 보지 않는다."""
    return len(name) <= 80 and bool(_POSTER_NAME.search(name))


@dataclass(frozen=True, slots=True)
class BodyImage:
    url: str
    alt: str
    order: int
    data: bytes = b""  # 글 안에 통째로 든 그림만 채운다


def _address(img: Tag) -> str:
    for name in _REAL_ADDRESS:
        if found := str(img.get(name) or "").strip():
            return found
    first = str(img.get("srcset") or "").split(",")[0].split()
    return first[0] if first else ""


def _embedded(address: str, page_url: str) -> tuple[str, bytes] | None:
    match = _EMBEDDED.match(address)
    if match is None:
        return None
    try:
        data = base64.b64decode(match[1])
    except (binascii.Error, ValueError):
        return None
    size = picture_size(data) if detect_image_mime(data) else None
    if size is None or min(size) < MIN_EMBEDDED_SIDE:
        return None
    name = hashlib.sha256(data).hexdigest()[:16]
    return f"{page_url}{'&' if '?' in page_url else '?'}embedded={name}", data


def _all_images(body: Tag, page_url: str) -> Iterator[BodyImage]:
    for order, img in enumerate(body.find_all("img")):
        address = _address(img)
        alt = " ".join(str(img.get("alt") or "").split())[:120]
        if address[:5].lower() == "data:":
            if found := _embedded(address, page_url):
                yield BodyImage(found[0], alt, order, found[1])
            continue
        if not address or _DECORATIVE.search(address):
            continue
        try:
            url = urljoin(page_url, address)
            host = urlsplit(url).hostname
        except ValueError:
            continue
        if _GUARD.can_open(url):
            yield BodyImage(url, alt, order)
        else:  # 여기 자주 찍히는 곳이 누구나 여는 곳이면 url_guard에 더한다
            print(f"[image] 허용하지 않은 곳의 그림: {host} {page_url}", flush=True)


def find_images(body: Tag | None, page_url: str) -> list[BodyImage]:
    """본문 그림을 놓인 차례대로, 같은 그림은 한 번만."""
    if body is None:
        return []
    found: dict[str, BodyImage] = {}
    for image in _all_images(body, page_url):
        found.setdefault(image.url, image)
        if len(found) >= MAX_NOTICE_IMAGES:
            break
    return list(found.values())


def download_url(image_url: str) -> str:
    """학교 서버에 물을 주소. 글 안에 든 그림이면 그 글이다."""
    return _EMBEDDED_NAME.sub("", image_url)


def unpack(image_url: str, content: bytes) -> bytes:
    """받은 것에서 그림을 꺼낸다. 글 안에 든 그림이 아니면 그대로 준다."""
    if not _EMBEDDED_NAME.search(image_url):
        return content
    page = BeautifulSoup(content, "html.parser")
    for image in _all_images(page, download_url(image_url)):
        if image.url == image_url:
            return image.data
    return b""
