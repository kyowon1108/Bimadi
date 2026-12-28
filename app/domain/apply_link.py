"""본문의 링크와 적힌 주소 가운데 신청하는 곳을 고른다. 하나로 정해지지 않으면 고르지 않는다."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

_FORM_HOSTS = ("forms.gle", "docs.google.com", "form.naver.com", "forms.office.com", "tally.so")
_FORM_STEP = re.compile(r"구글|(?<!플랫)폼|설문")
_NOT_APPLY_FORM = re.compile(r"만족도|문의|질문|설문\s*조사|의견|수요\s*조사")
_AFTERWARDS = re.compile(
    r"(?:완료|수료|종료|참여|이수|수강)\s*후|후기"
)  # 신청이 아니라 다 한 뒤에 내는 것
_HOST = r"(?:[a-z0-9-]+\.)+[a-z]{2,}"
_ONLINE = re.compile(
    rf"온라인|회원\s*가입|홈페이지|누리집|링크|시스템|사이트|플랫폼|KLAS|KW-?MOOC|통정시|외부접속|업로드|앱|{_HOST}",
    re.I,
)
_ENTERS = re.compile(r"접속|클릭|로그인|가입|검색|선택")
_ACTION = re.compile(r"(?:신청|지원|접수|제출|업로드|참여|참가|원서|입사지원)(?!서)")
_HANDED_IN = re.compile(r"방문|우편|메일")
_BY_HAND = re.compile(r"메일|방문|현장|우편|행정실|사무실|팀|창구|센터에")
_NOT_ONLINE_PREP = re.compile(r"공고\s*확인|양식|서식|출력|조회")
_APPLY_LABEL = re.compile(
    r"(?:신청|지원|접수)\s*(?:하기|하러|바로|페이지|링크)|(?:참가|온라인|바로)\s*(?:신청|지원|접수)"
    r"|^(?:신청|지원|접수)$"
)
_NOT_APPLY_LABEL = re.compile(r"안내|요강|공고|설명회|결과|서식|양식|신청서|지원서")
_NOT_A_PLACE = re.compile(
    r"\.(?:jpe?g|png|gif|webp|pdf|hwpx?|docx?|xlsx?|zip)(?:$|\?)"
    r"|download|(?:BoardMode|bmode|mode)=view|admin_mode=read|/faq|notice\.",
    re.I,
)
_CHANNEL = re.compile(
    r"(?:^|\.)(?:instagram|facebook|youtube|kakao|twitter|x)\.com$|^youtu\.be$|^(?:blog|cafe)\.naver"
)
# 어디로 가는지 주소만으로는 알 수 없는 단축 주소
_SHORT_HOSTS = frozenset(
    "naver.me bit.ly vvd.bz me2.do site.naver.com m.site.naver.com han.gl url.kr tinyurl.com vo.la "
    "linktr.ee buly.kr zrr.kr c11.kr goo.gl t.ly abit.ly lrl.kr".split()
)
_WRITTEN_URL = re.compile(rf"(https?://)?{_HOST}(?:/\S*)?", re.I)
_BODY_URL = re.compile(
    r"https?://[^\s<>\"'`)\]]+"
    r"|(?<![/@\w.-])(?:[a-z0-9-]+\.)+(?:go\.kr|or\.kr|ac\.kr|co\.kr|re\.kr|kr|com|net|org|edu|gle|so)"
    r"(?![a-z0-9-]|\.[a-z0-9])"
    r"(?:/[^\s<>\"'`)\]]*)?",
    re.I,
)
_TAIL = re.compile(r"[가-힣].*$|[.,;:()>\]]+$")
_APPLY_PATH = re.compile(r"apply|applic|register", re.I)
_NEAR_APPLY = re.compile(
    r"(?:신청|접수|지원|참가|참여|제출)\s*(?:방법|링크|처|홈페이지|누리집|주소|페이지|사이트|시스템|하기|바로가기|:)"
    r"|(?:온라인|인터넷|홈페이지|누리집|시스템|링크)[^\n]{0,30}(?:신청|접수|지원|원서접수|업로드|제출)"
    r"|(?:신청|접수|지원|참가)\s*[:：]\s*(?:https?://|[a-z0-9-]+(?:\.[a-z0-9-]+)+|[^\n]{0,30}(?:온라인|홈페이지|누리집|시스템))"
    r"|수강\s*링크"
)
_NEAR_NOT_APPLY = re.compile(
    r"양식|서식|내려받기|다운로드|문의\s*(?:처|게시판|사항|:)|제보|만족도|설명회"
    r"|합격자\s*조회|고지서\s*(?:출력|확인)|이수\s*증명|설문\s*조사|수요\s*조사|의견|질문"
    r"|(?:자세한|세부|상세)[^\n]{0,12}(?:안내|내용|사항)|신청서\s*(?:확인|작성|받)"
)
_GENERIC_SUBS = frozenset(
    {
        "www",
        "http",
        "https",
        "main",
        "home",
        "info",
        "news",
        "site",
        "page",
        "view",
        "apply",
        "form",
        "forms",
        "docs",
        "blog",
        "cafe",
        "mail",
    }
)


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _is_short_host(url: str) -> bool:
    try:
        raw_host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    return raw_host in _SHORT_HOSTS or raw_host.removeprefix("www.") in _SHORT_HOSTS


def _tidy(url: str, label: str) -> str:
    """추적 주소 대신 글에 적힌 주소를 쓴다. 뒤에 딸려 온 글자를 떼고 깨진 주소는 버린다."""
    if written := _WRITTEN_URL.fullmatch(label):
        shown = label if written.group(1) else f"https://{label}"
        if _host(shown) != _host(url):
            url = shown
    while (cut := _TAIL.sub("", url)) != url:
        url = cut
    host = _host(url)
    if not url.startswith(("http://", "https://")) or not re.fullmatch(_HOST, host):
        return ""
    return "" if _NOT_A_PLACE.search(url) or _CHANNEL.search(host) else url


@dataclass(frozen=True, slots=True)
class _Place:
    url: str
    label: str
    context: str = ""

    @property
    def is_form(self) -> bool:
        host = _host(self.url)
        if host == "docs.google.com":  # 같은 주소로 안내문과 표도 나눠 준다
            return urlsplit(self.url).path.startswith("/forms/")
        return host in _FORM_HOSTS

    @property
    def is_short(self) -> bool:
        return _is_short_host(self.url)

    @property
    def is_apply_page(self) -> bool:
        parts = urlsplit(self.url)
        return bool(_APPLY_PATH.search(f"{parts.path}?{parts.query}"))

    @property
    def near_apply(self) -> bool:
        around = f"{self.label}\n{self.context}".strip()
        if not around or _NEAR_NOT_APPLY.search(around):
            return False
        return bool(_NEAR_APPLY.search(around))

    @property
    def near_excluded(self) -> bool:
        around = f"{self.label}\n{self.context}".strip()
        return bool(around and _NEAR_NOT_APPLY.search(around))


_MOBILE = re.compile(r"^(?:m|mo)\.")


def _place_key(url: str) -> tuple[str, str, str]:
    parts = urlsplit(url)
    return (_host(url), parts.path.rstrip("/"), parts.query)


def _only(places: Iterable[_Place]) -> str:
    """같은 곳을 가리키는 것은 하나로 친다. 서로 다르면 고르지 않는다."""
    distinct: dict[tuple[str, str, str], str] = {}
    for p in places:
        distinct.setdefault(_place_key(p.url), p.url)
    # 같은 기관의 휴대폰용 주소는 뺀다. 다른 기관의 것이면 다른 곳이다
    desktop = {_host(u) for u in distinct.values() if not _MOBILE.match(_host(u))}
    kept = [u for u in distinct.values() if _MOBILE.sub("", _host(u)) not in desktop - {_host(u)}]
    return kept[0] if len(kept) == 1 else ""


class _Method:
    """`이력서 준비 → 구글폼 신청 → 면접`을 단계로 읽는다."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._steps = [s.strip() for s in re.split(r"→|->", text) if s.strip()]
        self._ascii_tokens = {
            re.sub(r"[^a-z0-9]", "", token)
            for token in re.findall(r"[a-z0-9][a-z0-9.-]{2,}", text.lower())
        }

    def names(self, url: str) -> bool:
        host = _host(url)
        if not host:
            return False
        if host in self._text.lower():
            return True
        sub = host.split(".")[0]
        if len(sub) >= 4 and sub not in _GENERIC_SUBS and sub in self._ascii_tokens:
            return True
        return False

    @property
    def is_by_hand(self) -> bool:
        """신청하는 첫 단계가 방문, 우편, 메일이다. `신청서 작성 후 행정실 방문`도 그렇다."""
        for step in self._steps:
            if _HANDED_IN.search(step) and not _ONLINE.search(step):
                return True
            if not _ACTION.search(step):
                continue
            if _BY_HAND.search(step):
                return True
            if _ONLINE.search(step):
                return False
        return False

    @property
    def is_by_form(self) -> bool:
        return any(
            _FORM_STEP.search(step)
            and not _NOT_APPLY_FORM.search(step)
            and not _AFTERWARDS.search(step)
            for step in self._steps
        )

    @property
    def is_online(self) -> bool:
        """신청하는 단계가 온라인이거나, 온라인으로 들어간 뒤 이어지는 단계에서 신청한다."""
        saw_online_entry = False
        for step in self._steps:
            if _BY_HAND.search(step):
                continue
            has_online = bool(_ONLINE.search(step)) and not _NOT_ONLINE_PREP.search(step)
            has_action = bool(_ACTION.search(step))
            if has_online and has_action:
                return True
            if saw_online_entry and has_action:
                return True
            if has_online and (_ENTERS.search(step) or not has_action):
                saw_online_entry = True
        return False


def _text_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _line_context(lines: Sequence[str], idx: int, prev_heading: str = "") -> str:
    parts: list[str] = []
    if idx > 0:
        parts.append(lines[idx - 1])
    elif prev_heading:
        parts.append(prev_heading)
    parts.append(lines[idx])
    return "\n".join(parts)


def _prev_block_line(block: Mapping[str, object]) -> str:
    text = block.get("text")
    if not isinstance(text, str):
        return ""
    lines = _text_lines(text)
    return lines[-1] if lines else ""


def _link_context(
    link: Mapping[str, object], blocks: Sequence[Mapping[str, object]], label: str
) -> str:
    block_idx = link.get("block")
    if not isinstance(block_idx, int) or not (0 <= block_idx < len(blocks)):
        return ""
    blk = blocks[block_idx]
    rows = blk.get("rows")
    if isinstance(rows, list):
        row_idx = link.get("row")
        if (
            isinstance(row_idx, int)
            and 0 <= row_idx < len(rows)
            and isinstance(rows[row_idx], list)
        ):
            return " ".join(
                str(c.get("text") or "").strip()
                for c in rows[row_idx]
                if isinstance(c, Mapping) and str(c.get("text") or "").strip()
            )
        return ""
    text = blk.get("text")
    if not isinstance(text, str):
        return ""
    prev_line = _prev_block_line(blocks[block_idx - 1]) if block_idx > 0 else ""
    lines = _text_lines(text)
    needle = label or str(link.get("url") or "").strip()
    if needle:
        for i, line in enumerate(lines):
            if needle in line:
                return _line_context(lines, i, prev_line)
    return "\n".join(([prev_line] if prev_line else []) + lines[:2])


def _written_places(
    blocks: Sequence[Mapping[str, object]], body_text: str, existing_keys: set[tuple[str, str, str]]
) -> list[_Place]:
    """링크 없이 글자로만 적힌 주소. 신청이라는 말 바로 옆의 것만 찾는다.

    폼과 단축 주소는 어디에 적혔든 모은다. 과정마다 폼이 다르면 하나로 정해지지 않은 것이다.
    """
    units: list[tuple[list[str], str]] = []
    if blocks:
        for idx, blk in enumerate(blocks):
            prev_line = _prev_block_line(blocks[idx - 1]) if idx > 0 else ""
            if isinstance(blk.get("text"), str):
                units.append((_text_lines(str(blk["text"])), prev_line))
            elif isinstance(blk.get("rows"), list):
                for row in blk["rows"]:
                    if isinstance(row, list):
                        joined = " ".join(
                            str(c.get("text") or "").strip() for c in row if isinstance(c, Mapping)
                        ).strip()
                        if joined:
                            units.append(([joined], ""))
    elif body_text:
        units.append((_text_lines(body_text), ""))

    found: list[_Place] = []
    for lines, prev_line in units:
        for i, line in enumerate(lines):
            context = _line_context(lines, i, prev_line)
            if _NEAR_NOT_APPLY.search(context):
                continue
            is_near = bool(_NEAR_APPLY.search(context))
            for match in _BODY_URL.finditer(line):
                raw = match.group(0)
                candidate = (
                    raw if raw.lower().startswith(("http://", "https://")) else f"https://{raw}"
                )
                url = _tidy(candidate, "")
                place = _Place(url, raw, context)
                if not url or not (is_near or place.is_form or place.is_short):
                    continue
                if _place_key(url) not in existing_keys:
                    found.append(place)
    return found


# 아무나 받을 수 없는 주소. 포스터의 글자를 하나 잘못 읽어도 남의 사이트로 가지 않는다
_GUARDED_HOST = re.compile(r"\.(?:go|ac)\.kr$")


def written_apply_link(
    address: str, method: str, source_text: str, *, saw_images: bool = False
) -> str:
    """AI가 옮긴 신청 주소. 원문에 적힌 것만 쓰고, 그림에서만 본 것은 공공기관과 학교만 쓴다."""
    url = _plain_address(address.strip())
    if not url or _Method(method).is_by_hand:
        return ""
    raws = _BODY_URL.findall(source_text)
    written = {_parts(tidy) for raw in raws if (tidy := _with_scheme(raw))}
    host, path = _parts(url)
    # 원문의 주소와 똑같거나, 원문에 적힌 사이트의 첫 화면이다
    if (host, path) in written or (not path and any(host == h for h, _ in written)):
        return url
    if _is_short_host(url):  # 그림에서 읽은 짧은 주소는 한 글자만 틀려도 다른 곳이다
        return ""
    return url if saw_images and _GUARDED_HOST.search(host) else ""


# 역슬래시나 `아이디@`가 든 주소는 파이썬과 브라우저가 서로 다른 곳으로 읽는다
_REST = r"[!#-;=?-\[\]_a-z~]*"  # 띄어쓰기, 따옴표, 꺾쇠, 역슬래시가 없는 글자
_PLAIN_ADDRESS = re.compile(rf"(?:https?://)?({_HOST})(/{_REST}|\?{_REST})?", re.I)


def _plain_address(address: str) -> str:
    """군더더기 없는 주소만 받아 다시 적는다."""
    found = _PLAIN_ADDRESS.fullmatch(address)
    if found is None or "\\" in address:
        return ""
    scheme = "http" if address.lower().startswith("http://") else "https"
    return _tidy(f"{scheme}://{found[1].lower()}{found[2] or ''}", "")


def _with_scheme(raw: str) -> str:
    return _tidy(raw if raw.lower().startswith("http") else f"https://{raw}", "")


def _parts(url: str) -> tuple[str, str]:
    """(사이트, 그 뒤). 뒤쪽은 대소문자가 다르면 다른 쪽이다."""
    parts = urlsplit(url)
    path = parts.path.rstrip("/") + (f"?{parts.query}" if parts.query else "")
    path += f"#{parts.fragment}" if parts.fragment else ""  # `#/A`로 화면을 가르는 사이트가 있다
    return _host(url), path


def pick_apply_link(
    links: Iterable[Mapping[str, object]],
    method: str,
    *,
    body: Mapping[str, object] | None = None,
    body_text: str = "",
) -> str:
    """잘못된 곳으로 보내는 것보다 원문을 보여 주는 편이 낫다."""
    how = _Method(method)
    if how.is_by_hand:
        return ""

    raw_blocks = (body or {}).get("blocks")
    blocks = (
        [b for b in raw_blocks if isinstance(b, Mapping)] if isinstance(raw_blocks, list) else []
    )

    places: list[_Place] = []
    for link in links:
        label = str(link.get("text") or "").strip()
        if url := _tidy(str(link.get("url") or ""), label):
            context = _link_context(link, blocks, label)
            places.append(_Place(url, label, context))

    existing_keys = {_place_key(p.url) for p in places}
    places.extend(_written_places(blocks, body_text, existing_keys))
    places = [p for p in places if not p.near_excluded]
    if not places:
        return ""

    # 어디로 가는지 모르는 주소가 신청하라는 말 옆에 있으면, 다른 하나만 고를 수 없다
    is_unsure = any(p.is_short and p.near_apply for p in places)
    forms = [p for p in places if p.is_form and not _NOT_APPLY_FORM.search(p.label)]
    if forms and how.is_by_form:
        return "" if is_unsure else _only(forms)
    labelled = [
        p for p in places if _APPLY_LABEL.search(p.label) and not _NOT_APPLY_LABEL.search(p.label)
    ]
    if labelled:  # 둘 가운데 하나가 짧은 주소여도 하나로 정할 수 없다
        one = _only(labelled)
        return "" if _is_short_host(one) else one
    if named := _only(p for p in places if how.names(p.url) and not p.is_short):
        return named
    if is_unsure:
        return ""

    near = [
        p for p in places if p.near_apply and not p.is_short and (not p.is_form or how.is_by_form)
    ]
    if near and (how.is_online or how.is_by_form):
        return "" if is_unsure else _only(near)

    if forms or not how.is_online:
        return ""
    if page := _only(p for p in places if p.is_apply_page and not p.is_short):
        return page
    only = _only(places)
    return "" if _is_short_host(only) else only
