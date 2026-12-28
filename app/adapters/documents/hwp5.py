"""한글 5.x(`.hwp`). 문단과 표를 읽고, 글 사이에 끼어 있는 조판 부호는 버린다."""

from __future__ import annotations

import io
import struct
import zlib
from array import array
from collections.abc import Iterator

from app.adapters.documents.errors import LockedAssetError, UnreadableAssetError
from app.adapters.documents.flow import Flow, Written

PARA_TEXT, CTRL_HEADER, LIST_HEADER, TABLE = 67, 71, 72, 77
MAX_SECTIONS = 16
MAX_PICTURES = 5  # 쓰는 것보다 하나 더 꺼내, 남은 그림이 있는지 안다
_HEADER_BYTES = 40
_ONE_WIDE = {
    0: "",
    10: "\n",
    13: "\n",
    24: "-",
    25: "",
    26: "",
    27: "",
    28: "",
    29: "",
    30: " ",
    31: " ",
}
_CTRL_WIDTH = 8  # 표, 그림, 탭 같은 조판 부호는 글자 여덟 칸을 차지한다. 그 안은 글이 아니다
_NOT_CONTENT = {b"head", b"foot", b"tcmt"}  # 머리말, 꼬리말, 숨은 설명


def para_text(data: bytes) -> str:
    codes = array("H", data[: len(data) // 2 * 2])
    out: list[str] = []
    start = at = 0
    raw = codes.tobytes()

    def flush(end: int) -> None:
        if end > start:
            out.append(raw[start * 2 : end * 2].decode("utf-16-le", errors="ignore"))

    while at < len(codes):
        code = codes[at]
        if code >= 32:
            at += 1
            continue
        flush(at)
        if code in _ONE_WIDE:
            out.append(_ONE_WIDE[code])
            at += 1
        else:
            out.append(" " if code == 9 else "")
            at += _CTRL_WIDTH
        start = at
    flush(len(codes))
    return "".join(out)


class _TornError(Exception):
    """기록이 중간에서 끊겼다. 앞에서 읽은 것까지는 쓴다."""


def _records(stream: bytes) -> Iterator[tuple[int, int, bytes]]:
    at, end = 0, len(stream)
    while at + 4 <= end:
        head = struct.unpack_from("<I", stream, at)[0]
        at += 4
        size = head >> 20
        if size == 0xFFF:
            if at + 4 > end:
                raise _TornError
            size = struct.unpack_from("<I", stream, at)[0]
            at += 4
        if at + size > end:
            raise _TornError
        yield head & 0x3FF, (head >> 10) & 0x3FF, stream[at : at + size]
        at += size
    if at < end:
        raise _TornError


class _Section:
    """기록마다 깊이가 적혀 있다. 깊이를 보고 어느 표의 어느 칸인지 안다."""

    def __init__(self, flow: Flow) -> None:
        self._flow = flow
        self._tables: list[tuple[int, bool]] = []  # (표의 깊이, 칸이 시작됐는가)
        self._hidden = -1  # 이 깊이보다 안쪽은 읽지 않는다

    def feed(self, tag: int, level: int, data: bytes) -> None:
        if self._hidden >= 0:
            if level > self._hidden:
                return
            self._hidden = -1
        while self._tables and level <= self._tables[-1][0]:
            self._flow.close_table()
            self._tables.pop()
        if tag == PARA_TEXT:
            for line in para_text(data).split("\n"):
                self._flow.say(line)
                self._flow.end_line()
        elif tag == CTRL_HEADER:
            name = data[:4][::-1]
            if name == b"tbl ":
                self._flow.open_table()
                self._tables.append((level, False))
            elif name in _NOT_CONTENT:
                self._hidden = level
        elif tag == TABLE and self._tables:
            self._flow.close_cell()  # 표보다 먼저 나온 글은 표의 이름이다
            self._tables[-1] = (self._tables[-1][0], True)
        elif tag == LIST_HEADER and self._tables and level == self._tables[-1][0] + 1:
            if not self._tables[-1][1]:
                self._flow.open_cell(-1, 0)
            elif len(data) >= 16:
                col, row, cols, rows = struct.unpack_from("<4H", data, 8)
                self._flow.open_cell(row, col, rows, cols)

    def finish(self) -> None:
        while self._tables:
            self._flow.close_table()
            self._tables.pop()
        self._flow.end_line()


def read_hwp5(data: bytes, *, max_unpacked: int) -> Written:
    import olefile

    with olefile.OleFileIO(io.BytesIO(data)) as ole:
        if not ole.exists("FileHeader"):
            raise UnreadableAssetError("HWP FileHeader 스트림이 없습니다.")
        header = ole.openstream("FileHeader").read(256)
        if len(header) < _HEADER_BYTES:
            raise UnreadableAssetError("한글 파일의 머리말이 깨졌습니다.")
        flags = struct.unpack_from("<I", header, 36)[0]
        if flags & 0b110:
            raise LockedAssetError("암호가 걸렸거나 배포용으로 잠긴 한글 파일입니다.")
        names = sorted(
            (
                entry
                for entry in ole.listdir()
                if len(entry) == 2 and entry[0] == "BodyText" and entry[1].startswith("Section")
            ),
            key=lambda entry: int(entry[1][7:] or 0),
        )
        flow, left = Flow(), max_unpacked
        flow.is_cut = len(names) > MAX_SECTIONS
        for name in names[:MAX_SECTIONS]:
            stream, is_whole = _unpack(ole.openstream(name).read(), left, is_packed=bool(flags & 1))
            left -= len(stream)
            section = _Section(flow)
            try:
                for tag, level, body in _records(stream):
                    section.feed(tag, level, body)
            except _TornError:
                is_whole = False
            section.finish()
            flow.is_cut |= not is_whole
        return flow.written()


def _unpack(raw: bytes, left: int, *, is_packed: bool) -> tuple[bytes, bool]:
    """(푼 글, 끝까지 풀렸는가)."""
    is_whole = True
    if is_packed:
        inflate = zlib.decompressobj(-15)
        raw = inflate.decompress(raw, left + 1)
        if inflate.unconsumed_tail:
            raise UnreadableAssetError("HWP 본문 크기 상한(10MB)을 초과했습니다.")
        is_whole = inflate.eof
    if len(raw) > left:
        raise UnreadableAssetError("HWP 본문 크기 상한(10MB)을 초과했습니다.")
    return raw, is_whole


def pictures_in_hwp5(data: bytes, limit: int) -> list[bytes]:
    """글 없이 그림만 붙인 문서의 그림. 큰 것부터 다섯이고, 푼 크기를 모두 합쳐 상한을 지킨다."""
    import olefile

    with olefile.OleFileIO(io.BytesIO(data)) as ole:
        found: list[bytes] = []
        left = limit
        entries = [e for e in ole.listdir() if e[0] == "BinData" and ole.get_size(e) <= limit]
        for entry in sorted(entries, key=ole.get_size, reverse=True):
            if len(found) >= MAX_PICTURES or left <= 0:
                break
            body = ole.openstream(entry).read()
            if not body.startswith(_PICTURE_HEADS):
                body = _inflate_or_empty(body, left)
            if body.startswith(_PICTURE_HEADS) and len(body) <= left:
                found.append(body)
            left -= len(body)
        return found


_PICTURE_HEADS = (b"\xff\xd8\xff", b"\x89PNG", b"BM", b"GIF8")


def _inflate_or_empty(raw: bytes, limit: int) -> bytes:
    try:
        return zlib.decompressobj(-15).decompress(raw, limit)
    except zlib.error:
        return b""
