"""첨부 읽기. 무슨 파일이든 문단과 표가 되고, 못 읽은 것은 못 읽었다고 말한다."""

from __future__ import annotations

import io
import struct
import zipfile
from dataclasses import replace

import pytest
from PIL import Image

from app.adapters.documents import DocumentReader, ReadState
from app.adapters.documents.flow import Flow
from app.adapters.documents.hwp5 import para_text
from app.adapters.documents.pdf import is_garbled
from app.domain.attachment_order import link_of
from app.domain.notice import AttachmentDeliveryMode, NoticeAttachment
from app.services._sync_support import StreamFetchResult
from app.services.attachment_desk import MAX_FILES, SKIPPED, UNREAD_NOTE, AttachmentDesk
from tests.support.files import hwp, make_pdf, packed

READER = DocumentReader()


def _read(data: bytes, name: str = "안내", state: ReadState = ReadState.READ) -> str:
    found = READER.read(name, data)
    assert found.state is state, found
    return found.text


# ── 표 ──────────────────────────────────────────────────────────────────────


def test_a_merged_cell_is_repeated_on_every_row_it_covers() -> None:
    flow = Flow()
    flow.open_table()
    for row, col, rows, text in ((0, 0, 2, "공과대학"), (0, 1, 1, "3학년"), (1, 1, 1, "4학년")):
        flow.open_cell(row, col, rows)
        flow.say(text)
    flow.close_table()
    assert flow.written().text == "공과대학 | 3학년\n공과대학 | 4학년"


def test_a_frame_of_one_cell_is_just_text_and_a_table_inside_stays_whole() -> None:
    flow = Flow()
    flow.open_table()
    flow.open_cell(0, 0)
    flow.say("제출 서류")
    flow.end_line()
    flow.open_table()
    for row, col, text in ((0, 0, "신청서"), (0, 1, "1부")):
        flow.open_cell(row, col)
        flow.say(text)
    flow.close_table()
    flow.close_table()
    assert flow.written().text == "제출 서류\n신청서 | 1부"


# ── 한글 ────────────────────────────────────────────────────────────────────


def test_hangul_layout_codes_do_not_leak_into_the_text() -> None:
    section = "\x02" + "捤獥\0\0\0\0" + "\x02"  # 구역 정보. 전에는 `捤獥`라는 글자가 남았다
    table = "\x0b" + "氠瑢\0\0\0\0" + "\x0b"
    tab = "\x09" + "\0" * 6 + "\x09"
    raw = f"{section}접수{tab}1.7.{table}까지\r".encode("utf-16-le")
    assert para_text(raw).strip() == "접수 1.7.까지"


def test_hangul_tables_keep_rows_and_columns() -> None:
    data = hwp(
        [("p", "지원 내용"), ("t", [["구분", "금액"], ["3학년", "200만원"], ["4학년", "250만원"]])]
    )
    assert _read(data) == "지원 내용\n\n구분 | 금액\n3학년 | 200만원\n4학년 | 250만원"


def test_a_locked_hangul_file_says_it_is_locked() -> None:
    assert READER.read("공고.hwp", hwp([("p", "본문")], flags=0b11)).state is ReadState.LOCKED
    assert READER.read("공고.hwp", hwp([("p", "본문")], flags=0b101)).state is ReadState.LOCKED


def test_the_kind_comes_from_the_content_not_the_name() -> None:
    assert _read(hwp([("p", "실제로는 옛 한글 파일")]), "공고문.hwpx") == "실제로는 옛 한글 파일"


# ── XML 문서 ────────────────────────────────────────────────────────────────


def test_hwpx_places_cells_by_their_address() -> None:
    def cell(row: int, col: int, text: str, rows: int = 1) -> str:
        return (
            f"<hp:tc><hp:subList><hp:p><hp:run><hp:t>{text}</hp:t></hp:run></hp:p></hp:subList>"
            f'<hp:cellAddr colAddr="{col}" rowAddr="{row}"/>'
            f'<hp:cellSpan colSpan="1" rowSpan="{rows}"/></hp:tc>'
        )

    body = (
        "<hs:sec><hp:p><hp:run><hp:t>모집</hp:t></hp:run></hp:p><hp:p><hp:run><hp:tbl>"
        f"<hp:tr>{cell(0, 0, '장학금', 2)}{cell(0, 1, '재학생')}</hp:tr>"
        f"<hp:tr>{cell(1, 1, '복학생')}</hp:tr>"
        "</hp:tbl></hp:run></hp:p><hp:header><hp:t>머리말</hp:t></hp:header></hs:sec>"
    )
    assert (
        _read(packed({"Contents/section0.xml": body})) == "모집\n\n장학금 | 재학생\n장학금 | 복학생"
    )


def test_word_tables_follow_vertical_merges() -> None:
    def cell(text: str, extra: str = "") -> str:
        return f"<w:tc><w:tcPr>{extra}</w:tcPr><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc>"

    first, below = '<w:vMerge w:val="restart"/>', "<w:vMerge/>"
    body = (
        f"<w:document><w:body><w:tbl><w:tr>{cell('서류', first)}{cell('신청서')}</w:tr>"
        f"<w:tr>{cell('', below)}{cell('성적표')}</w:tr></w:tbl></w:body></w:document>"
    )
    assert _read(packed({"word/document.xml": body})) == "서류 | 신청서\n서류 | 성적표"


def test_a_sheet_keeps_numbers_dates_and_empty_columns() -> None:
    files = {
        "xl/workbook.xml": "<workbook/>",
        "xl/sharedStrings.xml": (
            "<sst><si><t>학과</t></si><si><t>마감</t></si><si><t>인원</t></si></sst>"
        ),
        "xl/styles.xml": (
            '<styleSheet><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>'
        ),
        "xl/worksheets/sheet1.xml": (
            '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c>'
            '<c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
            '<row r="2"><c r="B2" s="1"><v>46394</v></c>'
            '<c r="C2"><v>12</v></c></row></sheetData></worksheet>'
        ),
    }
    assert _read(packed(files)) == "[시트 1]\n학과 | 마감 | 인원\n | 2027-01-07 | 12"


# ── PDF와 묶음 ──────────────────────────────────────────────────────────────


def test_a_scanned_page_becomes_a_picture() -> None:
    page = io.BytesIO()
    Image.new("RGB", (620, 877), "white").save(page, "PDF")
    found = READER.read("공고문.pdf", page.getvalue())
    assert found.state is ReadState.PICTURES and found.text == ""
    with Image.open(io.BytesIO(found.pictures[0])) as drawn:
        assert drawn.format == "JPEG" and drawn.width == 1200


def test_a_pdf_is_read_up_to_thirty_pages() -> None:
    text = _read(make_pdf([f"PAGE_{n}_DEADLINE" for n in range(1, 35)]), state=ReadState.PARTLY)
    assert "PAGE_30_DEADLINE" in text and "PAGE_31_DEADLINE" not in text


def test_letters_without_meaning_are_not_taken_for_text() -> None:
    assert is_garbled("\ue001\ue002\ue003 가") and is_garbled("")
    assert not is_garbled("2027학년도 1학기 신청 안내 (~1/7)")


def test_a_bundle_is_opened_and_each_file_is_named() -> None:
    inner = packed({"word/document.xml": "<w:p><w:t>신청은 1월 7일까지</w:t></w:p>"})
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("모집요강.docx", inner)
        archive.writestr("묶음 속 묶음.zip", packed({"a.txt": "안 읽는다"}))
    # 안의 묶음은 열지 않았으니 다 읽었다고 하지 않는다
    seen = _read(out.getvalue(), state=ReadState.PARTLY)
    assert seen == "[묶음 안의 파일: 모집요강.docx]\n신청은 1월 7일까지"


@pytest.mark.parametrize(
    ("data", "state"),
    [
        (b"", ReadState.EMPTY),
        (b"%PDF-1.7 broken", ReadState.BROKEN),
        (b"<html>\xeb\xa1\x9c\xea\xb7\xb8\xec\x9d\xb8</html>", ReadState.UNSUPPORTED),
        (struct.pack("<8B", *bytes.fromhex("d0cf11e0a1b11ae1")) + b"\0" * 600, ReadState.BROKEN),
    ],
)
def test_what_could_not_be_read_is_never_called_read(data: bytes, state: ReadState) -> None:
    found = READER.read("공고.hwp", data)
    assert found.state is state and not found.state.is_seen and not found.text


def test_a_document_that_unfolds_too_big_is_refused() -> None:
    huge = "<w:t>" + "A" * (11 * 1024 * 1024) + "</w:t>"
    assert READER.read("폭탄.docx", packed({"word/document.xml": huge})).state is ReadState.BROKEN
    laughs = '<!DOCTYPE a [<!ENTITY b "ha">]><w:p><w:t>&b;</w:t></w:p>'
    assert READER.read("폭탄.docx", packed({"word/document.xml": laughs})).state is ReadState.BROKEN


def _sheet(cells: str, shared: str) -> bytes:
    return packed(
        {
            "xl/workbook.xml": "<workbook/>",
            "xl/sharedStrings.xml": f"<sst><si><t>{shared}</t></si></sst>",
            "xl/worksheets/sheet1.xml": f"<worksheet><sheetData>{cells}</sheetData></worksheet>",
        }
    )


def test_a_small_file_cannot_grow_into_a_huge_text() -> None:
    # 긴 글 하나를 2만 칸이 가리킨다. 다 이으면 4천만 자다
    row = "".join(f'<c r="{c}{{n}}" t="s"><v>0</v></c>' for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 2)
    cells = "".join(f'<row r="{n}">{row.format(n=n)}</row>' for n in range(1, 401))
    assert READER.read("명단.xlsx", _sheet(cells, "가" * 2000)).state is ReadState.PARTLY
    # 칸마다 200행을 차지한다고 적었다
    cell = '<hp:tc><hp:p><hp:t>가</hp:t></hp:p><hp:cellAddr colAddr="{n}" rowAddr="0"/>'
    cell += '<hp:cellSpan colSpan="1" rowSpan="60000"/></hp:tc>'
    wide = "".join(cell.format(n=n) for n in range(30_000))
    body = f"<s><hp:tbl><hp:tr>{wide}</hp:tr></hp:tbl></s>"
    found = READER.read("표.hwpx", packed({"Contents/section0.xml": body}))
    assert found.state is ReadState.PARTLY and len(found.text) <= 20_000


def test_tables_inside_tables_have_an_end() -> None:
    deep = "<hp:tbl><hp:tr><hp:tc>" * 500 + "</hp:tc></hp:tr></hp:tbl>" * 500
    found = READER.read("표.hwpx", packed({"Contents/section0.xml": f"<s>{deep}</s>"}))
    assert found.state is ReadState.BROKEN


def test_a_far_or_long_cell_is_not_lost_in_silence() -> None:
    far = '<row r="1"><c r="BI1" t="s"><v>0</v></c></row>'
    assert _read(_sheet(far, "마감 1월 7일")) == "[시트 1]\n마감 1월 7일"
    long = '<row r="1"><c r="A1" t="s"><v>0</v></c></row>'
    assert READER.read("a.xlsx", _sheet(long, "가" * 2000 + "마감")).state is ReadState.PARTLY


def test_an_odd_cell_address_is_ignored() -> None:
    cells = f'<row r="1"><c r="{"A" * 50_000}1" t="s"><v>0</v></c></row>'
    assert _read(_sheet(cells, "마감 1월 7일")) == "[시트 1]\n마감 1월 7일"


def test_a_torn_hangul_file_is_not_called_whole() -> None:
    whole = hwp([("p", "신청은 1월 7일까지입니다"), ("p", "서류는 신청서 1부")])
    assert "서류는" in _read(whole)
    torn = hwp([("p", "신청은 1월 7일까지입니다"), ("cut", "서류는 신청서 1부")])
    assert _read(torn, state=ReadState.PARTLY) == "신청은 1월 7일까지입니다"


def test_page_numbers_of_ours_do_not_count_as_words() -> None:
    photo = io.BytesIO()
    Image.new("RGB", (300, 200), "white").save(photo, "PNG")
    slides: dict[str, str | bytes] = {
        f"ppt/slides/slide{n}.xml": "<p:sld><a:p><a:t></a:t></a:p></p:sld>" for n in range(1, 8)
    }
    files = {"ppt/presentation.xml": "<p/>", "ppt/media/image1.png": photo.getvalue(), **slides}
    found = READER.read("발표.pptx", packed(files))
    assert found.state is ReadState.PICTURES and len(found.pictures) == 1
    more = {f"ppt/media/image{n}.png": photo.getvalue() for n in range(1, 6)}
    found = READER.read("발표.pptx", packed({**files, **more}))
    assert found.state is ReadState.PARTLY and len(found.pictures) == 4  # 다섯째는 보지 못했다


def test_a_picture_must_really_open() -> None:
    assert READER.read("안내.pdf", b"GIF8").state is ReadState.EMPTY
    photo = io.BytesIO()
    Image.effect_noise((300, 200), 50).save(photo, "PNG")
    assert READER.read("안내.png", photo.getvalue()).state is ReadState.PICTURES
    assert READER.read("안내.png", photo.getvalue()[:41]).state is ReadState.EMPTY


def test_a_bundle_of_plain_text_is_read() -> None:
    assert "신청은 1월 7일까지" in _read(packed({"안내.txt": "신청은 1월 7일까지"}))


def test_a_bundle_is_not_mistaken_for_the_pdf_inside() -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("요강.pdf", make_pdf(["DEADLINE_IS_JANUARY_SEVENTH"]))
        archive.writestr("안내.txt", "신청은 1월 7일까지")
    text = _read(out.getvalue())
    assert "DEADLINE_IS_JANUARY_SEVENTH" in text and "신청은 1월 7일까지" in text


def test_a_long_file_is_cut_at_a_line_and_says_so() -> None:
    lines = "".join(f"<w:p><w:t>{n}번째 줄</w:t></w:p>" for n in range(4000))
    found = DocumentReader(max_chars=1000).read(
        "a.docx", packed({"word/document.xml": f"<d>{lines}</d>"})
    )
    assert found.is_cut and found.text.endswith("번째 줄") and len(found.text) <= 1000


# ── 받아서 읽기 ─────────────────────────────────────────────────────────────


def _file(name: str, host: str = "www.kw.ac.kr", **more: object) -> NoticeAttachment:
    ext = name.rsplit(".", 1)[-1]
    page = f"https://{host}/notice?id=1"
    return NoticeAttachment(name, name, ext, f"https://{host}/{name}", page, **more)  # type: ignore[arg-type]


class _Guard:
    def validate(self, url: str, *, asset: bool = False) -> str:
        return url


def _desk(answers: dict[str, bytes], asked: list[tuple[str, str]]) -> AttachmentDesk:
    def fetch(url: str, page: str) -> StreamFetchResult:
        asked.append((url.rsplit("/", 1)[-1], page))
        return StreamFetchResult(status="ok", content=answers[url.rsplit("/", 1)[-1]], reason="ok")

    return AttachmentDesk(READER, _Guard(), fetch)  # type: ignore[arg-type]


def test_an_empty_file_that_came_as_a_success_is_asked_for_again() -> None:
    asked: list[tuple[str, str]] = []
    files = [_file("요강.hwp"), _file("안내.txt")]
    found = _desk({"요강.hwp": b"", "안내.txt": "신청 안내".encode()}, asked).read(files)
    assert not found.is_complete and not found.saw_all(files)
    assert found.states == {"요강.hwp": "empty", "안내.txt": "read"}
    assert [f.read_state for f in found.marked(files)] == ["empty", "read"]
    assert all(
        page == "https://www.kw.ac.kr/notice?id=1" for _, page in asked
    )  # 걸린 쪽을 함께 말한다


def test_files_over_the_share_are_marked_as_not_opened() -> None:
    files = [_file(f"{n}번.txt") for n in range(MAX_FILES + 2)] + [
        _file("명단.txt", is_roster_excluded=True)
    ]
    found = _desk({f.filename: b"text" for f in files}, []).read(files)
    assert list(found.states.values()).count(SKIPPED) == 2 and "명단.txt" not in found.states
    assert not found.saw_all(files)


def test_the_reader_is_told_which_files_we_could_not_open() -> None:
    files = [
        _file("요강.txt"),
        _file("세부 안내.hwp"),
        *(_file(f"{n}.txt") for n in range(MAX_FILES)),
    ]
    answers = {f.filename: b"text" for f in files} | {
        "세부 안내.hwp": hwp([("p", "글")], flags=0b11)
    }
    told = dict(_desk(answers, []).read(files).told(files))
    assert told["요강.txt"] == "text" and told["세부 안내.hwp"] == UNREAD_NOTE
    looks = [f.to_dict("n")["needs_look"] for f in _desk(answers, []).read(files).marked(files)]
    assert looks == [False, True, False, False, False]  # 잠긴 것만 직접 열어 보라고 한다
    assert list(told.values()).count(UNREAD_NOTE) == 3  # 잠긴 것 하나와 몫을 넘은 둘


def test_a_file_of_a_kind_we_cannot_read_asks_to_be_opened() -> None:
    names = ("신청서.doc", "명단.XLS", "달력.ics", "포스터.jpg", "안내.hwpx", "요강.PDF")
    files = tuple(_file(name) for name in names)
    looks = [f.to_dict("n")["needs_look"] for f in files]
    assert looks == [True, True, True, False, False, False]  # 그림은 공지의 그림과 함께 읽는다
    # 명단은 일부러 열지 않는다. 형식 때문이 아니다
    assert not _file("합격자 간담회.png", is_roster_excluded=True).to_dict("n")["needs_look"]
    # 읽을 수 있지만 몫을 넘어 열지 않은 것은 그대로다
    many = [_file(f"{n}번.txt") for n in range(MAX_FILES + 1)]
    marked = _desk({f.filename: b"text" for f in many}, []).read(many).marked(many)
    assert marked[-1].read_state == SKIPPED
    assert not any(f.to_dict("n")["needs_look"] for f in marked)


def test_two_files_of_the_same_name_are_kept_apart() -> None:
    one, other = _file("안내.txt"), replace(_file("안내.txt"), id="b", source_url="https://x/b.txt")
    desk = _desk({"안내.txt": "첫 파일".encode(), "b.txt": b"<html>"}, [])
    found = desk.read([one, other])
    assert [f.extracted_preview for f in found.marked([one, other])][0] == "첫 파일"
    assert found.marked([one, other])[1].extracted_preview != "첫 파일"


def test_a_site_that_gives_empty_files_opens_the_notice_instead() -> None:
    assert link_of(_file("a.pdf")) == "https://www.kw.ac.kr/a.pdf"
    assert link_of(_file("a.pdf", "electric.kw.ac.kr")) == "https://electric.kw.ac.kr/notice?id=1"
    kept = _file("a.pdf", delivery_mode=AttachmentDeliveryMode.SOURCE_PAGE_SESSION)
    assert link_of(kept) == kept.page_url
