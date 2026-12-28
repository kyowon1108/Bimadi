"""공지 본문을 화면에 보여 줄 문단과 표로 나눈다.

학교 글쓰기 도구는 한 낱말도 글자 조각(span) 여럿으로 쪼개 저장한다. 줄은 br과 문단에서만 바꾸고,
표는 칸과 합친 칸을 그대로 옮긴다. 분석과 검색에 쓰는 본문(body_text)은 따로 두고 건드리지 않는다.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import NavigableString, Tag
from bs4.element import PreformattedString

MAX_CHARS = 20_000
MAX_LINKS = 40
_LINE_TAGS = frozenset(
    "p div li ul ol dl dt dd h1 h2 h3 h4 h5 h6 section article blockquote center pre address "
    "figure figcaption form fieldset header footer main".split()
)
_SKIP = frozenset("script style template noscript iframe select button input textarea".split())
_HIDDEN = re.compile(r"(?<![-\w])(?:display:none|visibility:hidden)")
_LINK_MARK = re.compile("\ufdd0(\\d+)\ufdd1")  # 링크가 어느 블록에 있었는지 잠시 적어 두는 표시
# 폭이 없는 글자는 낱말 가운데에서 줄이 바뀌게 한다. 앞의 둘은 위 표시와 섞이지 않게 원문에서 뺀다
_UNSEEN = re.compile("[\ufdd0\ufdd1\u200b\u2060\ufeff]")
_BOLD = re.compile(r"font-weight:(?:bold|[6-9]00)")
_SHADE = re.compile(r"background(?:-color)?:([^;]+)")
_PLAIN = re.compile(r"none|transparent|white|inherit|initial|#fff(?:fff)?|rgb\(255,255,255\)")
_MARKED = re.compile(r"[-*•·○●◦▪■□◆◇▶※①-⑳]|\(?\d{1,2}[.)]|[가-하][.)]")


def _style(tag: Tag) -> str:
    return re.sub(r"\s+", "", str(tag.get("style") or "")).lower()


def _span(cell: Tag, name: str) -> int:
    value = str(cell.get(name) or "1")
    return min(max(int(value), 1), 500) if re.fullmatch(r"[0-9]{1,6}", value) else 1


class _Reader:
    def __init__(self, page_url: str, root: Tag) -> None:
        self._page_url = page_url
        self._root = root
        self.links: list[dict[str, Any]] = []

    def blocks(self, node: Tag) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        lines: list[str] = [""]
        prefix = ""

        def end_line() -> None:
            if lines[-1].strip():
                lines.append("")

        def flush() -> None:
            text = "\n".join(re.sub(r"[ \t]+", " ", x).strip() for x in lines)
            for part in re.split(r"\n{2,}", text.strip()):
                if part:
                    out.append({"text": part})
            lines[:] = [""]

        def add(text: str) -> None:
            nonlocal prefix
            text = _UNSEEN.sub("", text)
            if prefix and text.strip():
                lines[-1] += "" if _MARKED.match(text.strip()) else prefix
                prefix = ""
            lines[-1] += text

        def walk(tag: Tag) -> None:
            nonlocal prefix
            for child in tag.children:
                if isinstance(child, PreformattedString):  # 주석 같은 것
                    continue
                if isinstance(child, NavigableString):
                    if child.find_parent("pre"):
                        first, *rest = child.splitlines() or [""]
                        add(first)
                        for line in rest:
                            lines.append("")
                            add(line)
                    else:
                        add(re.sub(r"\s+", " ", child))
                    continue
                if not isinstance(child, Tag) or child.name in _SKIP:
                    continue
                if _HIDDEN.search(_style(child)):
                    continue
                if child.name in {"td", "th", "tr"} and self._in_table(child):
                    continue  # 닫지 않은 칸은 앞 칸 안에 들어간다. 표에서 따로 읽는다
                if child.name == "br":
                    lines.append("")
                elif child.name == "hr":
                    end_line()
                    lines.append("")
                elif child.name == "table":
                    self._table(child, out, flush, walk)
                elif child.name in _LINE_TAGS:
                    end_line()
                    if child.name == "li":
                        number = 0
                        if child.parent is not None and child.parent.name == "ol":
                            number = len(child.find_previous_siblings("li")) + 1
                        prefix = f"{number}. " if number else "- "
                    walk(child)
                    if child.name == "li":
                        prefix = ""
                    if child.name in {"p", "div"} and _is_blank(child):
                        lines.append("")  # 빈 문단은 글쓴이가 띄운 줄이다
                    end_line()
                else:
                    walk(child)
                    if child.name == "a":
                        lines[-1] += self._link(child)

        walk(node)
        flush()
        return out

    def _in_table(self, tag: Tag) -> bool:
        table = tag.find_parent("table")
        return table is not None and any(p is self._root for p in table.parents)

    def _link(self, tag: Tag) -> str:
        text = " ".join(_UNSEEN.sub("", tag.get_text()).split())
        try:
            url = urljoin(self._page_url, str(tag.get("href") or "").strip())
            parts = urlsplit(url)
        except ValueError:
            return ""
        if parts.scheme not in {"https", "http"} or not parts.hostname or "@" in parts.netloc:
            return ""
        if url.endswith(")") and url.count("(") < url.count(")"):
            url = url[:-1]
        if not text or len(self.links) >= MAX_LINKS:
            return ""
        self.links.append({"text": text, "url": url})
        return f"\ufdd0{len(self.links) - 1}\ufdd1"

    def _table(self, table: Tag, out: list[dict[str, Any]], flush: Any, walk: Any) -> None:
        rows: list[list[Tag]] = []
        cells: dict[int, list[Tag]] = {}
        for tag in table.find_all(["tr", "td", "th"]):
            if tag.find_parent("table") is not table or _hidden_in(tag, table):
                continue
            if tag.name == "tr":
                rows.append(cells.setdefault(id(tag), []))
            elif (tr := tag.find_parent("tr")) is not None and id(tr) in cells:
                cells[id(tr)].append(tag)
        flush()
        caption = table.find("caption")
        if caption is not None and caption.find_parent("table") is table:
            walk(caption)
            flush()
        loose = [
            _UNSEEN.sub("", piece)
            for piece in table.find_all(string=True)
            if _UNSEEN.sub("", piece).strip()
            and not isinstance(piece, PreformattedString)
            and piece.find_parent(["td", "th", "caption", "table", *_SKIP]) is table
        ]
        if table.find("table") or all(len(r) == 1 for r in rows):
            # 테두리나 자리를 잡으려고 쓴 표다. 안의 글만 읽는다
            for cell in (c for r in rows for c in r):
                walk(cell)
                flush()
            out.extend({"text": " ".join(x.split())} for x in loose)
            return
        read = _without_empty_rows([[self._cell(c) for c in r] for r in rows])
        spans = any("rows" in c for r in read for c in r)
        if not spans:
            read = [r for r in read if any(c["text"] for c in r)]
        before, after = [], []
        # 표 위아래에 한 칸으로 합친 줄은 표의 제목이나 덧붙인 말이다
        while len(read) > 1 and len(read[0]) == 1 and read[0][0].get("rows", 1) == 1:
            before.append(read.pop(0)[0]["text"])
        while len(read) > 1 and len(read[-1]) == 1 and not spans:
            after.insert(0, read.pop()[0]["text"])
        out.extend({"text": t} for t in before if t)
        if any(c["text"] for r in read for c in r):
            if read and all(c.pop("bold", False) for c in read[0]) and len(read) > 1:
                for cell in read[0]:
                    cell["head"] = True
            for cell in (c for r in read for c in r):
                cell.pop("bold", None)
            out.append({"rows": read})
        out.extend({"text": t} for t in after if t)
        out.extend({"text": " ".join(x.split())} for x in loose)

    def _cell(self, cell: Tag) -> dict[str, Any]:
        text = "\n".join(b["text"] for b in self.blocks(cell) if "text" in b)
        found: dict[str, Any] = {"text": text}
        for name, key in (("colspan", "cols"), ("rowspan", "rows")):
            if _span(cell, name) > 1:
                found[key] = _span(cell, name)
        shade = _SHADE.search(_style(cell))
        color = shade[1] if shade else str(cell.get("bgcolor") or "").strip().lower()
        if cell.name == "th" or (color and not _PLAIN.match(color)):
            found["head"] = True
        if text and _all_bold(cell):
            found["bold"] = True
        return found


def _without_empty_rows(read: list[list[dict[str, Any]]]) -> list[list[dict[str, Any]]]:
    """칸이 없는 줄을 빼고, 그 줄에 걸쳐 있던 합친 칸을 그만큼 줄인다."""
    kept: list[list[dict[str, Any]]] = []
    for i, row in enumerate(read):
        for cell in row:
            if "rows" in cell:
                end = min(i + cell["rows"], len(read))
                cell["rows"] = sum(1 for r in read[i:end] if r)
                if cell["rows"] < 2:
                    del cell["rows"]
        if row:
            kept.append(row)
    return kept


def _hidden_in(tag: Tag, table: Tag) -> bool:
    chain = [tag, *tag.parents]
    end = next(i for i, p in enumerate(chain) if p is table)
    return any(_HIDDEN.search(_style(p)) for p in chain[:end])


def _is_blank(tag: Tag) -> bool:
    return not _UNSEEN.sub("", tag.get_text()).strip() and tag.find(["img", "table"]) is None


def _all_bold(cell: Tag) -> bool:
    for piece in cell.find_all(string=True):
        if isinstance(piece, PreformattedString) or not _UNSEEN.sub("", piece).strip():
            continue
        inside = [p for p in piece.parents if isinstance(p, Tag)]
        inside = inside[: next((i for i, p in enumerate(inside) if p is cell), 0) + 1]
        if not any(p.name in {"b", "strong", "th"} or _BOLD.search(_style(p)) for p in inside):
            return False
    return True


def _place_links(
    piece: dict[str, Any],
    links: list[dict[str, Any]],
    place: dict[str, int],
    before: dict[str, Any] | None,
) -> None:
    """글 속의 표시를 지우고, 링크마다 어느 자리의 글자인지 적는다."""
    raw = piece["text"]
    piece["text"] = _LINK_MARK.sub("", raw)
    for mark in _LINK_MARK.finditer(raw):
        if int(mark[1]) >= len(links):
            continue
        link, head, at = links[int(mark[1])], _LINK_MARK.sub("", raw[: mark.start()]), place
        if not head.strip() and before is not None and "text" in before:
            head, at = before["text"], {"block": place["block"] - 1}  # 문단을 통째로 감싼 링크
        wanted, start = "".join(link["text"].split()), len(head.rstrip())
        end = start
        while wanted and start and (head[start - 1].isspace() or head[start - 1] == wanted[-1]):
            start -= 1
            if not head[start].isspace():
                wanted = wanted[:-1]
        if wanted:
            link.setdefault("block", place["block"])
            continue
        shown = head[start:end]
        nth = sum(head.startswith(shown, i) for i in range(start))
        link.update({"text": shown, **at, "nth": nth})


def read_body(node: Tag | None, page_url: str) -> dict[str, Any]:
    """`{"blocks": [{"text"} | {"rows"}], "links": [{"text", "url", "block", …}]}`.

    링크는 `block`(표면 `row`, `col` 칸까지) 안에서 `text`가 `nth`번째(0부터)로 나오는 자리다.

    글이 없거나 읽을 수 없는 쪽이면 빈 목록이다. 화면은 그때 `body_text`를 보인다.
    """
    if node is None:
        return {"blocks": [], "links": []}
    reader = _Reader(page_url, node)
    try:
        read = reader.blocks(node)
    except (RecursionError, ValueError) as error:
        print(f"[body] 읽지 못했다: {type(error).__name__} {page_url}", flush=True)
        return {"blocks": [], "links": []}
    kept: list[dict[str, Any]] = []
    left = MAX_CHARS
    for block in read:
        if left <= 0:
            break
        if "text" in block:
            _place_links(block, reader.links, {"block": len(kept)}, kept[-1] if kept else None)
        else:
            for i, row in enumerate(block["rows"]):
                for j, cell in enumerate(row):
                    _place_links(cell, reader.links, {"block": len(kept), "row": i, "col": j}, None)
        if "text" in block:
            block["text"] = block["text"][:left]
            left -= len(block["text"])
        else:
            rows = []
            for row in block["rows"]:
                size = sum(len(c["text"]) for c in row)
                if size > left:
                    left = 0
                    break
                left -= size
                rows.append(row)
            block["rows"] = rows
        if block.get("text") or block.get("rows"):
            kept.append(block)
    links = [x for x in reader.links if _is_shown(x, kept)]
    return {"blocks": kept, "links": links}


def _is_shown(link: dict[str, Any], kept: list[dict[str, Any]]) -> bool:
    """길어서 자른 뒤에도 링크의 자리가 남아 있는가."""
    if link.get("block", len(kept)) >= len(kept):
        return False
    block = kept[link["block"]]
    if "nth" not in link:
        return True
    if "row" in link:
        if link["row"] >= len(block["rows"]):
            return False
        block = block["rows"][link["row"]][link["col"]]
    text, found = block["text"], link["text"]
    return sum(text.startswith(found, i) for i in range(len(text))) > link["nth"]


def read_plain(text: str) -> dict[str, Any]:
    """처음부터 글로만 쓴 본문. 빈 줄로 문단을 나눈다."""
    text = _UNSEEN.sub("", text[:MAX_CHARS])
    clean = "\n".join(re.sub(r"\s+", " ", x).strip() for x in text.splitlines())
    parts = [p for p in re.split(r"\n{2,}", clean.strip()) if p]
    return {"blocks": [{"text": p} for p in parts], "links": []}


def body_as_text(page: dict[str, Any] | None) -> str:
    """AI와 규칙이 읽을 글. 표는 한 줄에 한 행씩 `이름 | 값`으로 적는다."""
    parts = []
    for block in (page or {}).get("blocks", []):
        rows = block.get("rows")
        if rows is None:
            parts.append(block["text"])
        else:
            parts.append(
                "\n".join(" | ".join(" ".join(c["text"].split()) for c in r) for r in rows)
            )
    return "\n\n".join(parts)
