"""포스터 이미지를 AI가 글자를 읽을 수 있는 크기의 조각으로 나눈다."""

from __future__ import annotations

import io
import struct
import threading
import zlib
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageOps

TILE_HEIGHT = 1500
OVERLAP = 120
MAX_TILES = 8  # 포스터와, 글이 없는 첨부의 쪽을 함께 보낸다
# 컨테이너가 512MB이고 앱이 230MB쯤 쓴다. 잰 값으로 +140MB까지만 쓴다.
# A4 300dpi가 1,740만이다
MAX_PIXELS = 18_000_000
MAX_WEBP_PIXELS = 6_000_000
MAX_PNG_PIXELS = 120_000_000  # 띠로 나눠 줄이므로 메모리가 아니라 걸리는 시간으로 정했다
MAX_PROGRESSIVE_VALUES = 64_000_000  # 인쇄용 A4 CMYK가 6,200만이고 140MB를 더 쓴다
KEEP_WIDTH = 1200
CARD_WIDTH = 480
CARD_MAX_RATIO = 1.5  # 카드는 위에서부터 4:5만 보인다. A4 포스터(1.41)까지는 자르지 않는다
CARD_BYTES = 45_000
MAX_PNG_BAND_BYTES = 12_000_000
MIN_SIDE = 80
_BROKEN = (
    OSError,
    ValueError,
    SyntaxError,
    MemoryError,
    zlib.error,
    struct.error,
    Image.DecompressionBombError,
)
_ONE_AT_A_TIME = threading.Lock()  # 큰 그림 두 장을 함께 펼치면 메모리가 모자란다


def _can_open(opened: Image.Image) -> bool:
    """메모리 안에서 펼칠 수 있는가. JPEG는 펼치면서 1/2, 1/4, 1/8로 줄이고 읽을 너비는 남긴다."""
    width, height = opened.size
    if opened.format == "WEBP":
        return width * height <= MAX_WEBP_PIXELS
    if opened.format != "JPEG":
        return width * height <= MAX_PIXELS
    values = width * height * len(opened.getbands())  # 인쇄용 CMYK는 한 점에 값이 넷이다
    if opened.info.get("progressive") and values > MAX_PROGRESSIVE_VALUES:
        return False
    step = 1
    while step < 8 and (
        width // (step * 2) >= KEEP_WIDTH or (width // step) * (height // step) > MAX_PIXELS
    ):
        step *= 2
    if step > 1:
        opened.draft("RGB", (width // step, height // step))
    return opened.width * opened.height <= MAX_PIXELS


def _png_file(header: bytes, colors: bytes, rows: bytes) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    head = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + colors
    return head + chunk(b"IDAT", zlib.compress(rows, 0)) + chunk(b"IEND", b"")


def _shrink_big_png(data: bytes) -> Image.Image | None:
    """큰 PNG를 가로 띠로 잘라 정수배로 줄인다. JPEG처럼 줄이면서 펼칠 수 없기 때문이다.

    줄마다 윗줄과의 차이만 적혀 있을 수 있어, 띠 맨 위에 앞 띠의 마지막 줄을 풀어서 붙인다.
    """
    width, height, depth, kind, _, _, interlaced = struct.unpack(">IIBBBBB", data[16:29])
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(kind)
    if depth != 8 or interlaced or channels is None or width * height > MAX_PNG_PIXELS:
        return None
    step = max(1, width // KEEP_WIDTH)
    while (width // step) * (height // step) > MAX_PIXELS:
        step += 1
    line = 1 + width * channels
    if line * step > MAX_PNG_BAND_BYTES:  # 너비가 넓으면 띠 하나가 너비의 제곱으로 커진다
        return None
    band = step * max(1, min(256, MAX_PNG_BAND_BYTES // line) // step)
    small = Image.new("RGB", (-(-width // step), -(-height // step)), "white")
    unpack, colors, rows, above, top = zlib.decompressobj(), b"", bytearray(), b"", 0

    def place(count: int) -> bytes:
        """줄 count개를 줄여 놓고, 풀어낸 마지막 줄을 준다."""
        size = struct.pack(">II", width, count + bool(above)) + data[24:29]
        with Image.open(
            io.BytesIO(_png_file(size, colors, above + bytes(rows[: count * line])))
        ) as raw:
            raw.load()
            piece = raw.crop((0, int(bool(above)), width, raw.height)).convert("RGBA").reduce(step)
            small.paste(piece, (0, top // step), piece)
            return b"\0" + raw.crop((0, raw.height - 1, width, raw.height)).tobytes()

    pos = 8
    while pos + 8 <= len(data) and top < height:
        size, name = struct.unpack(">I4s", data[pos : pos + 8])
        if name in {b"PLTE", b"tRNS"} and size <= 768 and len(colors) < 2048:
            colors += data[pos : pos + 12 + size]
        packed = data[pos + 8 : pos + 8 + size] if name == b"IDAT" else b""
        while name == b"IDAT" and top < height:
            got = unpack.decompress(packed, band * line)
            packed = unpack.unconsumed_tail
            rows += got
            count = min(band, height - top)
            if len(rows) >= count * line:
                above = place(count)
                del rows[: count * line]
                top += count
            elif not got and not packed:
                break
        pos += 12 + size
    return small if top == height else None


def _open_small(data: bytes) -> Image.Image | None:
    """너비 1200 이하의 RGB 그림으로 연다. 펼친 그림의 사본을 만들지 않고, 다 쓰면 바로 놓는다."""
    opened: Image.Image = Image.open(io.BytesIO(data))
    if min(opened.size) < MIN_SIDE:
        return None
    if opened.format == "PNG" and opened.width * opened.height > MAX_PIXELS:
        shrunk = _shrink_big_png(data)
        if shrunk is None:
            return None
        opened = shrunk
    if min(opened.size) < MIN_SIDE or not _can_open(opened):
        return None
    if opened.mode[:1] in {"I", "F"}:  # 16비트는 하얗게 뭉개진다
        return None
    exif = opened.info.get("exif")
    image: Image.Image = opened
    image.load()
    del opened
    if image.mode not in {"RGB", "L"}:
        see_through = "A" in image.getbands() or "transparency" in image.info
        if see_through and image.mode != "RGBA":
            image = image.convert("RGBA")
        elif not see_through:
            image = image.convert("RGB")
    ratio = min(1, KEEP_WIDTH / image.width)
    size = (max(1, round(image.width * ratio)), max(1, round(image.height * ratio)))
    if image.mode == "RGBA":  # 투명한 곳이 검게 바뀌지 않게 띠로 나눠 흰 바탕에 올린다
        for top in range(0, image.height, 256):
            box = (0, top, image.width, min(image.height, top + 256))
            band = image.crop(box)
            white = Image.new("RGBA", band.size, "white")
            white.alpha_composite(band)
            image.paste(white, box)
        planes = [image.getchannel(c).resize(size) for c in "RGB"]
        del image
        image = Image.merge("RGB", planes)
    elif image.size != size:
        image = image.resize(size)
    if image.mode != "RGB":
        image = image.convert("RGB")
    if exif:
        image.info["exif"] = exif
        ImageOps.exif_transpose(image, in_place=True)
    return image


def fit_image(data: bytes, max_bytes: int) -> bytes | None:
    """보관하기에 큰 그림을 휴대폰에서 읽을 만한 크기의 JPEG로 줄인다. 줄이지 못하면 None."""
    if len(data) <= max_bytes:
        return data
    try:
        with _ONE_AT_A_TIME:
            image = _open_small(data)
            if image is None:
                return None
            for quality in (85, 70, 55):
                out = io.BytesIO()
                image.save(out, "JPEG", quality=quality)
                if out.tell() <= max_bytes:
                    return out.getvalue()
    except _BROKEN:
        return None
    return None


def card_image(data: bytes) -> bytes | None:
    """카드에 쓸 폭 480 WebP. 카드에서 잘려 보이지 않는 아래쪽은 빼고 45KB 안으로 줄인다."""
    try:
        with _ONE_AT_A_TIME:
            image = _open_small(data)
            if image is None:
                return None
            seen = round(image.width * CARD_MAX_RATIO)
            if image.height > seen:
                image = image.crop((0, 0, image.width, seen))
            if image.width > CARD_WIDTH:
                height = max(1, round(image.height * CARD_WIDTH / image.width))
                image = image.resize((CARD_WIDTH, height))
            for quality in (68, 50, 35):
                out = io.BytesIO()
                image.save(out, "WEBP", quality=quality, method=6)
                if out.tell() <= CARD_BYTES:
                    break
            return out.getvalue()
    except _BROKEN:
        return None


def split_poster(data: bytes, limit: int = MAX_TILES) -> list[bytes]:
    """긴 안내문은 통째로 보내면 줄어들어 글자가 뭉개진다. 위에서부터 겹치게 잘라 JPEG로 준다."""
    if limit <= 0:
        return []
    try:
        with _ONE_AT_A_TIME:
            image = _open_small(data)
            if image is None:
                return []
            tiles: list[bytes] = []
            top = 0
            while top < image.height and len(tiles) < limit:
                bottom = min(image.height, top + TILE_HEIGHT)
                out = io.BytesIO()
                image.crop((0, top, image.width, bottom)).save(out, "JPEG", quality=85)
                tiles.append(out.getvalue())
                if bottom == image.height:
                    break
                top = bottom - OVERLAP
            return tiles
    except _BROKEN:
        return []


def picture_size(data: bytes) -> tuple[int, int] | None:
    """펼치지 않고 머리말에서 크기만 읽는다."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            return opened.size
    except _BROKEN:
        return None


@dataclass(frozen=True, slots=True)
class PictureLook:
    """그림의 생김새. 포스터와 흰 문서를 가르는 데 쓴다."""

    ratio: float  # 높이 / 너비
    white: float  # 흰 바탕이 차지하는 비율
    colorful: float  # 색이 있는 곳의 비율
    is_drawn: bool  # 사진이 아니라 그려서 만든 것


def _is_drawn(image: Image.Image) -> bool:
    """그린 그림은 옆 점과 똑같은 곳이 많고 글자 가장자리가 또렷하다. 사진은 어디나 조금씩 다르다.

    기준값은 2026년 12월 공지에 실제로 올라온 그림들을 재서 정했다.
    """
    gray = image.convert("L").resize((600, max(1, round(600 * image.height / image.width))))
    steps = ImageChops.difference(
        gray.crop((1, 0, 600, gray.height)), gray.crop((0, 0, 599, gray.height))
    ).histogram()
    return steps[0] >= 0.38 * sum(steps) or sum(steps[60:]) >= 0.045 * sum(steps)


def picture_look(data: bytes) -> PictureLook | None:
    try:
        with _ONE_AT_A_TIME:
            image = _open_small(data)
    except _BROKEN:
        return None
    if image is None:
        return None
    ratio = image.height / image.width
    drawn = _is_drawn(image)
    image = image.resize((48, 64), Image.Resampling.BOX)
    raw = image.tobytes()
    white = colorful = 0
    for red, green, blue in zip(raw[::3], raw[1::3], raw[2::3], strict=True):
        spread = max(red, green, blue) - min(red, green, blue)
        white += min(red, green, blue) > 235
        colorful += spread >= 30
    total = image.width * image.height
    return PictureLook(ratio, white / total, colorful / total, drawn)
