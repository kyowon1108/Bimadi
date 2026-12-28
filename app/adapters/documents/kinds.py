"""파일의 종류. 이름이 아니라 속을 보고 안다. `.hwpx`라는 이름의 옛 한글 파일이 실제로 올라온다."""

from __future__ import annotations

import io
import zipfile
from enum import StrEnum

_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_PICTURES = (b"\xff\xd8\xff", b"\x89PNG\r\n", b"GIF8", b"BM")
_TEXTS = frozenset({"txt", "csv", "md"})


class Kind(StrEnum):
    PDF = "pdf"
    HWP = "hwp"
    HWPX = "hwpx"
    DOCX = "docx"
    XLSX = "xlsx"
    PPTX = "pptx"
    ZIP = "zip"
    PICTURE = "picture"
    TEXT = "text"
    OLD_OFFICE = "old_office"  # doc, xls, ppt
    UNKNOWN = "unknown"


def kind_of(data: bytes, ext: str = "") -> Kind:
    if data.startswith(b"%PDF"):
        return Kind.PDF
    if data.startswith(_OLE):
        return _inside_ole(data)
    if data.startswith(b"PK\x03\x04"):
        return _inside_zip(data)
    if data.startswith(_PICTURES) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        return Kind.PICTURE
    if b"%PDF-" in data[:1024]:  # 앞에 군더더기가 붙은 PDF. 압축 속의 PDF와 헷갈리지 않게 뒤에 본다
        return Kind.PDF
    return Kind.TEXT if ext in _TEXTS else Kind.UNKNOWN


def _inside_ole(data: bytes) -> Kind:
    import olefile

    with olefile.OleFileIO(io.BytesIO(data)) as ole:
        if ole.exists("FileHeader") and ole.openstream("FileHeader").read(8) == b"HWP Docu":
            return Kind.HWP
    return Kind.OLD_OFFICE


def _inside_zip(data: bytes) -> Kind:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile:
        return Kind.UNKNOWN
    marks = {
        "Contents/section": Kind.HWPX,
        "word/document.xml": Kind.DOCX,
        "xl/workbook.xml": Kind.XLSX,
        "ppt/presentation.xml": Kind.PPTX,
    }
    for mark, kind in marks.items():
        if any(name.startswith(mark) for name in names):
            return kind
    return Kind.ZIP
