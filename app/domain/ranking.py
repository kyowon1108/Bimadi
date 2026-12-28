"""맞춤 공지 점수 산출, 하드 필터, 중복 병합 도메인 서비스."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from app.domain.departments import COLLEGE_OF_DEPARTMENT, COLLEGES_AND_DEPARTMENTS
from app.domain.eligibility import Fit
from app.domain.notice import MergedSourceRef, Notice, NoticePurpose
from app.domain.search.index import Place
from app.domain.series import short_name
from app.domain.sources import is_for_one_group
from app.domain.student import StudentProfile

_LEADING_PREFIX_RE = re.compile(r"^\s*\[([^\]]{1,30})\]\s*")
_DISTINGUISHING_PREFIX_RE = re.compile(
    r"^(?:\d+\s*(?:차|기|학기|학년)|추가|재공고|정정|변경|취소|연장|합격|결과)(?:\b|\s|$)"
)
_DAY_RE = re.compile(
    r"(?:20\d\d\s*[.년]\s*)?(\d{1,2})\s*[./월]\s*(\d{1,2})(?!\d)\s*(?:일|\.)?"
    r"(?:\s*[~∼-]\s*(\d{1,2})(?!\d|\s*[./월:시])\s*일?)?"
)
_WEEKDAY_RE = re.compile(r"(?<=[\d일.])\s*\([월화수목금토일]\)")
_PRIZE_RE = re.compile(r"\d[\d,]*(?=\s*만\s*원)")
_PAREN_RE = re.compile(r"\(([^()]*)\)")
# 날짜를 뗀 괄호에 이것만 남으면 괄호째 뗀다. 대상, 차수, 시각이 남으면 다른 공지일 수 있다
_NOTHING_LEFT_RE = re.compile(
    r"(?:[\s~∼.,/·-]|까지|마감|[월화수목금토일](?![가-힣])"
    r"|(?:총\s*)?(?:(?:상금|장학금|지원금)\s*)?(?:최대\s*)?\d[\d,]*\s*만\s*원)*"
)
_PAREN_TRANSLATE = str.maketrans({"（": "(", "）": ")"})
_NON_KEY_CHARS = re.compile(r"[^\w가-힣()\[\]]|_")
_TAG_RE = re.compile(r"\[([^\]]{1,40})\]|【([^】]{1,40})】")
_APART_RE = re.compile(r"[/·ㆍ,]")
# 글의 갈래만 말하는 머리말. 무엇의 공지인지는 말하지 않는다
_KIND_OF_POST = re.compile(
    r"(?:일반|공지(?:사항)?|안내|홍보|장학|학사|취업|국제|행사|특강|비교과|교내|교외|필독|중요|긴급|알림"
    r"|모집|기타|학부|대학원|졸업|등록|입학|마감|채용|인턴|대회|교육|봉사|진로|외부(?:기관)?|D-?\d+"
    r"|대학혁신(?:지원)?\s*사업|.*(?:팀|처|사업단))"  # 같은 글에 부서마다 제 이름을 단다
)
# 머리말을 떼면 이름이 남지 않는 제목. `[자율주행챌린지 2027] 참가자 모집`
_NAMELESS = re.compile(r"(?:참가자|참여자|참가팀|교육생|수강생|신청|모집|선발|안내|공고|및|\W)*")
_OURS = frozenset(COLLEGES_AND_DEPARTMENTS) | frozenset(COLLEGE_OF_DEPARTMENT)
_ONLY_A_NOTICE = re.compile(r"(?<=모집|선발|신청)(?:안내|공고)$")


def normalize_title_key(title: str) -> str:
    """중복 공지 판별용 정규화 키. 머리말 [부서명]만 떼고 괄호 안 내용까지 비교한다."""
    rest = (title or "").strip().lower()
    while True:
        match = _LEADING_PREFIX_RE.match(rest)
        if not match:
            break
        tag = match.group(1).strip()
        after = rest[match.end() :].strip()
        if not after or _DISTINGUISHING_PREFIX_RE.search(tag):
            break
        rest = after
    normalized = rest.translate(_PAREN_TRANSLATE)
    cleaned = _NON_KEY_CHARS.sub("", normalized)
    return cleaned[:120]


def _squeezed(text: str) -> str:
    return re.sub(r"[\W_]", "", text).lower()


def _merge_key(title: str) -> str:
    """사본을 찾는 이름. 머리말을 떼어 이름이 남지 않으면 머리말이 이름이다."""
    found = _TAG_RE.search(title)
    if found and _NAMELESS.fullmatch(_TAG_RE.sub("", title)):
        title = _TAG_RE.sub(lambda m: f" {m[1] or m[2]} ", title)
    return _ONLY_A_NOTICE.sub("", normalize_title_key(title))


def _tags(notice: Notice) -> list[str]:
    said = (m[1] or m[2] for m in _TAG_RE.finditer(notice.title))
    return [part.strip() for tag in said for part in _APART_RE.split(tag)]


def _named_in_tags(notice: Notice) -> frozenset[str]:
    """머리말에 적힌 회사, 기관, 대상. 글의 갈래와 올린 곳, 우리 학교 학과의 이름은 뺀다."""
    where = _squeezed(notice.department)
    names = (
        _squeezed(tag)
        for tag in _tags(notice)
        if not _KIND_OF_POST.fullmatch(tag) and tag not in _OURS
    )
    return frozenset(name for name in names if name and name not in where)


def _for_two_groups(a: Notice, b: Notice) -> bool:
    """학부생과 대학원생에게 따로 쓴 글이거나, 두 학과가 저마다 다른 마감을 적은 글인가."""
    one, other = set(_tags(a)), set(_tags(b))
    for x, y in ((one - other, other - one), (other - one, one - other)):
        if "학부" in x and "대학원" in y:
            return True
    ours, theirs = one & _OURS, other & _OURS
    if not ours or not theirs or ours & theirs:
        return False
    days = [sorted(d.ends_at[:10] for d in n.actionable_deadlines()) for n in (a, b)]
    return days[0] != days[1]


def _tell_apart(one: Iterable[Notice], other: Iterable[Notice]) -> bool:
    """`[현대건설/신입채용]`과 `[현대건설/외국인 전형]`처럼 머리말만 다른 두 공지인가.

    두 쪽 모두 상대에게 없는 이름을 달고 있을 때만 그렇다. 한쪽에만 있으면 옮긴 곳이 붙인 것이다.
    """

    def only_in(mine: list[Notice], theirs: list[Notice]) -> bool:
        said = " ".join(_squeezed(_TAG_RE.sub(" ", n.title)) for n in theirs)
        tags = {_squeezed(tag) for n in theirs for tag in _tags(n)} - {""}

        def is_said(name: str) -> bool:
            """`KT`와 `KT DS`는 다른 회사고, `(재)운해재단`과 `운해재단`은 같은 곳이다."""
            return name in said or any(t.endswith(name) or name.endswith(t) for t in tags)

        return any(not is_said(name) for n in mine for name in _named_in_tags(n))

    a, b = list(one), list(other)
    if any(_for_two_groups(x, y) for x in a for y in b):
        return True
    return only_in(a, b) and only_in(b, a)


def _without_days(title: str) -> tuple[str, frozenset[str], frozenset[str]]:
    """제목 끝의 `(~12/29)`, `(11/26, 목)`을 뗀 이름과 그 날짜, 금액. 한쪽에만 적은 것이 많다."""
    days: set[str] = set()
    prizes: set[str] = set()
    plain = _WEEKDAY_RE.sub("", title.translate(_PAREN_TRANSLATE))

    def drop(m: re.Match[str]) -> str:
        found = _DAY_RE.findall(m[1])
        if not found:
            return m[0]
        for month, day, last in found:
            days.add(f"{int(month)}-{int(day)}")
            if last:
                days.add(f"{int(month)}-{int(last)}")
        rest = _DAY_RE.sub(" ", m[1])
        if not _NOTHING_LEFT_RE.fullmatch(rest):
            return f"({rest})"
        prizes.update(x.replace(",", "") for x in _PRIZE_RE.findall(rest))
        return " "

    return _PAREN_RE.sub(drop, plain), frozenset(days), frozenset(prizes)


def _parse_iso_date(raw: str) -> date | None:
    try:
        return datetime.strptime(raw[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


@dataclass(frozen=True, slots=True)
class RankedNotice:
    notice: Notice
    score: float
    bucket: str  # urgent | upcoming | more
    closed: bool = False
    dday: int | None = None
    place: int = 0


def _bucket(dday: int | None, closed: bool) -> str:
    if closed or dday is None or not 0 <= dday <= 14:
        return "more"
    return "urgent" if dday <= 3 else "upcoming"


def _relevance(notice: Notice, found: Mapping[str, float]) -> float:
    """합쳐진 공지는 어느 하나라도 검색에 걸리면 된다."""
    ids = (notice.id, *(s.notice_id for s in notice.merged_sources))
    return max(found.get(i, 0.0) for i in ids)


def _place_of(notice: Notice, places: Mapping[str, Place] | None) -> int:
    if not places:
        return 0
    ids = (notice.id, *(s.notice_id for s in notice.merged_sources))
    return max((int(places[i]) for i in ids if i in places), default=0)


_AFTERWARD = re.compile(r"지급|결과|합격|선정자|명단|발표|후기|수기")
_ASKS = re.compile(r"신청|모집|접수|선발|추천|공모|참가|대회|경진")
_FEW = re.compile(r"(?:외국인|유학생)(?!.*(?:제외|포함|무관|가능))")


def _aside(title: str) -> int:
    """신청할 것이 아니거나 일부에게만 해당하는 글. 비슷하게 맞으면 뒤에 둔다."""
    if _AFTERWARD.search(title) and not _ASKS.search(title):
        return 2
    return 1 if _FEW.search(title) else 0


def _band(score: float, best: float) -> int:
    """가장 잘 맞는 것과 견준 단계. 같은 단계 안에서만 학과와 마감을 따진다."""
    share = score / best if best else 0.0
    return 0 if share >= 0.75 else 1 if share >= 0.45 else 2


_WHO = re.compile(
    r"대학원|학부|석사|박사|신입|편입|재학|휴학|졸업|\d+\s*(?:유형|차|기)|[가-힣A-Z]\s*유형"
)


class NoticeDeduplicator:
    """여러 학과·본부 게시판에 중복 게시된 공지를 대표 1장으로 병합한다."""

    def merge(
        self,
        notices: list[Notice],
        student: StudentProfile | None = None,
        now: datetime | None = None,
    ) -> list[Notice]:
        """`now`를 주면 열린 사본을 대표로 삼는다. 다시 올린 글이 끝난 옛 글에 묻히지 않는다.

        `student`를 주면 그 학생의 학과가 올린 사본이 먼저다. 다른 학과의 사본은 맨 뒤다.
        """
        mine = student.departments if student else ()

        def standing(n: Notice) -> tuple[bool, bool]:
            # 마감이 빠진 사본을 앞에 두지 않는다
            return not n.actionable_deadlines(), now is not None and n.is_closed(now)

        def nearness(n: Notice) -> int:
            """단과대학 게시판의 `[경영학부]` 글은 경영학부 학생에게 학과 글이다."""
            if n.department in mine:
                return mine.index(n.department)
            return len(mine) + (not n.is_from(student))

        groups: dict[str, list[Notice]] = {}
        order: list[str] = []
        same_title: dict[str, list[tuple[str, set[str], set[str]]]] = {}

        for item in notices:
            title, days, prizes = _without_days(item.title)
            key = _merge_key(title)
            if len(key) < 6:
                key = f"id:{item.id}"
            posted = _parse_iso_date(item.posted_at)
            for group_key, group_days, group_prizes in same_title.setdefault(key, []):
                rep = _parse_iso_date(groups[group_key][0].posted_at)
                near = posted is None or rep is None or abs((posted - rep).days) <= 14
                if (
                    near
                    and (not days or not group_days or days == group_days)
                    and (not prizes or not group_prizes or prizes == group_prizes)
                    and not _tell_apart(groups[group_key], [item])
                ):
                    groups[group_key].append(item)
                    group_days |= days
                    group_prizes |= prizes
                    break
            else:
                unique_key = key if key not in groups else f"{key}:{item.id}"
                groups[unique_key] = [item]
                order.append(unique_key)
                same_title[key].append((unique_key, set(days), set(prizes)))

        order = self._join_same_program(groups, order)
        merged: list[Notice] = []
        for group_key in order:
            cluster = groups[group_key]
            if len(cluster) == 1:
                merged.append(cluster[0])
                continue
            cluster.sort(
                key=lambda n: (
                    standing(n),
                    nearness(n),
                    0 if any(d.is_dept_priority for d in n.deadlines) else 1,
                    is_for_one_group(n),
                    -len(n.actionable_deadlines()),
                    -len(n.attachments),
                    n.posted_at,
                )
            )
            if now is not None and cluster[0].is_closed(now):
                again = self._posted_again(cluster, now)
                cluster.sort(key=lambda n: n is not again)
            primary = cluster[0]
            existing_ids = {s.notice_id for s in primary.merged_sources}
            extra_refs = list(primary.merged_sources)
            for other in cluster[1:]:
                if other.id not in existing_ids:
                    extra_refs.append(
                        MergedSourceRef(
                            notice_id=other.id,
                            board_label=other.board_label,
                            title=other.title,
                            source_url=other.source_url,
                            posted_at=other.posted_at,
                        )
                    )
                    existing_ids.add(other.id)
            merged.append(replace(primary, merged_sources=tuple(extra_refs)))
        return merged

    @staticmethod
    def _posted_again(cluster: list[Notice], now: datetime) -> Notice:
        """대표가 끝났을 때, 끝난 뒤에 날짜 없이 다시 올린 글이 있으면 그것을 대표로 한다."""
        over = cluster[0]
        last = max((d.ends_at[:10] for d in over.settled_deadlines()), default="")
        if over.eligibility.ended_quote and over.posted_at:
            # 마감일보다 먼저 끝났다. 며칠 안에 올라온 것은 다른 게시판에 옮겨 적은 같은 글이다
            copied_until = date.fromisoformat(over.posted_at[:10]) + timedelta(days=7)
            last = copied_until.isoformat()
        later = [n for n in cluster if not n.is_closed(now) and n.posted_at[:10] > last]
        return max(later, key=lambda n: n.posted_at, default=over)

    @staticmethod
    def _join_same_program(groups: dict[str, list[Notice]], order: list[str]) -> list[str]:
        """제목만 조금 다르게 옮겨 적은 공지를 합친다. 대상이나 유형이 하나라도 다르면 따로 둔다."""
        seen: dict[tuple[object, ...], list[str]] = {}
        kept: list[str] = []

        def joined(same: tuple[object, ...], key: str) -> bool:
            """같은 이름의 앞선 묶음 가운데 다른 공지가 아닌 것에 붙인다."""
            for earlier in seen.setdefault(same, []):
                if not _tell_apart(groups[earlier], groups[key]):
                    groups[earlier].extend(groups[key])
                    return True
            seen[same].append(key)
            return False

        for key in order:
            head = groups[key][0]
            name = short_name(head.title)
            amount = "".join(re.findall(r"\d+", head.benefit_text))
            days = tuple(sorted(d.ends_at[:10] for d in head.actionable_deadlines()))
            who = tuple(sorted(_WHO.findall(head.title)))
            same: tuple[object, ...] = ()
            if not amount and days:
                # 금액이 없으면 이름이 길고 마감까지 같을 때만 합친다
                plain = re.sub(r"참여|학생|대학교?", "", name)
                same = ("plain", plain, who, days) if len(plain) >= 8 else ()
            elif len(name) >= 3 and days:
                elig = head.eligibility
                same = (name, who, amount, days, elig.grades, elig.grad_only, elig.departments)
            if not same or not joined(same, key):
                kept.append(key)
        return kept


class NoticeRanker:
    """학생 프로필 기반 하드 필터 + 긴급도 버킷 + 적합도 점수 정렬."""

    def __init__(self, deduplicator: NoticeDeduplicator | None = None) -> None:
        self._deduplicator = deduplicator or NoticeDeduplicator()

    def rank(
        self,
        notices: list[Notice],
        profile: StudentProfile | None,
        now: datetime,
        *,
        purpose: NoticePurpose | None = None,
        found: Mapping[str, float] | None = None,
        places: Mapping[str, Place] | None = None,
        everyone: bool = False,
        include_closed: bool = False,
        sort_by: str = "custom",
    ) -> list[RankedNotice]:
        """`found`는 검색에 걸린 공지와 점수. `everyone`이면 자격이 안 맞는 공지도 준다."""
        searching = found is not None
        if not (everyone or searching):
            # 합치기 전에 뺀다. 자격이 다르게 적힌 사본이 대표가 되어 맞는 글까지 가리지 않게 한다
            today = now.date()
            notices = [n for n in notices if not profile or n.fit(profile, today) is not Fit.NO]
        if purpose is not None:
            notices = [n for n in notices if n.purpose == purpose]
        deduped = self._deduplicator.merge(notices, profile, now)
        results: list[RankedNotice] = []
        for notice in deduped:
            relevance = _relevance(notice, found) if found is not None else 0.0
            if searching and not relevance:
                continue
            closed = notice.is_closed(now)
            if closed and not include_closed and not searching:
                continue
            score = relevance if searching else self._score(notice, profile, now, closed)
            dday = notice.dday_value(notice.primary_deadline_for(now, profile), now)
            place = _place_of(notice, places) if searching else 0
            results.append(RankedNotice(notice, score, _bucket(dday, closed), closed, dday, place))

        return self._sorted(results, profile, sort_by)

    @staticmethod
    def _sorted(
        results: list[RankedNotice], profile: StudentProfile | None, sort_by: str
    ) -> list[RankedNotice]:
        """끝난 공지는 어느 정렬에서든 뒤에 둔다. 검색이 아니면 최근 것부터다."""
        newest = sorted(results, key=lambda r: r.notice.posted_at, reverse=True)
        still_open = [r for r in newest if not r.closed]
        ended = [r for r in newest if r.closed]
        if sort_by == "match":
            best = max((r.score for r in results), default=0.0)

            def by_match(r: RankedNotice) -> tuple[object, ...]:
                # 맞은 자리(제목, 조건, 스침)가 먼저고, 같은 자리 안에서 학과와 마감을 따진다
                mine, aside = r.notice.is_from(profile), _aside(r.notice.title)
                return -r.place, _band(r.score, best), not mine, aside, r.dday is None, -r.score

            # 본문에 스치기만 한 글은 제목이나 조건에 맞는 끝난 공지보다도 뒤에 둔다
            named = [r for r in newest if r.place >= Place.IN_CONDITIONS]
            passing = [r for r in newest if r.place < Place.IN_CONDITIONS]
            return [
                r
                for group in (named, passing)
                for r in sorted(group, key=lambda r: (r.closed, *by_match(r)))
            ]
        if sort_by == "deadline":
            still_open.sort(key=lambda r: (r.dday is None, r.dday or 0, -r.score))
        elif sort_by == "custom":
            order = {"urgent": 0, "upcoming": 1, "more": 2}
            still_open.sort(
                key=lambda r: (
                    order[r.bucket],
                    r.dday if r.bucket == "urgent" and r.dday is not None else -r.score,
                    -r.score,
                )
            )
        return still_open + ended

    def _score(
        self, notice: Notice, profile: StudentProfile | None, now: datetime, closed: bool
    ) -> float:
        score = 0.0
        if profile is not None:
            if notice.department in profile.departments:
                score += 40.0
            elif notice.college and notice.college in profile.colleges:
                score += 25.0
            if notice.purpose in profile.purposes:
                score += 20.0

        actionable = notice.actionable_deadlines()
        if actionable:
            score += 15.0
            if any(d.is_dept_priority for d in actionable):
                score += 10.0
        if notice.attachments:
            score += 4.0

        posted = _parse_iso_date(notice.posted_at)
        if posted is not None:
            age_days = (now.date() - posted).days
            if 0 <= age_days <= 2:
                score += 12.0
            elif 0 <= age_days <= 7:
                score += 6.0

        if notice.is_pinned and not closed:
            score += 5.0
        if not notice.is_sample:
            score += 3.0
        if closed:
            score -= 50.0
        return score
