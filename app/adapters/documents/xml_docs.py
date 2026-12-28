"""XML을 묶은 문서(hwpx, docx, pptx, xlsx). 흘려 읽어 큰 문서도 메모리를 많이 쓰지 않는다."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Callable
from datetime import datetime, timedelta
from xml.parsers import expat

from app.adapters.documents.errors import UnreadableAssetError
from app.adapters.documents.flow import MAX_CHARS, REPEAT_LIMIT, Flow, Written

_CHUNK = 65536


class Package:
    """압축을 푼 크기를 모두 합쳐 상한 안에서만 읽는다."""

    def __init__(self, data: bytes, max_unpacked: int) -> None:
        try:
            self._zip = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as error:
            raise UnreadableAssetError("압축이 깨진 문서입니다.") from error
        self._left = max_unpacked

    def names(self, pattern: str) -> list[str]:
        """이름 속의 번호 차례다. `slide10`이 `slide2`보다 뒤에 온다."""
        found = [n for n in self._zip.namelist() if re.fullmatch(pattern, n)]
        return sorted(found, key=lambda n: [int(x) for x in re.findall(r"\d+", n)] or [0])

    def parse(self, name: str, reader: _XmlReader) -> None:
        parser = expat.ParserCreate()
        parser.StartElementHandler = lambda tag, attrs: reader.start(
            tag.rsplit(":", 1)[-1], {k.rsplit(":", 1)[-1]: v for k, v in attrs.items()}
        )
        parser.EndElementHandler = lambda tag: reader.end(tag.rsplit(":", 1)[-1])
        parser.CharacterDataHandler = reader.chars
        parser.EntityDeclHandler = _refuse  # 스스로 불어나는 문서를 막는다
        with self._zip.open(name) as stream:
            while chunk := stream.read(_CHUNK):
                self._left -= len(chunk)
                if self._left < 0:
                    raise UnreadableAssetError("압축 해제 크기 상한(10MB)을 초과했습니다.")
                parser.Parse(chunk, False)
        parser.Parse(b"", True)

    def pictures(self, pattern: str, limit: int) -> list[bytes]:
        infos = [i for i in self._zip.infolist() if re.fullmatch(pattern, i.filename)]
        infos = [i for i in infos if i.file_size <= limit]
        infos.sort(key=lambda i: i.file_size, reverse=True)
        found: list[bytes] = []
        for info in infos[:5]:  # 쓰는 것보다 하나 더 꺼내, 남은 그림이 있는지 안다
            if info.file_size <= limit:
                limit -= info.file_size
                found.append(self._zip.read(info))
        return found


def _refuse(*_: object) -> None:
    raise UnreadableAssetError("외부 정의가 든 XML은 읽지 않습니다.")


class _XmlReader:
    def start(self, tag: str, attrs: dict[str, str]) -> None: ...
    def end(self, tag: str) -> None: ...
    def chars(self, text: str) -> None: ...


class _Words(_XmlReader):
    """글과 표가 든 문서의 공통. 문서마다 다른 것은 태그의 이름뿐이다."""

    text_tag = "t"
    para_tag = "p"
    table_tag = "tbl"
    row_tag = "tr"
    cell_tag = "tc"
    breaks: frozenset[str] = frozenset()
    blanks: frozenset[str] = frozenset()
    hidden: frozenset[str] = frozenset()

    def __init__(self, flow: Flow) -> None:
        self.flow = flow
        self._in_text = 0
        self._skip = 0
        self._at: list[list[int]] = []  # 표마다 [행, 다음 칸]

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        if self._skip or tag in self.hidden:
            self._skip += 1
        elif tag == self.text_tag:
            self._in_text += 1
        elif tag in self.breaks:
            self.flow.end_line()
        elif tag in self.blanks:
            self.flow.say(" ")
        elif tag == self.table_tag:
            self.flow.open_table()
            self._at.append([-1, 0])
        elif tag == self.row_tag and self._at:
            self._at[-1] = [self._at[-1][0] + 1, 0]
        elif tag == self.cell_tag and self._at:
            row, col = self._at[-1]
            self.flow.open_cell(row, col)
            self._at[-1][1] = col + 1
        else:
            self.more(tag, attrs)

    def more(self, tag: str, attrs: dict[str, str]) -> None:
        """문서마다 다른 것."""

    def end(self, tag: str) -> None:
        if self._skip:
            self._skip -= 1
        elif tag == self.text_tag:
            self._in_text = max(0, self._in_text - 1)
        elif tag == self.para_tag:
            self.flow.end_line()
        elif tag == self.cell_tag and self._at:
            self.flow.close_cell()
        elif tag == self.table_tag and self._at:
            self.flow.close_table()
            self._at.pop()

    def chars(self, text: str) -> None:
        if self._in_text and not self._skip:
            self.flow.say(text.replace("\n", " "))


MAX_PARTS = 60  # 쪽이나 구역


def _number(attrs: dict[str, str], name: str, default: int) -> int:
    value = attrs.get(name, "")
    return int(value) if value.isdigit() else default


class _Hwpx(_Words):
    breaks = frozenset({"lineBreak"})
    blanks = frozenset({"tab", "fwSpace", "nbSpace"})
    hidden = frozenset({"header", "footer", "script", "hiddenComment"})

    def more(self, tag: str, attrs: dict[str, str]) -> None:
        cell = self.flow.cell
        if cell is None:
            return
        if tag == "cellAddr":
            cell.row, cell.col = (
                _number(attrs, "rowAddr", cell.row),
                _number(attrs, "colAddr", cell.col),
            )
        elif tag == "cellSpan":
            cell.rows, cell.cols = _number(attrs, "rowSpan", 1), _number(attrs, "colSpan", 1)


class _Docx(_Words):
    breaks = frozenset({"br", "cr"})
    blanks = frozenset({"tab"})
    hidden = frozenset({"Fallback", "instrText"})

    def more(self, tag: str, attrs: dict[str, str]) -> None:
        cell = self.flow.cell
        if cell is None:
            return
        if tag == "gridSpan" and self._at:
            cell.cols = _number(attrs, "val", 1)
            self._at[-1][1] = cell.col + cell.cols
        elif tag == "vMerge":
            cell.is_continued = attrs.get("val", "continue") == "continue"


class _Pptx(_Words):
    breaks = frozenset({"br"})

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        super().start(tag, attrs)
        cell = self.flow.cell
        if tag == self.cell_tag and cell is not None:
            cell.rows, cell.cols = _number(attrs, "rowSpan", 1), _number(attrs, "gridSpan", 1)
            cell.is_continued = attrs.get("vMerge") == "1"


def _read_words(
    package: Package, names: list[str], make: Callable[[Flow], _Words], label: str = ""
) -> Written:
    flow = Flow()
    for number, name in enumerate(names, start=1):
        if label:
            flow.label(f"[{label} {number}]")
        if number > MAX_PARTS:
            flow.is_cut = True
            break
        package.parse(name, make(flow))
    return flow.written()


def read_hwpx(package: Package) -> Written:
    return _read_words(package, package.names(r"Contents/section\d+\.xml"), _Hwpx)


def read_docx(package: Package) -> Written:
    return _read_words(package, ["word/document.xml"], _Docx)


def read_pptx(package: Package) -> Written:
    return _read_words(package, package.names(r"ppt/slides/slide\d+\.xml"), _Pptx, "쪽")


# ── 엑셀 ──────────────────────────────────────────────────────────────────

MAX_SHEETS, MAX_ROWS, MAX_COLS = 8, 400, 60
CELL_CHARS = 2000
_DATE_IDS = frozenset(
    {14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47, *range(27, 37), *range(50, 59)}
)
_DATE_CODE = re.compile(r"[ymdhs]|[년월일시분]", re.IGNORECASE)
_EPOCH = datetime(1899, 12, 30)


class _Shared(_XmlReader):
    """글은 한곳에 모여 있고 칸에는 번호만 있다."""

    def __init__(self) -> None:
        self.texts: list[str] = []
        self._now: list[str] = []
        self._in_text = False
        self._ruby = 0

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        if tag == "rPh":
            self._ruby += 1
        self._in_text = tag == "t" and not self._ruby

    def end(self, tag: str) -> None:
        self._in_text = False
        if tag == "rPh":
            self._ruby -= 1
        elif tag == "si":
            self.texts.append(" ".join("".join(self._now).split()))
            self._now.clear()

    def chars(self, text: str) -> None:
        if self._in_text:
            self._now.append(text)


class _Styles(_XmlReader):
    """날짜도 숫자로 적혀 있다. 칸의 모양을 보아야 날짜인 줄 안다."""

    def __init__(self) -> None:
        self.dates: set[int] = set()
        self._codes: dict[int, str] = {}
        self._in_cells, self._count = False, 0

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        if tag == "numFmt":
            self._codes[_number(attrs, "numFmtId", 0)] = attrs.get("formatCode", "")
        elif tag == "cellXfs":
            self._in_cells = True
        elif tag == "xf" and self._in_cells:
            number = _number(attrs, "numFmtId", 0)
            code = re.sub(r'"[^"]*"|\[[^\]]*\]', "", self._codes.get(number, ""))
            if number in _DATE_IDS or (code and _DATE_CODE.search(code)):
                self.dates.add(self._count)
            self._count += 1

    def end(self, tag: str) -> None:
        if tag == "cellXfs":
            self._in_cells = False


_CELL_AT = re.compile(r"([A-Z]{1,3})(\d{1,7})")


def _place(name: str) -> tuple[int, int] | None:
    """`C12`는 (12행, 3열)."""
    found = _CELL_AT.fullmatch(name)
    if not found:
        return None
    col = 0
    for letter in found[1]:
        col = col * 26 + ord(letter) - 64
    return int(found[2]), col


class _Sheet(_XmlReader):
    """칸이 비어 있으면 파일에 적혀 있지도 않다. 적힌 자리를 보고 놓아야 제목과 값이 맞는다."""

    def __init__(self, shared: list[str], dates: set[int], chars: int) -> None:
        self._shared, self._dates = shared, dates
        self._left = chars  # 같은 글을 수만 칸이 가리킬 수 있어, 칸에 놓인 글자를 센다
        self._cols: set[int] = set()
        self.own_chars = 0
        self.is_cut = False
        self._grid: dict[int, dict[int, str]] = {}
        self._at = (0, 0)
        self._kind, self._style = "", 0
        self._value: list[str] = []
        self._reads = False

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        if tag == "row":
            self._at = (_number(attrs, "r", self._at[0] + 1), 0)
        elif tag == "c":
            self._at = _place(attrs.get("r", "")) or (self._at[0], self._at[1] + 1)
            self._kind, self._style, self._value = attrs.get("t", ""), _number(attrs, "s", 0), []
        elif tag == "mergeCell":
            self._spread(attrs.get("ref", ""))
        self._reads = tag in {"v", "t"}

    def end(self, tag: str) -> None:
        self._reads = False
        if tag != "c":
            return
        whole = self._shown("".join(self._value).strip())
        text = whole[:CELL_CHARS]
        self.is_cut |= len(whole) > CELL_CHARS
        if not text:
            return
        row, col = self._at
        is_new_row = row not in self._grid and len(self._grid) >= MAX_ROWS
        is_new_col = col not in self._cols and len(self._cols) >= MAX_COLS
        if is_new_row or is_new_col or len(text) > self._left:
            self.is_cut = True
            return
        self._cols.add(col)
        self._left -= len(text)
        self.own_chars += len(text)
        self._grid.setdefault(row, {})[col] = text

    def chars(self, text: str) -> None:
        if self._reads:
            self._value.append(text)

    def _spread(self, ref: str) -> None:
        """세로로 합친 칸은 행마다 되풀이한다."""
        first, last = (_place(x) for x in ref.split(":")) if ref.count(":") == 1 else (None, None)
        if not first or not last:
            return
        text = self._grid.get(first[0], {}).get(first[1], "")
        if text and len(text) <= REPEAT_LIMIT:
            for row in range(first[0] + 1, min(last[0], first[0] + MAX_ROWS) + 1):
                if row in self._grid:
                    self._grid[row].setdefault(first[1], text)

    def rows(self) -> list[str]:
        cols = sorted({col for row in self._grid.values() for col in row})
        lines = (
            " | ".join(row.get(col, "") for col in cols).rstrip(" |")
            for _, row in sorted(self._grid.items())
        )
        return [re.sub(r"^(?: \| )+", "", line) if line.count("|") < 2 else line for line in lines]

    def _shown(self, value: str) -> str:
        if self._kind == "s":
            return (
                self._shared[int(value)]
                if value.isdigit() and int(value) < len(self._shared)
                else ""
            )
        if not value or self._kind in {"str", "inlineStr", "e", "b"}:
            return "" if self._kind == "e" else " ".join(value.split())
        try:
            number = float(value)
        except ValueError:
            return value
        if self._style in self._dates and 1 <= number < 80_000:
            when = _EPOCH + timedelta(days=number)
            return when.strftime("%Y-%m-%d" if number == int(number) else "%Y-%m-%d %H:%M")
        return f"{number:g}" if abs(number) < 1e15 and number != int(number) else str(int(number))


def read_xlsx(package: Package) -> Written:
    shared, styles = _Shared(), _Styles()
    for name in package.names(r"xl/sharedStrings\.xml"):
        package.parse(name, shared)
    for name in package.names(r"xl/styles\.xml"):
        package.parse(name, styles)
    out: list[str] = []
    names = package.names(r"xl/worksheets/sheet\d+\.xml")
    own, is_cut = 0, len(names) > MAX_SHEETS
    for number, name in enumerate(names[:MAX_SHEETS], 1):
        sheet = _Sheet(shared.texts, styles.dates, MAX_CHARS - own)
        package.parse(name, sheet)
        own, is_cut = own + sheet.own_chars, is_cut or sheet.is_cut
        if rows := sheet.rows():
            out.append("\n".join([f"[시트 {number}]", *rows]))
    return Written("\n\n".join(out), own, is_cut)
