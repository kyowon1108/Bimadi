"""첨부 하나를 읽는 순서. 속을 보고 종류를 알고, 맞는 방법으로 읽고, 정말 읽혔는지 확인한다."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, replace
from enum import StrEnum

from app.adapters.documents.errors import LockedAssetError, UnreadableAssetError
from app.adapters.documents.flow import Written
from app.adapters.documents.hwp5 import pictures_in_hwp5, read_hwp5
from app.adapters.documents.kinds import Kind, kind_of
from app.adapters.documents.pdf import is_garbled, read_pdf
from app.adapters.documents.xml_docs import Package, read_docx, read_hwpx, read_pptx, read_xlsx

MAX_BYTES = 15 * 1024 * 1024
MAX_UNPACKED = 10 * 1024 * 1024
MAX_CHARS = 20_000
MAX_PICTURES = 4
MAX_INNER_FILES = 5
ENOUGH_CHARS = 40  # 이보다 짧고 그림이 들어 있으면 그림이 본문인 문서다


class ReadState(StrEnum):
    READ = "read"
    PARTLY = "partly"  # 길거나 많아서 일부만 읽었다. 못 본 곳에 마감이 있을 수 있다
    PICTURES = "pictures"  # 글이 없어 그림으로 준다
    EMPTY = "empty"  # 열렸는데 글도 그림도 없다
    LOCKED = "locked"
    UNSUPPORTED = "unsupported"
    BROKEN = "broken"

    @property
    def is_seen(self) -> bool:
        return self in {ReadState.READ, ReadState.PARTLY, ReadState.PICTURES}


@dataclass(frozen=True, slots=True)
class Reading:
    state: ReadState
    text: str = ""
    pictures: tuple[bytes, ...] = ()
    own_chars: int = -1  # 문서에 정말 적힌 글자 수. 모르면 -1
    is_cut: bool = False  # 끝까지 읽지 못했다

    @classmethod
    def of(cls, written: Written, pictures: list[bytes]) -> Reading:
        shown = tuple(p for p in pictures if picture_size(p))  # 머리말만 그림인 것을 뺀다
        is_cut = written.is_cut or len(shown) > MAX_PICTURES
        return cls(ReadState.READ, written.text, shown[:MAX_PICTURES], written.own_chars, is_cut)


_MEDIA = {
    Kind.HWPX: r"BinData/.+\.(?:jpe?g|png|bmp|gif)",
    Kind.DOCX: r"word/media/.+\.(?:jpe?g|png|gif)",
    Kind.PPTX: r"ppt/media/.+\.(?:jpe?g|png|gif)",
}
_WORDS = {
    Kind.HWPX: read_hwpx,
    Kind.DOCX: read_docx,
    Kind.PPTX: read_pptx,
    Kind.XLSX: read_xlsx,
}


class DocumentReader:
    def __init__(self, max_chars: int = MAX_CHARS) -> None:
        self._max_chars = max_chars

    def read(self, filename: str, data: bytes, ext: str = "") -> Reading:
        """어떤 파일이든 예외 없이 상태로 답한다. 못 읽은 것을 읽은 것으로 넘기지 않기 위해서다."""
        if not data:
            return Reading(ReadState.EMPTY)
        if len(data) > MAX_BYTES:
            return Reading(ReadState.UNSUPPORTED)
        try:
            return self._checked(self._read(data, kind_of(data, ext.lower().lstrip("."))))
        except LockedAssetError:
            return Reading(ReadState.LOCKED)
        except UnreadableAssetError:
            return Reading(ReadState.BROKEN)
        except Exception:  # noqa: BLE001  남이 만든 파일이다. 하나가 깨져도 공지는 읽는다
            return Reading(ReadState.BROKEN)

    def _checked(self, found: Reading) -> Reading:
        if found.state is ReadState.UNSUPPORTED:
            return found
        text = "" if is_garbled(found.text) else found.text
        is_cut = found.is_cut
        if len(text) > self._max_chars:
            text, is_cut = text[: self._max_chars].rsplit("\n", 1)[0], True
        own = len(text) if found.own_chars < 0 else min(found.own_chars, len(text))
        if own < ENOUGH_CHARS and found.pictures:
            state = ReadState.PICTURES
        else:
            state = ReadState.READ if own else ReadState.EMPTY
        if is_cut and state is not ReadState.EMPTY:
            state = ReadState.PARTLY
        return replace(found, text=text if own else "", state=state, own_chars=own, is_cut=is_cut)

    def _read(self, data: bytes, kind: Kind) -> Reading:
        if kind is Kind.PDF:
            return Reading.of(*read_pdf(data, max_chars=self._max_chars, max_pictures=MAX_PICTURES))
        if kind is Kind.HWP:
            words = read_hwp5(data, max_unpacked=MAX_UNPACKED)
            media = pictures_in_hwp5(data, MAX_UNPACKED) if words.own_chars < ENOUGH_CHARS else []
            return Reading.of(words, media)
        if kind in _WORDS:
            package = Package(data, MAX_UNPACKED)
            words = _WORDS[kind](package)
            wants_media = kind in _MEDIA and words.own_chars < ENOUGH_CHARS
            media = package.pictures(_MEDIA[kind], MAX_UNPACKED) if wants_media else []
            return Reading.of(words, media)
        if kind is Kind.ZIP:
            return self._read_archive(data)
        if kind is Kind.PICTURE:
            return Reading.of(Written("", 0), [data])
        if kind is Kind.TEXT:
            return Reading(ReadState.READ, _decode(data))
        return Reading(ReadState.UNSUPPORTED)

    def _read_archive(self, data: bytes) -> Reading:
        """묶음 안의 문서를 하나씩 읽어 이름과 함께 잇는다. 묶음 안의 묶음은 열지 않는다."""
        parts: list[str] = []
        pictures: list[bytes] = []
        left, own, is_cut = MAX_UNPACKED, 0, False
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = [i for i in archive.infolist() if not i.is_dir() and i.file_size]
            opened = 0
            for info in sorted(files, key=lambda i: _rank(_name_of(i))):
                if opened >= MAX_INNER_FILES or info.file_size > left or info.flag_bits & 1:
                    is_cut = True
                    continue
                left -= info.file_size
                body, ext = archive.read(info), _name_of(info).rsplit(".", 1)[-1].lower()
                if kind_of(body, ext) in {Kind.ZIP, Kind.UNKNOWN, Kind.OLD_OFFICE}:
                    is_cut = True
                    continue
                opened += 1
                inner = self.read(_name_of(info), body, ext)
                is_cut |= inner.is_cut or not inner.state.is_seen
                own += max(inner.own_chars, 0)
                if inner.text:
                    parts.append(f"[묶음 안의 파일: {_name_of(info)}]\n{inner.text}")
                pictures.extend(inner.pictures[: MAX_PICTURES + 1 - len(pictures)])
        if not parts and not pictures:
            return Reading(ReadState.UNSUPPORTED)
        return Reading.of(Written("\n\n".join(parts), own, is_cut), pictures)


def picture_size(data: bytes) -> tuple[int, int] | None:
    """펼치지 않고 크기만 읽는다. 열리지 않거나 중간에서 끊겼으면 그림이 아니다."""
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as opened:
            size = opened.size
            opened.verify()
            return size
    except (OSError, ValueError, SyntaxError, UnidentifiedImageError, Image.DecompressionBombError):
        return None


_TELLS = re.compile(r"요강|공고|안내|모집|계획|일정|선발")
_FORM = re.compile(r"양식|서식|신청서|지원서|동의서|추천서")


def _rank(name: str) -> int:
    return 0 if _TELLS.search(name) and not _FORM.search(name) else 2 if _FORM.search(name) else 1


def _name_of(info: zipfile.ZipInfo) -> str:
    """윈도우에서 묶은 한글 이름은 다른 글자로 읽힌다."""
    name = info.filename
    if not info.flag_bits & 0x800:
        try:
            name = name.encode("cp437").decode("cp949")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return name.rsplit("/", 1)[-1]


def _decode(data: bytes) -> str:
    for name in ("utf-8-sig", "cp949"):
        try:
            return data[:MAX_UNPACKED].decode(name)
        except UnicodeDecodeError:
            continue
    return data[:MAX_UNPACKED].decode("utf-8", errors="replace")
