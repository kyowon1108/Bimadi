"""해마다 돌아오는 공지를 알아본다. 지난 공지의 제목에서 연도와 흔한 말을 떼고 이름만 견준다."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

_BRACKET = re.compile(r"\[[^\]]*\]|【[^】]*】|<[^>]*>|「|」|『|』|▶|★|※")
_ORG_MARK = re.compile(r"\((?:재|사|주|복)\)|재단법인|사단법인|주식회사")
_PAREN = re.compile(r"\([^)]*\)")
_NUMBER = re.compile(
    r"(?:19|20)\d{2}\s*[-~]\s*(?:20)?\d{1,2}(?:학기)?|(?:19|20)\d{2}\s*(?:학년도|년도|년)?"
    r"|'?\d{2}\s*(?:학년도|년도|년)|제?\s*\d+\s*(?:학기|기|회|차)|\d+"
)
_COMMON = re.compile(
    r"신규|선발|모집|신청|안내|공고|공지|추천|계획|접수|교내|교외|학부|대학생|장학생|장학금|장학사업|장학"
    r"|생활비성?|등록금성?|재능계발비|상반기|하반기|학기|학년도|연장|마감|재공지|추가|참가자|참여자|지원자|관련"
    r"|사항|일정|및|대상|기간|위한|에\s*대한|까지"
)
_NOT_WORD = re.compile(r"[\W_]+")
MIN_KEY = 3  # 이보다 짧으면 `국가`처럼 여러 공지가 한데 묶인다
SAME_SEASON_DAYS = 45
SEASON_DRIFT_DAYS = 30


def series_key(title: str) -> str:
    """`2026학년도 문주장학재단 신규장학생 선발 안내`와 2025년 것이 같은 `문주재단`이 된다."""
    text = unicodedata.normalize("NFKC", title or "")
    text = _BRACKET.sub(" ", text)
    text = _PAREN.sub(" ", _ORG_MARK.sub(" ", text))
    text = _NUMBER.sub(" ", text)
    key = _NOT_WORD.sub("", _COMMON.sub(" ", text)).lower()
    if len(key) < MIN_KEY:  # `국가장학금`, `보훈장학금`은 장학금까지가 이름이다
        named = re.search(r"([가-힣]{2,8})장학금", text)
        key = named.group(0) if named and named.group(1) not in {"교내", "교외", "신규"} else ""
    return key


def short_name(title: str) -> str:
    """같은 때 올라온 공지끼리만 견줄 때 쓰는 이름. 두 글자(`운해`)도 버리지 않는다."""
    text = _BRACKET.sub(" ", unicodedata.normalize("NFKC", title or ""))
    text = _PAREN.sub(" ", _ORG_MARK.sub(" ", text))
    return _NOT_WORD.sub("", _COMMON.sub(" ", _NUMBER.sub(" ", text))).lower()


@dataclass(frozen=True, slots=True)
class PastNotice:
    id: str
    title: str
    department: str
    source_url: str
    posted_at: str
    series_key: str
    category: str = ""
    benefit_text: str = ""
    ends_at: str = ""

    @property
    def college(self) -> str:
        """게시판 이름만 남아 있다. 단과대학은 `SourceDirectory`가 그 이름으로 안다."""
        return ""


@dataclass(frozen=True, slots=True)
class Upcoming:
    """해마다 같은 때 올라온 공지. 올해 것은 아직 없다."""

    last: PastNotice
    expected_on: date
    years: tuple[int, ...]
    # 같은 철에 올라온 공고를 해마다 하나씩. 가까운 해가 앞이다
    history: tuple[PastNotice, ...] = ()


# 학교가 해마다 하는 일. 외부 재단과 달리 한 해 쉬는 일이 드물다
_SCHOOL_ROUTINE = re.compile(
    r"국가장학금|국가근로|근로장학|성적우수|프론티어|화도|동해|대응장학|보훈장학|국가고시|학자금대출"
    r"|생활비대출|기숙사|생활관|교환학생|계절|다전공|복수전공|세부전공|전과|학과진입|주전공"
    r"|졸업(?:연기|사정|시험|논문)|조기졸업|종합시험|외국어시험|현장실습|재입학|수강신청|교직"
)
# 신청을 받는 글이 아니라 끝난 일을 알리는 글
_AFTERWARD = re.compile(
    r"결과|합격|명단|지급|발표|확정|수기|인터뷰|취소|변경|연기\s*안내|연장|수정|설문|만족도|설명회|미선택"
    # `후기 졸업연기`, `(후기) 장학생`의 후기는 학기다
    r"|(?<!학년도 )(?<!학년도)후기(?!\s*(?:\(|\)|청소년|졸업|학위|대학원|신\())"
)


def is_afterward(title: str) -> bool:
    return bool(_AFTERWARD.search(title))


# 끝난 일이나 곁일을 알리는 말. `변경`, `연장`, `추가`는 신청을 받는 글에도 붙어 넣지 않는다
_DONE = re.compile(
    r"결과|명단|지급(?!\s*제외)|발표(?!\s*(?:대회|회|잘|자료))|확정(?!형)|당첨|수상자"
    r"|선정(?:자|팀|\s+(?:안내|공지)| 안내| 공지)|선발자\s*(?:안내|공지)|합격자?\s*안내|취소"
    r"|연기\s*안내|만족도|설문(?!조사원)|설명회|미선택|면접\s*(?:전형|일정|대상)|오리엔테이션"
    r"|사전\s*교육(?!생)"
    r"|(?:수강|참여|이용|체험|활동|합격)\s*(?:후기|수기)|후기\s*(?:모음|공유)"
)
# 그 뒤에 이 말이 다시 나오면 신청을 받는 글이다. `선발 결과 및 추가모집`
_CALL = re.compile(
    r"(?<!이의)신청(?!자)|모집(?!단위)|공모|접수|선발(?!자)|추천|지원(?!자)|참여\s*(?:안내|학생)"
)
_ASIDE = re.compile(
    r"\((?![^()]*취소)[^()]*\)"
)  # `(장학금 지급)`, `(신청자 대상)`. `(취소)`는 남긴다
_AND_BRIEFING = re.compile(r"(?:및|&)\s*(?:[\w·.-]+\s+)?[\w·.-]*설명회")  # `모집 및 사업설명회`


def is_call(title: str) -> bool:
    """신청을 받는 글인가. 올해 공지가 왔는지는 이것으로 본다. 지급 안내는 온 것이 아니다."""
    title = _AND_BRIEFING.sub(" ", _ASIDE.sub(" ", title))
    done = [found.end() for found in _DONE.finditer(title)]
    return not done or bool(_CALL.search(title, done[-1]))


# 제목에 적힌 학기와 차수. 이름은 같아도 이것이 다르면 다른 회차의 글이다
_SEMESTER = re.compile(r"(?<!\d)20\d{2}-([12])(?!\d)|([12])\s*학기|(동계|겨울)|(하계|여름)")
_HALF = re.compile(r"(상반기)|(하반기)")
_NTH = re.compile(r"(?<!\d)([1-4])\s*차(?!\s*(?:산업|전지|원))")
_GRADUATING = re.compile(r"학년도\s*([전후]기)|([전후]기)\s*\(\s*20")  # `전기공학`은 아니다
# 읽는 사람이 다르다. 한쪽에만 적혀 있어도 다른 글이다
_FOREIGN = re.compile(r"외국인|유학생|(?i:international|foreign)")


def _marked(title: str) -> tuple[str, str, str, str]:
    semester, half, nth = _SEMESTER.search(title), _HALF.search(title), _NTH.search(title)
    said = ""
    if semester:
        year_half, term, winter, summer = semester.groups()
        said = year_half or term or ("동계" if winter else "하계" if summer else "")
    graduating = _GRADUATING.search(title)
    return (
        said,
        half[0] if half else "",
        nth[1] if nth else "",
        next(g for g in graduating.groups() if g) if graduating else "",
    )


def differs(title: str, other: str) -> bool:
    """두 제목이 다른 학기, 차수, 대상의 글이다. 학기와 차수는 둘 다 적었을 때만 견준다."""
    if bool(_FOREIGN.search(title)) != bool(_FOREIGN.search(other)):
        return True
    return any(a and b and a != b for a, b in zip(_marked(title), _marked(other), strict=True))


def _pairs(key: str) -> set[str]:
    return {key[i : i + 2] for i in range(len(key) - 1)}


def same_name(a: str, b: str) -> bool:
    """해마다 조금씩 달라지는 이름을 같은 것으로 본다. `조기졸업`과 `후기조기졸업`."""
    if a == b:
        return True
    if min(len(a), len(b)) >= 4 and (a in b or b in a):
        return True
    x, y = _pairs(a), _pairs(b)
    return bool(x and y) and 2 * len(x & y) / (len(x) + len(y)) >= 0.75


class NameIndex:
    """이름 수천 개에서 `same_name`인 것을 찾는다. 두 글자씩 겹치는 이름만 견준다."""

    def __init__(self, names: Iterable[str]) -> None:
        self._size: dict[str, int] = {}
        self._holders: defaultdict[str, list[str]] = defaultdict(list)
        for name in dict.fromkeys(names):
            pairs = _pairs(name)
            self._size[name] = len(pairs)
            for pair in pairs:
                self._holders[pair].append(name)
        self._known: dict[str, frozenset[str]] = {}

    def same(self, name: str) -> frozenset[str]:
        if name not in self._known:
            pairs = _pairs(name)
            shared = Counter(other for pair in pairs for other in self._holders.get(pair, ()))
            self._known[name] = frozenset(
                other
                for other, count in shared.items()
                # 한쪽이 다른 쪽에 들어 있으면 짧은 쪽이 모두 겹친다. 나머지는 3/4 넘게 겹쳐야 한다
                if (
                    count == min(len(pairs), self._size[other])
                    or 2 * count >= 0.75 * (len(pairs) + self._size[other])
                )
                and same_name(name, other)
            ) | ({name} if name in self._size else set())
        return self._known[name]


def _day(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def part_of_month_end(day: date) -> date:
    """초순, 중순, 하순이 끝나는 날. 화면에 적은 때가 지난 예상은 보이지 않게 한다."""
    if day.day <= 20:
        return day.replace(day=10 if day.day <= 10 else 20)
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _next_year(day: date) -> date:
    try:
        return day.replace(year=day.year + 1)
    except ValueError:  # 2월 29일
        return day.replace(year=day.year + 1, day=28)


def forecast(
    past: Iterable[PastNotice],
    live_titles: Iterable[tuple[str, str]],
    today: date,
    *,
    ahead_days: int = 60,
) -> list[Upcoming]:
    """믿을 만한 것만 고른다.

    학교가 해마다 하는 일은 두 해 이어서, 나머지는 세 해 이어서 같은 철에 올라왔어야 한다.
    2024~2026년을 달마다 되짚어 보니(2026-12-29) 학교가 하는 일은 109건 가운데 93건,
    나머지는 180건 가운데 128건이 예상일 앞 45일에서 뒤 60일 사이에 올라왔다.
    """
    dated = [
        (day, n, is_call(n.title)) for n in past if n.series_key and (day := _day(n.posted_at))
    ]
    # 예상의 근거는 신청을 받는 글이다. 면접 안내를 근거로 두면 올라와도 알릴 것이 없다
    rows = [(day, n) for day, n, call in dated if call and not _AFTERWARD.search(n.title)]
    posts: defaultdict[str, list[tuple[date, PastNotice]]] = defaultdict(list)
    for day, n in rows:
        posts[n.series_key].append((day, n))
    # 올해 것이 왔는지는 신청을 받는 글로만 본다. 지난 공지와 지금 공지를 같은 기준으로 거른다
    called: defaultdict[str, list[tuple[date, str]]] = defaultdict(list)
    for day, n, call in dated:
        if call:
            called[n.series_key].append((day, n.title))
    for title, at in live_titles:
        if is_call(title) and (came := _day(at)) and (key := series_key(title)):
            called[key].append((came, title))
    names = NameIndex([*posts, *called])
    found: list[Upcoming] = []
    last_day = today + timedelta(days=ahead_days)
    for day, notice in sorted(rows, key=lambda r: r[0]):
        expected = _next_year(day)
        if expected > last_day or part_of_month_end(expected) < today:  # `12월 중순`이 지났다
            continue
        key = notice.series_key
        alike = names.same(key)
        if any(u.last.series_key in alike for u in found):
            continue
        same = [post for k in alike for post in posts.get(k, ())]
        if any(
            abs((came - expected).days) <= SAME_SEASON_DAYS and not differs(notice.title, title)
            for k in alike
            for came, title in called.get(k, ())
        ):
            continue  # 올해 공지가 이미 올라왔다
        back: dict[int, PastNotice] = {}
        for n in range(1, 6):
            that_day = day - timedelta(days=365 * n)
            # `same`의 차례는 켤 때마다 다르다(`alike`는 집합). 가까움이 같으면 이름, 번호로 고른다
            near = [
                (abs((that_day - d).days), post.series_key != key, post.id, post)
                for d, post in same
            ]
            near = [one for one in near if one[0] <= SEASON_DRIFT_DAYS]
            if near:
                back[n] = min(near, key=lambda one: one[:3])[3]
        routine = bool(_SCHOOL_ROUTINE.search(notice.title))
        if not ({1} if routine else {1, 2}) <= back.keys():
            continue
        years = tuple(sorted({day.year} | {day.year - n for n in back}, reverse=True))
        found.append(Upcoming(notice, expected, years, (notice, *back.values())))
    found.sort(key=lambda u: u.expected_on)
    return found
