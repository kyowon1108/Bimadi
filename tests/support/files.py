"""시험에 쓸 첨부파일을 만든다. 학교에서 받은 진짜 파일은 저장소에 두지 않는다."""

from __future__ import annotations

import io
import struct
import zipfile
import zlib

PARA_HEADER, PARA_TEXT, CTRL_HEADER, LIST_HEADER, TABLE = 66, 67, 71, 72, 77


def packed(files: dict[str, str | bytes]) -> bytes:
    """`{이름: 내용}`을 묶은 것. hwpx, docx, xlsx도 이런 묶음이다."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    return out.getvalue()


def _record(tag: int, level: int, body: bytes = b"") -> bytes:
    return struct.pack("<I", tag | level << 10 | len(body) << 20) + body


def _para(level: int, text: str) -> bytes:
    return _record(PARA_HEADER, level) + _record(
        PARA_TEXT, level + 1, f"{text}\r".encode("utf-16-le")
    )


def hwp(parts: list[tuple[str, object]], flags: int = 1) -> bytes:
    """한글 5.x. `("p", 글)`은 문단, `("t", [[칸, ...], ...])`는 표,
    `("cut", 글)`은 중간에서 끊긴 문단이다."""
    section = b""
    for kind, value in parts:
        if kind == "p":
            section += _para(0, str(value))
            continue
        if kind == "cut":  # 적힌 길이보다 짧게 끝난다
            section += _para(0, str(value))[:-12]
            break
        rows: list[list[str]] = value  # type: ignore[assignment]
        section += _record(PARA_HEADER, 0) + _record(CTRL_HEADER, 1, b" lbt" + b"\0" * 4)
        section += _record(TABLE, 2, struct.pack("<IHH", 0, len(rows), len(rows[0])))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                section += _record(
                    LIST_HEADER, 2, struct.pack("<HHI4H", 1, 0, 0, c, r, 1, 1)
                ) + _para(2, text)
    return _ole(section, flags)


def _ole(uncompressed_payload: bytes, flags: int) -> bytes:
    """512바이트 섹터 기반 최소 OLE2 컨테이너 안에 압축된 HWP 5.x 스트림을 넣어 생성한다."""
    raw_deflate = zlib.compress(uncompressed_payload)[2:-4]
    if len(raw_deflate) < 4096:
        raw_deflate = raw_deflate + b"\x00" * (4096 - len(raw_deflate))
    file_header = bytearray(4096)
    file_header[:17] = b"HWP Document File"
    file_header[36] = flags

    sector_size = 512

    def pad_sectors(blob: bytes) -> tuple[bytes, int]:
        cnt = max(1, (len(blob) + sector_size - 1) // sector_size)
        return blob + b"\x00" * (cnt * sector_size - len(blob)), cnt

    fh_padded, fh_sectors = pad_sectors(bytes(file_header))
    sec_padded, sec_sectors = pad_sectors(raw_deflate)

    # Sector layout:
    # 0: FAT, 1: Directory, 2..(2+fh_sectors-1): FileHeader, next..: Section0
    fh_start = 2
    sec_start = fh_start + fh_sectors
    total_sectors = sec_start + sec_sectors
    fat_sectors = max(1, (total_sectors * 4 + sector_size - 1) // sector_size)
    if fat_sectors > 1:
        shift = fat_sectors - 1
        fh_start += shift
        sec_start += shift
        total_sectors += shift

    end_of_chain = 0xFFFFFFFE
    fat_Sect = 0xFFFFFFFD
    free_sect = 0xFFFFFFFF
    fat_entries = [free_sect] * (fat_sectors * (sector_size // 4))
    for i in range(fat_sectors):
        fat_entries[i] = fat_Sect
    fat_entries[fat_sectors] = end_of_chain  # Directory sector

    for i in range(fh_sectors):
        cur = fh_start + i
        fat_entries[cur] = (cur + 1) if i + 1 < fh_sectors else end_of_chain
    for i in range(sec_sectors):
        cur = sec_start + i
        fat_entries[cur] = (cur + 1) if i + 1 < sec_sectors else end_of_chain

    fat_bytes = struct.pack(f"<{len(fat_entries)}I", *fat_entries)

    def dir_entry(
        name: str,
        obj_type: int,
        child: int = 0xFFFFFFFF,
        left: int = 0xFFFFFFFF,
        right: int = 0xFFFFFFFF,
        start_sec: int = 0xFFFFFFFE,
        size: int = 0,
    ) -> bytes:
        entry = bytearray(128)
        if name:
            encoded = (name + "\x00").encode("utf-16-le")
            entry[: len(encoded)] = encoded
            struct.pack_into("<H", entry, 64, len(encoded))
        entry[66] = obj_type  # 5=root, 1=storage, 2=stream
        entry[67] = 1  # black
        struct.pack_into("<III", entry, 68, left, right, child)
        struct.pack_into("<II", entry, 116, start_sec, size)
        return bytes(entry)

    # 0: Root Entry (child=1 BodyText), 1: BodyText storage (right=2 FileHeader, child=3 Section0)
    # 2: FileHeader stream, 3: Section0 stream
    dir_bytes = (
        dir_entry("Root Entry", 5, child=1, start_sec=0xFFFFFFFE, size=0)
        + dir_entry("BodyText", 1, right=2, child=3)
        + dir_entry("FileHeader", 2, start_sec=fh_start, size=len(file_header))
        + dir_entry("Section0", 2, start_sec=sec_start, size=len(raw_deflate))
    )

    header = bytearray(512)
    header[:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HH", header, 24, 0x003E, 0x0003)
    struct.pack_into("<H", header, 28, 0xFFFE)
    struct.pack_into("<H", header, 30, 9)  # 512-byte sectors
    struct.pack_into("<H", header, 32, 6)  # 64-byte mini sectors
    struct.pack_into("<I", header, 44, fat_sectors)
    struct.pack_into("<I", header, 48, fat_sectors)  # dir start sector
    struct.pack_into("<I", header, 56, 0x1000)  # standard 4096-byte mini stream cutoff
    struct.pack_into("<III", header, 60, 0xFFFFFFFE, 0, 0xFFFFFFFE)
    for idx in range(109):
        val = idx if idx < fat_sectors else 0xFFFFFFFF
        struct.pack_into("<I", header, 76 + idx * 4, val)

    return bytes(header) + fat_bytes + dir_bytes + fh_padded + sec_padded


def make_pdf(page_texts: list[str]) -> bytes:
    objects: list[bytes] = []
    page_count = len(page_texts)
    kids_refs = " ".join(f"{4 + idx * 2} 0 R" for idx in range(page_count))
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_refs}] /Count {page_count} >>\nendobj\n".encode(
            "ascii"
        )
    )
    objects.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    for idx, text in enumerate(page_texts):
        page_obj_num = 4 + idx * 2
        content_obj_num = page_obj_num + 1
        stream_data = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
        objects.append(
            (
                f"{page_obj_num} 0 obj\n"
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                "/Resources << /Font << /F1 3 0 R >> >> "
                f"/Contents {content_obj_num} 0 R >>\nendobj\n"
            ).encode("ascii")
        )
        objects.append(
            f"{content_obj_num} 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream\nendobj\n"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n").encode(
            "ascii"
        )
    )
    return bytes(out)
