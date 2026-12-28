"""답이 근거로 쓴 공고보다 나중 학기의 같은 공고가 나왔는지 가리고, 답에 남은 옛 날짜를 찾는다.

글 번호나 올린 날이 아니라 제목에 적힌 학년도와 학기로 견준다. 제목에 학기가 없으면 판단하지 않는다.
날짜를 새것으로 바꿔 쓰지 않는다. 남는 글만 읽어도 틀리지 않을 때만 옛 날짜가 든 줄을 접고,
그렇지 않으면 글을 그대로 두고 `지난 학기`를 붙인다.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from app.domain.emphasis import mark
from app.domain.series import is_afterward, series_key, short_name

_SEASONS = {"1": 1, "하계": 2, "여름": 2, "2": 3, "동계": 4, "겨울": 4}
_SEASON_NAMES = {1: "1학기", 2: "하계", 3: "2학기", 4: "동계"}
_FIRST_MONTH = {1: 1, 2: 5, 3: 7, 4: 11}  # 그 학기의 신청과 일정이 시작되는 달
_BEFORE_MONTHS = 6  # 지난 학기의 공고는 그 학기보다 먼저 나온다
_TERM = re.compile(
    r"(?<![\d-])(?:20(?P<full>\d{2})\s*(?:학년도|년도|년|\s)|(?P<two>\d{2})\s*(?:학년도|년도|년))\s*"
    r"(?:(?P<half>[12])\s*학기|(?P<break>동계|하계|겨울|여름))"
    r"|(?<![\d.-])20(?P<short>\d{2})-(?P<short_half>[12])(?![\d.-])(?:\s*학기)?"
)
_SCHOOL_YEAR = re.compile(r"(?<!\d)(20\d{2})\s*학년도")
# `2024학년도 1학기부터`, `2026학년도 2학기까지 낸 등록금`은 지난 일정이 아니라 규정의 경계다
_BOUNDARY = re.compile(r"\s*(?:부터|까지|이후|이전)")
# `2020학년도 신입생`, `2028학년도부터`는 지난 해의 일정이 아니다
_RULE_YEAR = re.compile(r"\s*(?:[12]\s*학기|동계|하계|겨울|여름|신|편|입학|부터|까지|이후|이전|~)")
_ROUND = re.compile(r"(\d+)\s*차(?!\s*산업)")
# 읽는 사람이 다르면 이름이 같아도 다른 공고다. `series_key`는 괄호 안을 버린다
_AUDIENCE = re.compile(r"외국인|유학생|대학원|신입생|편입생|교직원")
_HEAD = re.compile(r"^(?:\S+\s)?공지\s+")  # 답의 근거에는 `경력개발팀 공지`가 앞에 붙는다
HEADQUARTERS = ("www.kw.ac.kr", "/ko/life/notice.jsp")


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "")


@dataclass(frozen=True, slots=True, order=True)
class Term:
    """학년도와 그 안의 차례(1학기, 하계, 2학기, 동계). 나중 학기가 크다."""

    year: int
    season: int

    @property
    def name(self) -> str:
        return f"{self.year}학년도 {_SEASON_NAMES[self.season]}"

    @property
    def kind(self) -> int:
        """정규 학기끼리, 하계끼리, 동계끼리만 견준다."""
        return self.season if self.season in (2, 4) else 0

    @property
    def first_month(self) -> int:
        return self.year * 12 + _FIRST_MONTH[self.season]


def _term(found: re.Match[str]) -> Term:
    year = found["full"] or found["two"] or found["short"]
    return Term(2000 + int(year), _SEASONS[found["half"] or found["break"] or found["short_half"]])


def term_of(title: str) -> Term | None:
    found = _TERM.search(_plain(title))
    return _term(found) if found else None


def _round_of(title: str) -> int:
    """`1차`. 적지 않은 공고는 처음 것으로 본다."""
    found = _ROUND.search(_plain(title))
    return int(found[1]) if found else 1


Page = tuple[str, str, frozenset[tuple[str, str]]]


def page_key(url: str) -> Page:
    """같은 글인지 보는 값. 주소에 붙은 값의 차례는 따지지 않는다."""
    parts = urlsplit(url)
    return parts.hostname or "", parts.path, frozenset(parse_qsl(parts.query))


@dataclass(frozen=True, slots=True)
class Post:
    """답이 근거로 쓴 공고이거나 지금 모인 공지. 근거에는 id가 없다."""

    title: str
    url: str
    id: str = ""
    posted_at: str = ""

    @property
    def board(self) -> tuple[str, str]:
        return page_key(self.url)[:2]


_PAID = re.compile(r"지급")
Name = tuple[str, int, int, frozenset[str], bool]


def _bare_name(title: str) -> str:
    title = _HEAD.sub("", _plain(title))
    return series_key(title) or short_name(title)


def _name_of(title: str, term: Term) -> Name | None:
    """이름, 차수, 학기의 종류, 읽는 사람이 모두 같아야 같은 공고다. 지급 안내는 지급 안내끼리다."""
    name = _bare_name(title)
    if not name:
        return None
    readers = frozenset(_AUDIENCE.findall(_plain(title)))
    return name, _round_of(title), term.kind, readers, bool(_PAID.search(title))


def is_about(title: str, asked: Iterable[str]) -> bool:
    """공고의 이름이 묻는 말과 두 글자라도 겹친다. 에어컨 고장을 물은 답과 휴무 안내는 남이다."""
    name = _bare_name(title)
    said = " ".join(asked).lower()
    return any(name[i : i + 2] in said for i in range(len(name) - 1))


@dataclass(frozen=True, slots=True)
class Renewal:
    """답의 근거가 된 공고와, 그 뒤 학기의 같은 공고."""

    old: Post
    new: Post
    old_term: Term
    new_term: Term
    mixed: bool  # 답이 새 학기의 다른 공고도 근거로 썼다


class PostedNotices:
    """지금 모인 공지. 답의 근거와 견주기 쉽게 이름과 주소로 나눠 둔다."""

    def __init__(self, posts: Iterable[Post]) -> None:
        self._by_page: dict[Page, Post] = {}
        self._by_name: defaultdict[Name, list[tuple[Term, Post]]] = defaultdict(list)
        for post in posts:
            self._by_page[page_key(post.url)] = post
            term = term_of(post.title)
            name = _name_of(post.title, term) if term else None
            # 끝난 일을 알리는 글 가운데 학기마다 다시 볼 것은 지급 안내뿐이다
            if term and name and (name[-1] or not is_afterward(post.title)):
                self._by_name[name].append((term, post))

    def basis(self, cited: Sequence[Post]) -> Post | None:
        """근거로 쓴 공고 가운데 지금 열 수 있는 것. 먼저 적힌 근거가 먼저다."""
        found = (self._by_page.get(page_key(c.url)) for c in cited)
        return next((post for post in found if post), None)

    def renewal(self, cited: Sequence[Post]) -> Renewal | None:
        """근거로 쓴 공고보다 나중 학기의 같은 공고. 답이 이미 새것도 근거로 썼으면 없다."""
        terms = [(c, term) for c in cited if (term := term_of(c.title))]
        latest: dict[Name, tuple[Term, Post]] = {}
        for post, term in terms:
            name = _name_of(post.title, term)
            if name and (name not in latest or term > latest[name][0]):
                latest[name] = (term, post)
        for name, (old_term, old) in latest.items():
            later = [
                (term, post)
                for term, post in self._by_name.get(name, ())
                # 학과가 따로 올린 글은 그 학과의 글을 근거로 쓴 답에만 새 공고다
                if term > old_term and post.board in (HEADQUARTERS, old.board)
            ]
            if later:
                new_term, new = max(later, key=lambda x: (x[0], x[1].posted_at))
                mixed = any(term >= new_term for _, term in terms)
                return Renewal(old, new, old_term, new_term, mixed)
        return None


_WEEKDAY = r"(?:\s*\([월화수목금토일]\))?"
# `2026.7.6.~7.10.`, `2026년 8월`. `2026년 2학기`는 달이 아니다
_DATED = re.compile(
    r"(?<!\d)(20\d{2})(?:\s*년\s*(\d{1,2})월|\.\s*(\d{1,2})(?!\d|\s*학기)\.?|-(\d{2})-(?=\d{2}))"
    rf"(?:\s*\d{{1,2}}(?!\d)[일.]?{_WEEKDAY})?"
    rf"(?:\s*[~∼-]\s*(?:\d{{1,2}}(?:\.|월)\s*)?\d{{1,2}}(?!\d)[일.]?{_WEEKDAY})?"
)
_AMENDED = re.compile(
    r"\s*(?:자\s*)?(?:개정|시행|신설|제정)"
)  # 규정을 고친 날은 지난 일정이 아니다
_SAID = re.compile(r"(?<!\d)(\d{1,2})월\s*(\d{1,2})일")
_DAY_ALONE = re.compile(
    r"(?<![\d월~∼-])\d{1,2}일(?=(?:에는?|엔|은)(?![가-힣]))"
)  # `19일은 자연대예요`
_MONTH_PART = re.compile(r"(?<![\d·~∼])\d{1,2}월\s*(?:초|중순|하순|말)")  # `2월·8월 말`은 해마다다
_HOURS = re.compile(r"\d{1,2}:\d{2}\s*[~∼-]\s*\d{1,2}:\d{2}")
_DOTTED = re.compile(r"(?<![\d.,A-Za-z/])(\d{1,2})\.\s?(\d{1,2})(?!\d)")
_SLASHED = re.compile(
    r"(?<![\d./])(\d{1,2})/(\d{1,2})(?=\s*(?:\([월화수목금토일]\)|[~∼]\s*\d{1,2}/\d))"
)
_DAY_ENDS = re.compile(r"\.(?!\d)|\s*\([월화수목금토일]\)")
_RANGE = re.compile(r"\s*[~∼-]\s*(?:(\d{1,2})\.\s?)?(\d{1,2})(?!\d)")
# 평점과 배수도 `3.5`처럼 쓴다
_SCORE_BEFORE = re.compile(r"(?:평점|평균|성적|학점|만점)[^\d]{0,8}$")
_SCORE_AFTER = re.compile(
    r"\s*(?:이상|이하|미만|초과|이면|점|배|%|퍼센트|학점|시간|만|억|원|평|㎡|/)"
)
_SCORE_MAX_MONTH = 4  # 4.5 만점이라 5부터는 평점이 아니다
_EVERY_YEAR = re.compile(r"(?:매년|매해|해마다|매월|매달|매\s?학년도)[^.]{0,12}$")


def _is_day(month: int, day: int) -> bool:
    return 1 <= month <= 12 and 1 <= day <= 31


def _is_dotted_day(text: str, found: re.Match[str]) -> bool:
    """`8.20~21`, `9.14.`, `9.23`은 날짜이고 `3.5`, `4.5~3.8`은 아니다."""
    month, day = int(found[1]), int(found[2])
    before, after = text[: found.start()], text[found.end() :]
    if not _is_day(month, day) or _SCORE_BEFORE.search(before) or _SCORE_AFTER.match(after):
        return False
    if _DAY_ENDS.match(after):
        return True
    if span := _RANGE.match(after):
        end = (int(span[1] or month), int(span[2]))
        return _is_day(*end) and end > (month, day)
    return month > _SCORE_MAX_MONTH and day >= 10


def _has_day(text: str) -> bool:
    """해를 적지 않은 날짜가 있다. `매년 3월 1일`은 늘 같은 날이라 세지 않는다."""
    days = [
        *(m for m in _SAID.finditer(text) if _is_day(int(m[1]), int(m[2]))),
        *(m for m in _SLASHED.finditer(text) if _is_day(int(m[1]), int(m[2]))),
        *_DAY_ALONE.finditer(text),
        *_MONTH_PART.finditer(text),
        *(m for m in _DOTTED.finditer(text) if _is_dotted_day(text, m)),
    ]
    return any(not _EVERY_YEAR.search(text[: m.start()]) for m in days)


_PLANNED = re.compile(r"예정(?:이|입|일|$)")


@dataclass(frozen=True, slots=True)
class _Told:
    """한 줄이 말하는 때."""

    term: bool = False  # 지난 학기나 지난 학년도의 이름
    day: bool = False  # 지난 학기의 날짜
    unsure: bool = False  # 어느 학기의 것인지 모르는 날짜
    ahead: bool = False  # 새 학기의 이름이나 날짜
    planned: bool = False  # 새 공고가 나오기 전에 적어 둔 새 학기의 예정


def _told(line: str, renewal: Renewal) -> _Told:
    text = _plain(line)
    old, new = renewal.old_term, renewal.new_term
    since = Term(old.year - 1, old.season)
    named = [m for m in _TERM.finditer(text) if not _BOUNDARY.match(text, m.end())]
    years = [m for m in _SCHOOL_YEAR.finditer(text) if not _RULE_YEAR.match(text, m.end())]
    term = any(since <= _term(m) < new for m in named) or any(
        old.year - 1 <= int(m[1]) < new.year for m in years
    )
    months = [
        int(m[1]) * 12 + int(m[2] or m[3] or m[4])
        for m in _DATED.finditer(text)
        if not _AMENDED.match(text, m.end())
    ]
    past_month = any(old.first_month - _BEFORE_MONTHS <= m < new.first_month for m in months)
    ahead = (
        any(_term(m) >= new for m in _TERM.finditer(text))
        or any(Term(int(m[1]), 1) >= new for m in _SCHOOL_YEAR.finditer(text))
        or any(m >= new.first_month for m in months)
    )
    bare = _has_day(_DATED.sub(" ", text)) and (term or not ahead)
    # 두 학기의 공고를 함께 쓴 답에서는 학기를 밝히지 않은 날짜가 어느 쪽인지 모른다
    unsure = bare and not term and not past_month and renewal.mixed
    return _Told(
        term=term,
        day=past_month or (bare and not unsure),
        unsure=unsure,
        ahead=ahead,
        planned=ahead and bool(_PLANNED.search(text)),
    )


def is_outdated(text: str, renewal: Renewal) -> bool:
    """지난 학기의 날짜나 학기 이름이 있는 글."""
    told = _told(text, renewal)
    return told.term or told.day or told.unsure


Line = list[list[str | bool]]


def _said(line: Line) -> str:
    return "".join(str(text) for text, _ in line)


def _figure_text(figure: dict[str, Any] | None) -> str:
    """그림은 제목이 학기를 말하고 칸이 날짜를 말한다. 한 줄로 이어서 본다."""
    if not figure:
        return ""
    cells = [
        str(cell)
        for row in figure["rows"]
        for cell in (row if isinstance(row, list) else row.values())
    ]
    return " | ".join([figure.get("title", ""), *cells])


# 앞의 줄이나 오늘을 가리키는 말. 앞의 줄을 접으면 새 공고를 가리키는 말이 된다
_POINTS_BACK = re.compile(
    r"^(?:그|이|위|대신|그리고|다만|단)(?=[\s,])|그때|이때|그날|이날|이번|지금|아직"
    r"|[그이위] (?:기간|날|뒤|학기|일정|표|구간|서류|안내)"
)
_NOW = re.compile(r"이번|지금|아직")


@dataclass(frozen=True, slots=True)
class Folding:
    """새 공고가 나온 답을 어떻게 보일지. 접을 것을 자신 있게 가릴 수 없으면 접지 않는다."""

    shown: bool = True  # 거짓이면 화면은 그대로 두고 다시 볼 답에만 올린다
    past: bool = False  # `지난 학기`를 붙인다
    clean: bool = False  # 옛 날짜를 모두 접었다. 날짜가 지나 저절로 붙는 `지난 학기`를 뗀다
    short: bool = False
    figure: bool = False
    body: frozenset[int] = frozenset()
    steps: int | None = None  # 남길 단계의 수


def _parts(answer: dict[str, Any]) -> tuple[str, str, list[str], list[str], list[str], list[str]]:
    """큰 글씨, 그림, 본문, 단계, 주의, 경우. 화면에 보이는 것만 본다."""
    if shape := answer.get("shape"):
        return (
            shape["short"],
            _figure_text(shape["figure"]),
            [_said(x) for x in shape["points"]],
            [_said(x["text"]) for x in shape["steps"]],
            [_said(x) for x in shape["warn"]],
            [_said(x["then"]) for x in shape["cases"]],
        )
    rest = [*answer["conditions"], answer["how_to"]]
    return answer["conclusion"], "", answer["paragraphs"], [], rest, []


def _may_change(texts: Iterable[str]) -> bool:
    """날짜는 아니지만 새 공고에서 달라질 수 있는 말. 시각과 `지금`이다."""
    return any(_HOURS.search(x) or _NOW.search(x) for x in texts)


def folding_of(answer: dict[str, Any], renewal: Renewal) -> Folding:
    short, figure, body, steps, warn, cases = _parts(answer)
    first = [_told(x, renewal) for x in (short, figure, *body, *steps, *warn, *cases)]
    # 새 학기의 공고도 근거로 썼고, 옛 학기를 말하는 줄이 없으며, 큰 글씨나 그림이 새 학기를
    # 밝힌다. 그러면 학기를 적지 않은 날짜도 새 학기의 것이라, 아직 오지 않은 날일 수 있다
    current = (
        renewal.mixed
        and not any(t.term or t.day for t in first)
        and any(t.ahead for t in first[:2])
    )

    def told(text: str) -> _Told:
        found = _told(text, renewal)
        return replace(found, unsure=False) if current else found

    def may_change(texts: Iterable[str]) -> bool:
        return not current and _may_change(texts)

    main = [told(x) for x in (short, figure, *body, *steps, *warn)]
    beside = [told(x) for x in cases]
    marked = any(t.term or t.day or t.unsure or t.planned for t in main)
    if not marked:
        if any(t.unsure or (t.day and not t.term) for t in beside) or may_change(
            [short, figure, *body, *steps, *warn, *cases]
        ):
            return Folding(past=True)
        # 곁가지로 쓴 공고다. 스스로 학기를 밝힌 경우 한 줄 때문에 답 전체를 옛것으로 보이지 않는다
        return Folding(shown=not any(t.term or t.day for t in beside))
    if (
        any(t.unsure for t in [*main, *beside])
        or any(t.day or t.planned for t in map(told, warn))
        or any(t.day for t in beside)
        or any(t.ahead and (t.term or t.day) for t in main)  # 접으면 새 학기의 날짜도 접힌다
    ):
        return Folding(past=True)

    def goes(text: str) -> bool:
        t = told(text)
        return t.day or t.planned

    gone: set[int] = set()
    for i, text in enumerate(body):
        # `위 서류는 2026학년도 2학기 기준이에요`는 남는 글에 붙은 단서라 따라가지 않는다
        if goes(text) or (i - 1 in gone and _POINTS_BACK.search(text) and not told(text).term):
            gone.add(i)
    kept_steps = [i for i, text in enumerate(steps) if not goes(text)]
    left = [
        *([] if goes(short) else [short]),
        *(text for i, text in enumerate(body) if i not in gone),
        *(steps[i] for i in kept_steps),
        *warn,
    ]
    folds = goes(short) or goes(figure) or bool(gone) or len(kept_steps) < len(steps)
    if not folds:
        return Folding(past=True)
    # 경우와 그림의 `그 뒤`는 제 줄 안의 말을 가리킨다
    if kept_steps != list(range(len(kept_steps))) or any(_POINTS_BACK.search(x) for x in left):
        return Folding(past=True)
    if not goes(figure):
        left.append(figure)
    return Folding(
        past=any(told(x).term for x in left) or may_change([*left, *cases]),
        clean=not current,  # 새 학기의 날짜가 남아 있어, 그날이 지나면 `지난 학기`가 붙어야 한다
        short=goes(short),
        figure=goes(figure),
        body=frozenset(gone),
        steps=len(kept_steps),
    )


def set_aside(answer: dict[str, Any], renewal: Renewal, folding: Folding) -> dict[str, Any]:
    """접기로 한 줄을 화면에 보이는 글에서 빼서 `outdated`로 옮긴 답."""
    lines: list[Line] = []
    figure = None
    gone = folding.body
    shape = answer.get("shape")
    if shape:
        shape = dict(shape)
        body = shape["points"]
        if folding.short:
            lines.append(mark(shape["short"]))
            shape["short"] = ""
        if folding.figure:
            figure, shape["figure"] = shape["figure"], None
        shape["points"] = [x for i, x in enumerate(body) if i not in gone]
        steps = shape["steps"][folding.steps :] if folding.steps is not None else []
        shape["steps"] = shape["steps"][: folding.steps]
        changed: dict[str, Any] = {"shape": shape}
    else:
        rich, steps = dict(answer["rich"]), []
        body = rich["paragraphs"]
        changed = {"rich": rich}
        if folding.short:
            lines.append(rich["conclusion"])
            changed["conclusion"], rich["conclusion"] = "", []
        rich["paragraphs"] = [x for i, x in enumerate(body) if i not in gone]
        changed["paragraphs"] = [x for i, x in enumerate(answer["paragraphs"]) if i not in gone]
    lines += [body[i] for i in sorted(gone)]
    lines += [s["text"] for s in steps]
    # 답을 통째로 옛것으로 보일 때는 새 공고를 본문보다 먼저 보인다
    end = 0 if folding.past and not folding.clean else len(body) - len(gone)
    outdated = {
        "term": renewal.old_term.name,
        "at": min(gone, default=end),
        "figure": figure,
        "lines": lines,
    }
    return {**answer, **changed, "outdated": outdated}
