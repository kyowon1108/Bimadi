"""PDF. 글을 꺼내고, 글이 없거나 깨진 쪽은 그림으로 그려 준다."""

from __future__ import annotations

import io
import threading

from app.adapters.documents.errors import LockedAssetError, UnreadableAssetError
from app.adapters.documents.flow import Written, tidy

MAX_PAGES = 30
MIN_PAGE_CHARS = 25  # 쪽 번호만 있는 쪽은 스캔한 것이다
PICTURE_WIDTH = 1200
MAX_PICTURE_SIDE = 4000
_ONE_AT_A_TIME = threading.Lock()  # PDFium은 여럿이 함께 쓰지 못한다


def is_garbled(text: str) -> bool:
    """글자 모양만 있고 어떤 글자인지 적혀 있지 않은 PDF는 엉뚱한 글자가 나온다."""
    seen = [c for c in text if not c.isspace()]
    if not seen:
        return True
    strange = sum(
        c == "\ufffd" or "\ue000" <= c <= "\uf8ff" or "\u3400" <= c <= "\u4dbf" or ord(c) < 32
        for c in seen
    )
    return strange * 20 > len(seen)


def read_pdf(data: bytes, *, max_chars: int, max_pictures: int) -> tuple[Written, list[bytes]]:
    import pypdfium2 as pdfium

    with _ONE_AT_A_TIME:
        try:
            document = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as error:
            if "password" in str(error).lower():
                raise LockedAssetError("암호가 걸린 PDF입니다.") from error
            raise UnreadableAssetError("PDF를 열지 못했습니다.") from error
        try:
            texts: list[str] = []
            pictures: list[bytes] = []
            size = 0
            is_cut = len(document) > MAX_PAGES
            for number in range(min(len(document), MAX_PAGES)):
                page = document[number]
                try:
                    text = _page_text(page)
                    is_words = not is_garbled(text) if text else not _has_picture(page)
                    if is_words and (len(text) >= MIN_PAGE_CHARS or not _has_picture(page)):
                        if size < max_chars:
                            texts.append(text)
                            size += len(text)
                        else:
                            is_cut = True
                    elif len(pictures) < max_pictures:
                        pictures.append(_draw(page))
                    else:
                        is_cut = True
                finally:
                    page.close()
            return Written("\n\n".join(texts), size, is_cut), pictures
        finally:
            document.close()


def _has_picture(page) -> bool:  # noqa: ANN001
    import pypdfium2.raw as raw

    return any(True for _ in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3))


def _page_text(page) -> str:  # noqa: ANN001
    reader = page.get_textpage()
    try:
        lines = [tidy(line) for line in reader.get_text_bounded().splitlines()]
    finally:
        reader.close()
    return "\n".join(line for line in lines if line)


def _draw(page) -> bytes:  # noqa: ANN001
    width, height = page.get_size()
    scale = min(PICTURE_WIDTH / max(width, 1), MAX_PICTURE_SIDE / max(height, 1))
    bitmap = page.render(scale=scale)
    try:
        out = io.BytesIO()
        bitmap.to_pil().convert("RGB").save(out, "JPEG", quality=85)
        return out.getvalue()
    finally:
        bitmap.close()
