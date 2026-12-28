"""공지 그림을 확인하고 보관한다."""

from __future__ import annotations

import contextlib
import hashlib
import os
import threading
import time
from pathlib import Path

from app.adapters.ai.image_prep import card_image, fit_image
from app.adapters.documents.errors import UnreadableAssetError
from app.domain.notice import CARD_EDITION

MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024
MAX_IMAGE_BYTES = 3 * 1024 * 1024
MAX_IMAGE_DOWNLOAD_BYTES = (
    25 * 1024 * 1024
)  # 인쇄용 포스터가 22MB다. 이보다 작으면 받아서 줄여 보관한다
MAX_NOTICE_IMAGE_TOTAL_BYTES = 6 * 1024 * 1024
MAX_PREVIEW_CHARS = 320
MAX_IMAGE_CACHE_DISK_BYTES = 200 * 1024 * 1024
CARD_SUFFIX = f".card{CARD_EDITION}"
OLD_CARD_SUFFIX = ".card"  # 새것을 만들 때까지만 쓴다


def detect_image_mime(data: bytes) -> str | None:
    """이미지 매직바이트 검증."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class SafeImageCache:
    """DATA_DIR/image_cache 아래에 검증된 포스터 이미지를 캐싱하고 총 200MB 이내로 유지한다."""

    def __init__(
        self, cache_dir: Path, *, max_cache_bytes: int = MAX_IMAGE_CACHE_DISK_BYTES
    ) -> None:
        self._cache_dir = cache_dir
        self._max_cache_bytes = max_cache_bytes
        self._lock = threading.Lock()
        self._shrink_lock = threading.Lock()
        self._card_lock = threading.Lock()
        self._no_card: set[Path] = set()  # 만들지 못한 것을 요청마다 다시 펼치지 않는다

    def shrink(self, url: str, data: bytes) -> bytes | None:
        """보관할 크기로 줄인다. 줄이다가 서버가 꺼진 그림은 하루 동안 다시 건드리지 않는다."""
        if len(data) <= MAX_IMAGE_BYTES:
            return data
        mark = self._paths(url)[0].with_suffix(".shrinking")
        with self._shrink_lock:
            try:
                if time.time() - mark.stat().st_mtime < 86_400:
                    return None
            except OSError:
                pass
            try:
                self._cache_dir.mkdir(parents=True, exist_ok=True)
                mark.write_bytes(b"")
                os.utime(mark)
            except OSError:  # 표시를 남길 수 없으면 줄이지 않는다
                return None
            try:
                return fit_image(data, MAX_IMAGE_BYTES)
            finally:
                with contextlib.suppress(OSError):
                    mark.unlink(missing_ok=True)

    def _paths(self, url: str) -> tuple[Path, Path]:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
        return self._cache_dir / f"{digest}.bin", self._cache_dir / f"{digest}.mime"

    def file_for(self, url: str) -> tuple[Path, str] | None:
        """받아 둔 그림의 파일과 형식. 내용은 읽지 않는다."""
        bin_path, mime_path = self._paths(url)
        try:
            if bin_path.is_file():
                return bin_path, mime_path.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        return None

    def card_for(self, url: str) -> Path | None:
        """카드에 쓸 작은 그림. 처음 볼 때 한 번 만들어 둔다. 만들 수 없으면 None."""
        source = self._paths(url)[0]
        old = source.with_suffix(OLD_CARD_SUFFIX)
        if not source.with_suffix(CARD_SUFFIX).is_file() and old.is_file():
            return old
        return self._make_card(source)

    def make_cards(self, urls: list[str], limit: int = 10) -> int:
        """받아 둔 표지의 작은 그림을 앞에서부터 조금씩 만든다. 새로 받지는 않는다."""
        waiting = [
            f
            for f in dict.fromkeys(self._paths(url)[0] for url in urls)
            if not (card := f.with_suffix(CARD_SUFFIX)).is_file()
            and card not in self._no_card
            and f.is_file()
        ]
        return sum(self._make_card(f) is not None for f in waiting[:limit])

    def _make_card(self, source: Path) -> Path | None:
        card = source.with_suffix(CARD_SUFFIX)
        try:
            if card.is_file():
                return card
            with self._card_lock:
                if card.is_file():
                    return card
                if card in self._no_card:
                    return None
                small = card_image(source.read_bytes())
                if small is None:
                    self._no_card.add(card)
                    return None
                tmp = card.with_suffix(".card.tmp")
                tmp.write_bytes(small)
                os.replace(tmp, card)
                source.with_suffix(OLD_CARD_SUFFIX).unlink(missing_ok=True)
                return card
        except OSError:
            return None

    def get(self, url: str) -> tuple[bytes, str] | None:
        bin_path, mime_path = self._paths(url)
        try:
            if bin_path.exists() and mime_path.exists():
                return bin_path.read_bytes(), mime_path.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        return None

    def put(self, url: str, data: bytes) -> str:
        if len(data) > MAX_IMAGE_BYTES:
            raise UnreadableAssetError("이미지 크기 상한(3MB)을 초과했습니다.")
        mime = detect_image_mime(data)
        if not mime:
            raise UnreadableAssetError("유효한 이미지 형식이 아닙니다.")
        with self._lock:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            bin_path, mime_path = self._paths(url)
            tid = threading.get_ident()
            tmp_mime = mime_path.with_suffix(f".mime.{tid}.tmp")
            tmp_bin = bin_path.with_suffix(f".bin.{tid}.tmp")
            tmp_mime.write_text(mime, encoding="utf-8")
            os.replace(tmp_mime, mime_path)
            tmp_bin.write_bytes(data)
            os.replace(tmp_bin, bin_path)
            self._drop_cards(bin_path)  # 원본이 바뀌면 다시 만든다
            self._no_card.discard(bin_path.with_suffix(CARD_SUFFIX))
            self._evict_if_needed(keep_bin=bin_path)
        return mime

    @staticmethod
    def _drop_cards(source: Path) -> None:
        for suffix in (CARD_SUFFIX, OLD_CARD_SUFFIX):
            source.with_suffix(suffix).unlink(missing_ok=True)

    @staticmethod
    def _card_bytes(source: Path) -> int:
        size = 0
        for suffix in (CARD_SUFFIX, OLD_CARD_SUFFIX):
            with contextlib.suppress(OSError):
                size += source.with_suffix(suffix).stat().st_size
        return size

    def _drop_lonely_cards(self) -> None:
        """만드는 사이에 원본이 지워진 작은 그림을 치운다."""
        for suffix in (CARD_SUFFIX, OLD_CARD_SUFFIX):
            for card in self._cache_dir.glob(f"*{suffix}"):
                if not card.with_suffix(".bin").is_file():
                    with contextlib.suppress(OSError):
                        card.unlink(missing_ok=True)

    def _evict_if_needed(self, *, keep_bin: Path | None = None) -> None:
        if self._max_cache_bytes <= 0 or not self._cache_dir.exists():
            return
        self._drop_lonely_cards()
        entries: list[tuple[int, str, int, Path]] = []
        total_bytes = 0
        for bin_file in self._cache_dir.glob("*.bin"):
            try:
                st = bin_file.stat()
            except OSError:
                continue
            mime_file = bin_file.with_suffix(".mime")
            mime_size = 0
            try:
                if mime_file.exists():
                    mime_size = mime_file.stat().st_size
            except OSError:
                pass
            entry_size = st.st_size + mime_size + self._card_bytes(bin_file)
            total_bytes += entry_size
            entries.append((st.st_mtime_ns, bin_file.name, entry_size, bin_file))

        if total_bytes <= self._max_cache_bytes:
            return

        entries.sort(key=lambda item: (item[0], item[1]))
        for _mtime_ns, _name, entry_size, bin_file in entries:
            if total_bytes <= self._max_cache_bytes:
                break
            if (
                keep_bin is not None
                and bin_file == keep_bin
                and entry_size <= self._max_cache_bytes
            ):
                continue
            mime_file = bin_file.with_suffix(".mime")
            with contextlib.suppress(OSError):
                self._drop_cards(bin_file)
            try:
                bin_file.unlink(missing_ok=True)
            except OSError:
                pass
            try:
                mime_file.unlink(missing_ok=True)
            except OSError:
                pass
            total_bytes -= entry_size
