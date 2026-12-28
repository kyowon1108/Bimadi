"""문서를 읽어 가며 문단과 표를 쌓는다. 표는 한 줄에 한 행씩 `칸 | 칸`으로 적는다."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.adapters.documents.errors import UnreadableAssetError

_BULLET = re.compile(
    r"^\s*[\ue000-\uf8ff]+\s*"
)  # 한글과 워드의 그림 글머리는 다른 곳에서 깨져 보인다
_ODD = re.compile(r"[\ue000-\uf8ff]")
_SPACES = re.compile(r"[ \t\u00a0\u2000-\u200b\u3000]+")
REPEAT_LIMIT = 60  # 여러 행에 걸친 칸은 행마다 되풀이한다. 긴 설명까지 되풀이하지는 않는다
# 문서 하나의 몫. 남이 만든 파일이 서버의 메모리를 다 쓰지 못하게 한다
MAX_CHARS = 300_000
MAX_CELLS = 20_000
MAX_REPEATS = 20_000
MAX_DEPTH = 20  # 표 안의 표


@dataclass(frozen=True, slots=True)
class Written:
    """문서에서 꺼낸 글."""

    text: str
    own_chars: int  # 우리가 붙인 쪽 번호와 시트 이름을 뺀 글자 수
    is_cut: bool = False  # 너무 길거나 뒤가 깨져 끝까지 읽지 못했다


def tidy(text: str) -> str:
    return _SPACES.sub(" ", _ODD.sub("", _BULLET.sub("- ", text))).strip()


@dataclass(slots=True)
class Cell:
    row: int
    col: int
    rows: int = 1
    cols: int = 1
    is_continued: bool = False  # 윗칸에서 이어진 칸이다(워드의 세로 병합)
    lines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " / ".join(self.lines)


@dataclass(slots=True)
class _Table:
    cells: list[Cell] = field(default_factory=list)
    is_open: bool = False  # 지금 칸 안을 읽고 있다

    def lines(self, repeats: int = MAX_REPEATS) -> tuple[list[str], int]:
        """(한 줄에 한 행, 되풀이해 채운 칸의 수)."""
        filled = [c for c in self.cells if c.lines or c.is_continued]
        if not filled:
            return [], 0
        if len({(c.row, c.col) for c in self.cells}) == 1:  # 글을 두르는 테두리로 쓴 표
            return [line for c in filled for line in c.lines], 0
        grid: dict[int, dict[int, str]] = {}
        spent = 0
        for cell in sorted(self.cells, key=lambda c: (c.row, c.col)):
            text = cell.text
            if cell.is_continued:
                above = grid.get(cell.row - 1, {}).get(cell.col, "")
                text = above if len(above) <= REPEAT_LIMIT else ""
            grid.setdefault(cell.row, {})[cell.col] = text
            if cell.rows > 1 and text and len(text) <= REPEAT_LIMIT:
                last = min(cell.rows, 200, repeats - spent + 1)
                for below in range(cell.row + 1, cell.row + last):
                    spent += 1
                    grid.setdefault(below, {}).setdefault(cell.col, text)
        rows = []
        for row in sorted(grid):
            texts = [grid[row][col] for col in sorted(grid[row])]
            if any(texts):
                rows.append(" | ".join(texts).rstrip(" |") if any(texts[1:]) else texts[0])
        return rows, spent


class Flow:
    """읽는 쪽은 `say`, `end_line`과 표를 여닫는 말만 부른다. 표 안의 표도 된다."""

    def __init__(self) -> None:
        self._lines: list[str] = []
        self._now: list[str] = []
        self._tables: list[_Table] = []
        self._chars, self._cells, self._repeats = MAX_CHARS, MAX_CELLS, MAX_REPEATS
        self._own = 0
        self.is_cut = False

    # ── 글 ──
    def say(self, text: str) -> None:
        if len(text) > self._chars:
            text, self.is_cut = text[: self._chars], True
        if text:
            self._chars -= len(text)
            self._own += len(text.strip())
            self._now.append(text)

    def label(self, text: str) -> None:
        """문서에 없는 말. 쪽 번호만 있는 문서를 글이 있는 문서로 세지 않는다."""
        self.end_line()
        self._target().append(text)

    def end_line(self) -> None:
        text = tidy("".join(self._now))
        self._now.clear()
        if text:
            self._target().append(text)

    def _target(self) -> list[str]:
        """지금 글이 들어갈 곳. 가장 안쪽에 열린 칸이거나 문서다."""
        for table in reversed(self._tables):
            if table.is_open:
                return table.cells[-1].lines
        return self._lines

    # ── 표 ──
    def open_table(self) -> None:
        if self.depth >= MAX_DEPTH:
            raise UnreadableAssetError("표가 너무 여러 겹입니다.")
        self.end_line()
        self._tables.append(_Table())

    def open_cell(self, row: int = 0, col: int = 0, rows: int = 1, cols: int = 1) -> None:
        self.close_cell()
        table = self._tables[-1]
        if self._cells > 0 or not table.cells:
            self._cells -= 1
            table.cells.append(Cell(row, col, max(1, rows), max(1, cols)))
        else:
            self.is_cut = True  # 남은 칸은 마지막 칸에 이어 적는다
        table.is_open = True

    @property
    def cell(self) -> Cell | None:
        return self._tables[-1].cells[-1] if self._tables and self._tables[-1].is_open else None

    def close_cell(self) -> None:
        if self._tables and self._tables[-1].is_open:
            self.end_line()
            self._tables[-1].is_open = False

    def close_table(self) -> None:
        if not self._tables:
            return
        self.close_cell()
        lines, spent = self._tables.pop().lines(self._repeats)
        self._repeats -= spent
        target = self._target()
        if target is self._lines and lines:
            target.extend(["", *lines, ""])  # 앞뒤를 비워 표가 어디서 끝나는지 보인다
        else:
            target.extend(lines)

    @property
    def depth(self) -> int:
        return len(self._tables)

    def written(self) -> Written:
        while self._tables:
            self.close_table()
        self.end_line()
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(self._lines)).strip()
        return Written(text, self._own, self.is_cut)
