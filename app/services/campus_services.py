"""핵심 비즈니스 유스케이스 서비스 클래스 모음."""

from __future__ import annotations

import secrets
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from app.adapters.auth.kakao_oauth import (
    SESSION_SECONDS,
    KakaoOAuthAdapter,
    SessionTokenCodec,
)
from app.domain.deadline_audience import leaves_out_college
from app.domain.deadline_label import distinct_labels
from app.domain.deadline_text import one_day_window
from app.domain.departments import COLLEGE_OF_DEPARTMENT, COLLEGES_AND_DEPARTMENTS
from app.domain.notice import DeadlineSpec, Notice, NoticePurpose, has_ended
from app.domain.notice_audience import is_for_most_students, is_for_staff
from app.domain.plain_words import undot
from app.domain.ranking import NoticeDeduplicator, NoticeRanker, normalize_title_key
from app.domain.recommend import NoticeVectors, shared_interest
from app.domain.reminder import last_day
from app.domain.search import Lexicon
from app.domain.sources import (
    NoticeScope,
    SourceDirectory,
    is_for_one_group,
    is_open_to_undergraduates,
    names_for,
)
from app.domain.student import (
    UNPICKED,
    BookmarkItem,
    PickedDeadline,
    StudentProfile,
    end_key,
)
from app.domain.terms import is_current
from app.ports.holidays import HolidayCalendar
from app.ports.repositories import (
    BookmarkRepository,
    CampusInfoRepository,
    NoticeRepository,
    StudentRepository,
)
from app.services.kept_fresh import KeptFresh
from app.services.notice_copies import NoticeCopies
from app.services.search_service import CampusSearch

KST = ZoneInfo("Asia/Seoul")


def _now_kst() -> datetime:
    return datetime.now(KST).replace(tzinfo=None)


SNAPSHOT_REST_S = 5.0
DEFAULT_NICKNAME = "광운 학우"
NICKNAME_LIMIT = 10


def _clean_nickname(raw: str) -> str:
    """줄바꿈과 보이지 않는 글자를 빼고 열 글자까지만 둔다."""
    visible = "".join(ch if ch.isprintable() else " " for ch in raw or "")
    return " ".join(visible.split())[:NICKNAME_LIMIT].strip()


GUEST_KEEP_DAYS = 31  # 로그인 쿠키가 30일이라 그 뒤에는 본인도 다시 열 수 없다
DAY_SECONDS = 24 * 60 * 60
MEMBER_KEEP_DAYS = 365


# KW Campus가 부르는 공지 분류
_LINK_PURPOSES = {"장학": NoticePurpose.MONEY, "국제": NoticePurpose.GLOBAL}


def _first_reason(mine: tuple[str, str], otherwise: tuple[str, str]) -> tuple[str, str]:
    """학년만 맞는 것보다 찜한 공지와 비슷한 것이 먼저다."""
    return mine if mine[0] == "mine" or not otherwise[0] else otherwise


_PENDING = "kakao-join:"  # 가입을 기다리는 표시. 로그인 쿠키의 학생 번호와 겹치지 않는다
PENDING_SECONDS = 600


class NeedsTerms(Exception):
    """카카오로 처음 왔고 아직 약관에 동의하지 않았다. 동의하기 전에는 아무것도 저장하지 않는다."""

    def __init__(self, pending: str) -> None:
        super().__init__("약관 동의가 필요하다")
        self.pending = pending


class HandsOver(Protocol):
    """손님으로 저장한 것을 로그인한 계정으로 옮긴다."""

    def hand_over(self, from_student: str, to_student: str) -> None: ...


class AuthService:
    """카카오 OAuth 2.0 및 로컬 프로필 세션 관리."""

    def __init__(
        self,
        student_repo: StudentRepository,
        kakao: KakaoOAuthAdapter,
        codec: SessionTokenCodec,
        bookmark_repo: BookmarkRepository,
        copies: NoticeCopies,
        kept: Sequence[HandsOver] = (),
        on_merge: Callable[[StudentProfile], None] = lambda _: None,
    ) -> None:
        self._students = student_repo
        self._kept = kept
        self._on_merge = on_merge  # 모두 옮긴 뒤에 맞출 것이 있으면 부른다
        self._bookmarks = bookmark_repo
        self._copies = copies
        self._kakao = kakao
        self._codec = codec

    @property
    def kakao_configured(self) -> bool:
        return self._kakao.configured

    def get_authorize_url(self, state: str, redirect_uri: str) -> str:
        return self._kakao.build_authorize_url(state, redirect_uri)

    def login_with_kakao_code(
        self, code: str, redirect_uri: str, guest: StudentProfile | None = None
    ) -> tuple[StudentProfile, str]:
        """카카오로 로그인한다. 처음 온 사람이 아직 약관에 동의하지 않았으면 NeedsTerms를 던진다."""
        kakao_id, nickname = self._kakao.exchange_code_and_fetch_profile(code, redirect_uri)
        agreed = guest is not None and not guest.kakao_id and guest.has_agreed
        if not agreed and self._students.get_by_kakao_id(kakao_id) is None:
            raise NeedsTerms(self._codec.sign(f"{_PENDING}{kakao_id}:{nickname}", PENDING_SECONDS))
        return self._enter(kakao_id, nickname, guest)

    def join_with_kakao(
        self, pending: str | None, terms_version: str, guest: StudentProfile | None = None
    ) -> tuple[StudentProfile, str] | None:
        """약관에 동의한 뒤 가입을 마친다. 기다리던 가입이 없거나 동의한 약관이 옛 판이면 None."""
        waiting = self._codec.verify(pending) or ""
        if not waiting.startswith(_PENDING) or not is_current(terms_version):
            return None
        kakao_id, _, nickname = waiting.removeprefix(_PENDING).partition(":")
        profile, token = self._enter(kakao_id, nickname, guest)
        return self.agree(profile, terms_version), token

    def agree(self, profile: StudentProfile, terms_version: str) -> StudentProfile:
        """동의한 약관의 판과 때를 적는다. 화면에 보인 약관이 옛 판이면 적지 않는다."""
        if is_current(terms_version) and not profile.has_agreed:
            profile.terms_version = terms_version
            profile.terms_agreed_at = datetime.now(UTC).isoformat(timespec="seconds")
            self._students.save(profile)
        return profile

    def _enter(
        self, kakao_id: str, nickname: str, guest: StudentProfile | None
    ) -> tuple[StudentProfile, str]:
        """계정을 열거나 만든다. 이 기기에서 손님으로 쓰던 정보는 계정으로 합친다."""
        if guest is not None and guest.kakao_id:
            guest = None  # 다른 계정으로 로그인한 상태였다. 남의 정보를 옮기지 않는다
        profile = self._students.get_by_kakao_id(kakao_id)
        if profile is None:
            # 늘 새 번호로 만든다. 손님 때의 쿠키를 가진 다른 사람이 계정을 열지 못하게 한다
            profile = StudentProfile(id=f"stu-{secrets.token_hex(8)}", kakao_id=kakao_id)
            if guest is not None:
                profile.nickname = guest.nickname
            self._students.save(profile)
        if guest is not None:
            self._merge_guest(profile, guest)
        profile.auth_mode = "kakao"
        if nickname and profile.nickname in {"", DEFAULT_NICKNAME}:
            profile.nickname = nickname  # 직접 정한 이름은 다시 로그인해도 지킨다
        self._students.save(profile)
        return profile, self._codec.sign(profile.id)

    def _merge_guest(self, profile: StudentProfile, guest: StudentProfile) -> None:
        """계정에 이미 있는 값은 두고 빈 곳만 채운다."""
        if not profile.department:
            profile.department, profile.college = guest.department, guest.college
        if profile.second_department == profile.department:
            profile.second_department = profile.second_college = ""
        if not profile.second_department and guest.second_department != profile.department:
            profile.second_department = guest.second_department
            profile.second_college = guest.second_college
        profile.enrollment = profile.enrollment or guest.enrollment
        if not profile.grade:
            profile.grade, profile.grade_saved_on = guest.grade, guest.grade_saved_on
        profile.purposes = profile.purposes or guest.purposes
        if guest.has_agreed and not profile.has_agreed:
            profile.terms_version = guest.terms_version
            profile.terms_agreed_at = guest.terms_agreed_at
        saved = {b.notice_id: b for b in self._bookmarks.list_for_student(profile.id)}
        theirs = self._bookmarks.list_for_student(guest.id)
        for kept in self._kept:  # 찜보다 먼저 옮긴다. 찜을 적을 때 끝낸 마감의 알릴 것을 지운다
            kept.hand_over(guest.id, profile.id)
        for item in theirs:
            mine = saved.get(item.notice_id)
            joined = self._copies.join([mine, item]) if mine else item
            self._bookmarks.save(replace(joined, student_id=profile.id))
        self._on_merge(profile)
        self._students.delete(guest.id)  # 옮긴 뒤에는 같은 정보를 두 벌 두지 않는다

    def join_two(self, old: StudentProfile, here: StudentProfile | None) -> StudentProfile:
        """두 주소에서 따로 쓰던 것을 합쳐 남는 쪽을 준다. 서로 다른 회원이면 합치지 않는다."""
        if here is None or here.id == old.id:
            return old
        if here.kakao_id and old.kakao_id:
            return here
        kept, guest = (here, old) if here.kakao_id else (old, here)
        self._merge_guest(kept, guest)
        self._students.save(kept)
        return kept

    def delete_account(self, profile: StudentProfile) -> None:
        self._students.delete(profile.id)

    def delete_inactive(self) -> int:
        """개인정보 처리방침에 적은 보관 기간이 지난 사람을 지운다."""
        now = datetime.now(UTC)
        return self._students.delete_inactive(
            guest_before=(now - timedelta(days=GUEST_KEEP_DAYS)).isoformat(timespec="seconds"),
            member_before=(now - timedelta(days=MEMBER_KEEP_DAYS)).isoformat(timespec="seconds"),
        )

    def quick_start(
        self,
        *,
        existing_student_id: str | None,
        nickname: str,
        department: str,
        grade: int,
        purposes: list[str],
        second_department: str | None = None,
        enrollment: str = "",
        agreed_terms: str = "",
    ) -> tuple[StudentProfile, str]:
        profile = self._students.get_by_id(existing_student_id) if existing_student_id else None
        known = profile is not None
        if profile is None:
            profile = StudentProfile(id=f"stu-{secrets.token_hex(8)}", auth_mode="local")
        parsed_purposes = _parse_purposes(purposes)
        # 설문은 늘 기본 이름을 보낸다. 직접 정한 이름을 덮지 않는다
        sent = _clean_nickname(nickname)
        if sent and sent != DEFAULT_NICKNAME:
            profile.nickname = sent
        profile.nickname = profile.nickname or DEFAULT_NICKNAME
        if known:
            # 다른 창이 빈 값으로 다시 부를 수 있다. 이미 고른 것은 빈 값으로 지우지 않는다
            _set_departments(profile, department.strip() or None, second_department or None)
            profile.enrollment = enrollment or profile.enrollment
            if int(grade) > 0:
                profile.choose_grade(int(grade), _today())
        else:
            _set_departments(profile, department, second_department)
            profile.enrollment = enrollment
            profile.choose_grade(int(grade), _today())
        if parsed_purposes:
            profile.purposes = parsed_purposes
        self._students.save(profile)
        return self.agree(profile, agreed_terms), self._codec.sign(profile.id)

    def keep_signed_in(self, cookie_token: str | None) -> str | None:
        """하루가 지난 로그인 표를 새것으로 바꾼다. 보관 기간도 쓴 날부터 다시 센다."""
        profile = self.resolve_student(cookie_token)
        if profile is None or cookie_token is None:
            return None
        if self._codec.seconds_left(cookie_token) > SESSION_SECONDS - DAY_SECONDS:
            return None
        self._students.touch(profile.id)
        return self._codec.sign(profile.id)

    def resolve_student(self, cookie_token: str | None) -> StudentProfile | None:
        sid = self._codec.verify(cookie_token)
        if not sid:
            return None
        return self._students.get_by_id(sid)

    def update_profile(
        self,
        profile: StudentProfile,
        *,
        nickname: str | None = None,
        department: str | None = None,
        second_department: str | None = None,
        enrollment: str | None = None,
        grade: int | None = None,
        purposes: list[str] | None = None,
    ) -> StudentProfile:
        if nickname is not None and _clean_nickname(nickname):
            profile.nickname = _clean_nickname(nickname)
        _set_departments(profile, department, second_department)
        if enrollment is not None:
            profile.enrollment = enrollment
        if grade is not None:
            profile.choose_grade(int(grade), _today())
        if purposes is not None:
            # 순서가 곧 순위다. 모두 뺀 빈 목록도 그대로 저장한다.
            profile.purposes = _parse_purposes(purposes)
        return self._students.save(profile)


def _today() -> str:
    return datetime.now(KST).date().isoformat()


def _set_departments(profile: StudentProfile, first: str | None, second: str | None) -> None:
    """None은 그대로 둔다. 두 학과가 같으면 복수전공을 비운다."""
    if first is not None:
        profile.department = first.strip()
        profile.college = COLLEGE_OF_DEPARTMENT.get(profile.department, "")
    if second is not None:
        profile.second_department = second.strip()
    if profile.second_department == profile.department:
        profile.second_department = ""
    profile.second_college = COLLEGE_OF_DEPARTMENT.get(profile.second_department, "")


class NoticeFeedService:
    """맞춤 공지 목록과 상세."""

    def __init__(
        self,
        notice_repo: NoticeRepository,
        bookmark_repo: BookmarkRepository,
        search: CampusSearch,
        copies: NoticeCopies,
        *,
        refresh_behind: bool = False,
    ) -> None:
        self._notices = notice_repo
        self._bookmarks = bookmark_repo
        self._search = search
        self._copies = copies
        self._ranker = NoticeRanker()
        self._merger = NoticeDeduplicator()
        self._sources = SourceDirectory(COLLEGES_AND_DEPARTMENTS)
        self._lexicon = Lexicon()
        self._kept: KeptFresh[tuple[list[Notice], NoticeVectors]] = KeptFresh(
            "feed", behind=refresh_behind, rest_s=SNAPSHOT_REST_S
        )

    def _source_notices(self, *, rev: int | None = None) -> list[Notice]:
        return self._snapshot(rev=rev)[0]

    def source_cards(self, *, rev: int | None = None) -> list[Notice]:
        """캐시된 공지 목록. 검색이 같은 목록을 두 번 읽지 않게 한다."""
        return self._source_notices(rev=rev)

    def _snapshot(self, *, rev: int | None = None) -> tuple[list[Notice], NoticeVectors]:
        """본문을 뺀 공지 목록과 그 벡터. 공지가 바뀌었을 때만 다시 만든다."""
        key = self._notices.revision() if rev is None else rev
        return self._kept.get(key, self._read_all)

    def _read_all(self) -> tuple[list[Notice], NoticeVectors]:
        notices = [n for n in self._notices.list_cards() if not n.is_ad]
        return notices, NoticeVectors(notices)

    def cover_urls(self) -> list[str]:
        """목록에 보이는 표지. 새 공지부터."""
        notices = sorted(self._snapshot()[0], key=lambda n: n.posted_at, reverse=True)
        return [img.source_url for n in notices for img in n.images if img.is_poster]

    def warm(self) -> None:
        """새 공지가 들어왔으면 학생이 열기 전에 미리 읽어 둔다."""
        self._snapshot()

    def version(self, profile: StudentProfile | None) -> tuple[object, ...]:
        """이 값이 같으면 이 학생에게 보이는 목록도 같다."""
        made, _ = self._kept.versioned(self._notices.revision(), self._read_all)
        if profile is None:
            return (made,)
        return (
            made,
            profile.department,
            profile.second_department,
            profile.college,
            profile.second_college,
            profile.grade,
            profile.enrollment,
            profile.purposes,
            repr(self._bookmarks.list_for_student(profile.id)),
        )

    def get_feed(
        self,
        profile: StudentProfile | None,
        *,
        purpose_raw: str = "",
        query: str = "",
        exact: bool = False,
        scope: NoticeScope = NoticeScope.ALL,
        department: str = "",
        sort_by: str = "",
        include_closed: bool = False,
        found_override: Any = None,
        source_override: list[Notice] | None = None,
        has_real_override: bool | None = None,
    ) -> dict[str, object]:
        """전체 공지. 올린 곳을 고르면 자격과 상관없이 그곳이 올린 것을 모두 준다."""
        now = _now_kst()
        purpose = _parse_purpose(purpose_raw)
        if found_override is not None:
            found = found_override
        else:
            found = self._search.notices(query, exact) if query.strip() else None
        sort_by = sort_by or ("match" if found else "custom")
        if sort_by == "match" and found is None:
            sort_by = "custom"
        chosen = scope is not NoticeScope.ALL
        source = source_override if source_override is not None else self._source_notices()
        if chosen:
            names = names_for(profile, scope, department)
            source = [n for n in source if self._sources.within(n, scope, names)]
        elif found is None:
            # 분류를 고르면 외국인 학생의 글도 보인다. 교직원을 뽑는 글은 어디에도 넣지 않는다
            everyone = purpose is None
            source = [
                n for n in source if (is_for_most_students(n) if everyone else not is_for_staff(n))
            ]
        ranked = self._ranker.rank(
            source,
            profile,
            now,
            purpose=purpose,
            found=found.scores if found else None,
            places=found.places if found else None,
            everyone=chosen,
            include_closed=include_closed,
            sort_by=sort_by,
        )
        saved = self._saved_by(profile)
        by_id = {n.id: n for n in source}

        def reaches_me(notice: Notice) -> bool:
            if not is_for_one_group(notice):
                return True
            if profile is None or not profile.department:
                return False
            mine = notice.is_from(profile) or notice.match(profile, now.date())[0] == "mine"
            return mine or is_open_to_undergraduates(notice)

        def is_elsewhere(notice: Notice) -> bool:
            """합쳐진 사본 가운데 하나라도 모두에게 알린 글이거나 내 학과의 글이면 아니다."""
            copies = (by_id[s.notice_id] for s in notice.merged_sources if s.notice_id in by_id)
            return not any(reaches_me(n) for n in (notice, *copies))

        items = [
            r.notice.to_summary_dict(
                now=now,
                profile=profile,
                saved=saved.get(r.notice.id),
                elsewhere=is_elsewhere(r.notice),
            )
            for r in ranked
        ]
        has_real = (
            has_real_override if has_real_override is not None else self._notices.count_real() > 0
        )
        return {
            "total": len(items),
            "sort": sort_by,
            "scope": scope.value,
            "corrected": found.corrected if found else "",
            "has_real_data": has_real,
            "items": items,
        }

    def get_sources(self, profile: StudentProfile | None) -> dict[str, object]:
        """올린 곳마다 지금 볼 수 있는 공지 수."""
        now = _now_kst()
        overview = self._sources.overview(
            self._source_notices(),
            profile.departments if profile else (),
            profile.colleges if profile else (),
            # 합친 뒤에 끝난 것을 뺀다. 목록과 같은 순서라야 수가 맞는다
            count=lambda notices: sum(
                not n.is_closed(now) for n in self._merger.merge(notices, now=now)
            ),
        )
        shown = [n for n in self._source_notices() if is_for_most_students(n)]
        return {**overview, "total": len(self._ranker.rank(shown, profile, now))}

    def _saved_by(self, profile: StudentProfile | None) -> dict[str, BookmarkItem]:
        if profile is None:
            return {}
        return self._copies.spread(self._bookmarks.list_for_student(profile.id))

    def get_detail(
        self, notice_id: str, profile: StudentProfile | None
    ) -> dict[str, object] | None:
        notice = self._notices.get_by_id(notice_id)
        if notice is None or notice.is_ad:
            return None
        now = _now_kst()
        saved = self._saved_by(profile).get(notice_id)
        detail = notice.to_detail_dict(now=now, profile=profile, saved=saved)
        return detail

    def for_students(self) -> list[Notice]:
        """교직원과 외국인 전용을 뺀 공지. 가이드가 날짜를 찾는 데 쓴다."""
        return [n for n in self._source_notices() if is_for_most_students(n)]

    def card(
        self,
        notice_id: str,
        profile: StudentProfile | None,
        *,
        cards_by_id: Mapping[str, Notice] | None = None,
    ) -> dict[str, object] | None:
        if not notice_id:
            return None
        found = (
            cards_by_id.get(notice_id)
            if cards_by_id is not None
            else self._notices.get_by_id(notice_id)
        )
        return self._cards([found], profile)[0] if found else None

    def _open_for(self, profile: StudentProfile | None) -> list[Notice]:
        """지금 신청할 수 있는 공지. 지난 것, 안 되는 것, 겹친 것은 빠져 있다."""
        source = [n for n in self._source_notices() if is_for_most_students(n)]
        ranked = self._ranker.rank(source, profile, _now_kst(), sort_by="deadline")
        return [r.notice for r in ranked if r.notice.purpose != NoticePurpose.LIFE]

    def _cards(
        self,
        notices: list[Notice],
        profile: StudentProfile | None,
        otherwise: Callable[[Notice], tuple[str, str]] = lambda _: ("", ""),
    ) -> list[dict[str, object]]:
        now = _now_kst()
        saved = self._saved_by(profile)
        return [
            n.to_summary_dict(
                now=now,
                profile=profile,
                match=_first_reason(n.match(profile, now.date()), otherwise(n)),
                saved=saved.get(n.id),
            )
            for n in notices
        ]

    def linked(
        self,
        links: list[dict[str, str]],
        profile: StudentProfile | None,
        limit: int = 3,
        *,
        suits: Callable[[str], bool] = lambda _: True,
        besides: str = "",
    ) -> list[dict[str, object]]:
        """질문의 답 아래에 놓는 공지. 지금 신청할 수 있는 것만 마감이 가까운 순으로 고른다.

        `suits`는 제목이 질문과 관계있는지 보고, `besides`는 답에 이미 나온 공고의 제목이다.
        """
        purposes = {_LINK_PURPOSES.get(x.get("category", "")) for x in links if not x.get("q")}
        words = [x["q"] for x in links if x.get("q")]
        found = [
            n
            for n in self._open_for(profile)
            if n.purpose in purposes
            or any(self._lexicon.names(f"{n.title} {n.department}", w) for w in words)
        ]
        shown = normalize_title_key(besides)
        found = [n for n in found if normalize_title_key(n.title) != shown and suits(n.title)]
        return self._cards(found[:limit], profile)

    def titled(
        self, profile: StudentProfile | None, groups: Mapping[str, Callable[[str, bool], bool]]
    ) -> dict[str, list[dict[str, object]]]:
        """제목으로 나눈 공지. 지금 신청할 수 있는 것만 마감이 가까운 순이다."""
        found = self._open_for(profile)
        return {
            name: self._cards(
                [n for n in found if takes(n.title, bool(n.actionable_deadlines()))], profile
            )
            for name, takes in groups.items()
        }

    def get_related(
        self, notice_id: str, profile: StudentProfile | None, limit: int = 8
    ) -> dict[str, object] | None:
        """상세 아래에 놓는 두 선반. 비슷한 공지와 같은 곳에서 올린 공지."""
        notice = self._notices.get_by_id(notice_id)
        if notice is None or notice.is_ad:
            return None
        pool = {
            n.id: n
            for n in self._open_for(profile)
            if n.id != notice_id
            and normalize_title_key(n.title) != normalize_title_key(notice.title)
        }
        similar = [pool[i] for i, _ in self._snapshot()[1].nearest([notice_id], pool, limit=limit)]
        shown = {n.id for n in similar}
        same = [n for n in pool.values() if n.department == notice.department and n.id not in shown]
        return {
            "similar": self._cards(similar, profile),
            "same_source": self._cards(same[:limit], profile),
        }

    def get_for_me(self, profile: StudentProfile | None, limit: int = 10) -> dict[str, object]:
        """찜한 공지와 비슷한 공지. 찜한 것이 없으면 비어 있다."""
        if profile is None:
            return {"items": []}
        liked = [
            b.notice_id for b in self._copies.once(self._bookmarks.list_for_student(profile.id))
        ]
        known = {i for notice_id in liked for i in self._copies.of(notice_id)}
        pool = {n.id: n for n in self._open_for(profile) if n.id not in known}
        nearest = self._snapshot()[1].nearest(liked, pool, limit=limit)
        everything, mine = self._source_notices(), set(liked)
        saved = [n for n in everything if n.id in mine]
        rarity = Counter(t for n in everything for t in set(n.topics))

        def why(notice: Notice) -> tuple[str, str]:
            return "similar", shared_interest(notice, saved, rarity) or "찜한 것과 비슷"

        cards = self._cards([pool[i] for i, _ in nearest], profile, why)
        return {"items": cards}

    def export_deadline_ics(self, notice_id: str, ends_at: str, base_url: str) -> str | None:
        """마감 하나를 휴대폰 달력에 넣는 파일."""
        notice = self._notices.get_by_id(notice_id)
        if notice is None:
            return None
        deadline = next((d for d in notice.deadlines if d.ends_at == ends_at), None)
        if deadline is None:
            return None
        when, until, remind = _ics_deadline(deadline)
        name = _ics_escape(f"[{deadline.label}] {notice.title}{until}")
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Bimadi//KO",
            "BEGIN:VEVENT",
            f"UID:{notice.id}-{deadline.ends_at}@bimadi",
            f"DTSTAMP:{stamp}",
            *when,
            f"SUMMARY:{name}",
            f"DESCRIPTION:{_ics_escape(f'{base_url}/notices/{notice.id}')}",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{name}",
            f"TRIGGER:{remind}",
            "END:VALARM",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
        return "\r\n".join(lines) + "\r\n"


def _ics_deadline(deadline: DeadlineSpec) -> tuple[list[str], str, str]:
    """마감 하나를 (때를 적은 줄, 제목 뒤에 붙일 시각, 알림 시각)으로 바꾼다. 알림은 하루 전이다."""
    ends_at = deadline.ends_at
    if len(ends_at) <= 10:
        return [f"DTSTART;VALUE=DATE:{ends_at.replace('-', '')}"], "", "-PT15H"
    if window := one_day_window(deadline.starts_at, ends_at):
        when = [f"DTSTART:{_utc_stamp(deadline.starts_at or '')}", f"DTEND:{_utc_stamp(ends_at)}"]
        return when, f" ({window})", "-P1D"
    until = f" ({ends_at[11:16]}{'까지' if deadline.kind.is_actionable else ''})"
    return [f"DTSTART:{_utc_stamp(ends_at)}"], until, "-P1D"


def _utc_stamp(moment: str) -> str:
    at = datetime.fromisoformat(moment)
    if at.tzinfo is None:
        at = at.replace(tzinfo=ZoneInfo("Asia/Seoul"))
    return at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _saved_state(
    notice: Notice, deadline: DeadlineSpec | None, now: datetime, *, is_done: bool = False
) -> str:
    """찜한 공지가 놓일 칸. 신청한 것은 마감이 지나도 신청한 것이다."""
    if is_done:
        return "applied"
    end = deadline.parse_end_datetime() if deadline else None
    if end is not None:
        # 학과 제출이 끝난 장학금의 재단 접수일을 찜해 두었으면 더 신청할 수 없다
        closed = notice.is_closed(now) and deadline is not None
        over = closed and (bool(notice.eligibility.ended_quote) or not deadline.kind.is_actionable)
        return "past" if end < now or over else "open"
    return "past" if notice.is_closed(now) else "undated"


def _deadline_names(notice: Notice) -> dict[tuple[str, str], str]:
    """마감마다 부르는 이름. 등록한 것만 보고 지으면 하나를 뺐을 때 남은 것의 이름이 바뀐다."""
    known = notice.settled_deadlines()
    labels = distinct_labels([d.label for d in known], [d.kind for d in known])
    short = [undot(name) for name in labels]
    names: dict[tuple[str, str], str] = {}
    for d, name in zip(known, short, strict=True):
        mm, dd = d.ends_at[5:7], d.ends_at[8:10]
        # 끝나는 날을 읽지 못한 마감이 하나 섞여도 할 일은 열린다
        day = f"{int(mm)}.{int(dd)}" if mm.isdigit() and dd.isdigit() else ""
        tries = (
            (name, f"{name} {day}", f"{name} {day} {d.ends_at[11:16]}".strip(), undot(d.label))
            if day
            else (name, undot(d.label))
        )
        others = [n for o, n in zip(known, short, strict=True) if o != d]
        free = tries if name not in others else tries[1:]
        names[d.label, d.ends_at] = next((t for t in free if t not in names.values()), d.label)
    return names


@dataclass(frozen=True, slots=True)
class Registered:
    """일정에 등록한 마감 하나."""

    notice_id: str  # 화면에 보이는 글
    label: str
    name: str  # 할 일에서 단계로 부르는 이름
    starts_at: str
    ends_at: str
    done_at: str
    is_open: bool
    saved_at: str
    card: Mapping[str, Any]


class ScheduleService:
    """찜한 공지, 통합 달력, iCalendar(.ics) 생성."""

    def __init__(
        self,
        notice_repo: NoticeRepository,
        bookmark_repo: BookmarkRepository,
        campus_repo: CampusInfoRepository,
        copies: NoticeCopies,
        holidays: HolidayCalendar,
    ) -> None:
        self._notices = notice_repo
        self._bookmarks = bookmark_repo
        self._campus = campus_repo
        self._copies = copies
        self._holidays = holidays

    def _saved(self, profile: StudentProfile) -> Iterator[tuple[BookmarkItem, Notice]]:
        """찜한 것과 보여 줄 글. 사본을 따로 찜했어도 하나이고, 마감을 아는 사본을 보인다."""
        saved = self._copies.once(self._bookmarks.list_for_student(profile.id))
        known = self._notices.get_many([bm.notice_id for bm in saved]) if saved else {}
        for bm in saved:
            if notice := self._fuller(bm.notice_id, known.get(bm.notice_id)):
                yield bm, notice

    def _fuller(self, notice_id: str, notice: Notice | None) -> Notice | None:
        """이 글에 마감이 없으면 마감을 아는 사본."""
        if notice is not None and notice.actionable_deadlines():
            return notice
        best = self._copies.best(notice_id)
        return (self._notices.get_by_id(best) if best != notice_id else None) or notice

    def copies_of(self, notice_id: str) -> frozenset[str]:
        return self._copies.of(notice_id) | {notice_id}

    def notices_ending_on(self, days: Collection[date]) -> set[str]:
        """이날까지 신청할 수 있는 공지와 그 사본. 사람마다 살피기 전에 거르는 데 쓴다.

        공지의 날이 달라졌어도 등록한 날이 이날이면 넣는다. 0시에 끝나면 적힌 날은 그다음 날이다.
        """
        written = {(d + timedelta(days=n)).isoformat() for d in days for n in (0, 1)}
        found = self._bookmarks.notices_registered_on(written)
        for notice in self._notices.list_cards():
            lost = notice.ledger.lost_deadlines() if notice.ledger and notice.follows_ids else ()
            ends = (d.parse_end_datetime() for d in (*notice.actionable_deadlines(), *lost))
            if any(end is not None and last_day(end) in days for end in ends):
                found |= self.copies_of(notice.id)
        return found

    def open_deadlines(
        self, profile: StudentProfile, now: datetime
    ) -> Iterator[tuple[BookmarkItem, Notice, DeadlineSpec]]:
        """등록하고 아직 끝내지 않은 마감. 찜만 한 공지는 카드에 보이는 대표 마감 하나다."""
        for bm, notice in self._saved(profile):
            shown = notice.registered_deadlines(bm, now)
            if not bm.is_registered and (one := notice.primary_deadline_for(now, profile)):
                shown = [(one, bm.applied_at)]
            for deadline, done_at in shown:
                if not deadline.kind.is_actionable:
                    continue
                if _saved_state(notice, deadline, now, is_done=bool(done_at)) == "open":
                    yield bm, notice, deadline

    def _copies_saved(self, profile: StudentProfile, notice_id: str) -> list[BookmarkItem]:
        """이 공지와 그 사본 가운데 찜해 둔 것."""
        same = self._copies.of(notice_id)
        return [b for b in self._bookmarks.list_for_student(profile.id) if b.notice_id in same]

    def list_bookmarks(self, profile: StudentProfile | None) -> list[dict[str, object]]:
        if profile is None:
            return []
        return self._saved_items(self._saved(profile), profile)

    def registered(self, profile: StudentProfile | None) -> list[Registered]:
        """일정에 등록한 마감 모두. 찜만 한 공지와 신청하는 날이 아닌 것(행사)은 없다."""
        now = _now_kst()
        found = []
        for bm, notice in self._saved(profile) if profile else ():
            if not bm.is_registered:
                continue
            card = notice.to_summary_dict(now=now, profile=profile, saved=bm)
            names = _deadline_names(notice)
            for d, done_at in notice.registered_deadlines(bm, now):
                if d.kind.is_actionable:
                    found.append(
                        Registered(
                            notice.id,
                            d.label,
                            names.get((d.label, d.ends_at), d.label),
                            d.starts_at or "",
                            d.ends_at,
                            done_at,
                            _saved_state(notice, d, now) == "open",
                            bm.created_at,
                            card,
                        )
                    )
        return found

    def _saved_items(
        self, saved: Iterable[tuple[BookmarkItem, Notice]], profile: StudentProfile
    ) -> list[dict[str, Any]]:
        """다른 게시판의 같은 공지를 열어도 그 찜을 알아보게 `copy_ids`를 함께 준다."""
        found = list(saved)
        now, others = _now_kst(), self._copies.others(notice.id for _, notice in found)
        return [
            {**self._saved_item(bm, notice, profile, now), "copy_ids": others[notice.id]}
            for bm, notice in found
        ]

    @staticmethod
    def _saved_item(
        bm: BookmarkItem, notice: Notice, profile: StudentProfile, now: datetime
    ) -> dict[str, Any]:
        """`selected_*`는 등록한 마감 가운데 다음 것이고, 찜만 했으면 비어 있다."""
        mine = notice.registered_deadlines(bm, now)
        ahead = (d for d, done_at in mine if not done_at and not has_ended(d.ends_at, now))
        one = next(ahead, mine[-1][0] if mine else None)
        shown = one or notice.primary_deadline_for(now, profile)
        is_done = all(done_at for _, done_at in mine) if mine else bool(bm.applied_at)
        return {
            **bm.to_dict(),
            "notice_id": notice.id,
            "is_registered": bool(mine),
            "selected_deadline_label": one.label if one else UNPICKED,
            "selected_starts_at": (one.starts_at or "") if one else "",
            "selected_ends_at": one.ends_at if one else "",
            "state": _saved_state(notice, shown, now, is_done=is_done),
            "deadlines": [
                {
                    "label": d.label,
                    "starts_at": d.starts_at or "",
                    "ends_at": d.ends_at,
                    "state": _saved_state(notice, d, now, is_done=bool(done_at)),
                    "done_at": done_at,
                }
                for d, done_at in mine
            ],
            "notice": notice.to_summary_dict(now=now, profile=profile, saved=bm),
        }

    def saved(self, profile: StudentProfile, notice_id: str) -> tuple[BookmarkItem, Notice] | None:
        """이 공지나 그 사본의 찜."""
        same = self._copies.of(notice_id)
        return next((x for x in self._saved(profile) if x[0].notice_id in same), None)

    def item(self, profile: StudentProfile, notice_id: str) -> dict[str, Any] | None:
        """찜 하나. 화면은 공지를 이미 갖고 있어 공지는 뺀다."""
        found = self.saved(profile, notice_id)
        [shown] = self._saved_items([found], profile) if found else [{}]
        return {k: v for k, v in shown.items() if k != "notice"} or None

    def main_deadline(self, profile: StudentProfile, notice_id: str) -> PickedDeadline | None:
        """카드에 보이는 대표 마감. 이미 등록한 공지면 없다."""
        saved, notice = self.saved(profile, notice_id) or (None, self._notices.get_by_id(notice_id))
        if notice is None or saved is not None and saved.is_registered:
            return None
        one = notice.primary_deadline_for(_now_kst(), profile)
        return PickedDeadline(one.label, one.ends_at) if one else None

    def stored(self, profile: StudentProfile, notice_id: str) -> BookmarkItem | None:
        """적혀 있는 그대로의 찜. 화면에 보이는 날과 달리, 등록할 때의 날이 들어 있다."""
        copies = self._copies_saved(profile, notice_id)
        return self._copies.join(copies) if copies else None

    def bookmark(
        self,
        profile: StudentProfile,
        notice_id: str,
        picks: Sequence[PickedDeadline] | None = None,
        memo: str = "",
    ) -> bool:
        """찜하고 고른 마감을 등록한다. 이미 끝낸 마감은 빠져 있어도 남긴다.

        `picks`가 없으면(None) 찜만 하고, 이미 등록한 것은 그대로 둔다. 대신 골라 주지 않는다.
        """
        notice = self._notices.get_by_id(notice_id)
        if notice is None:
            return False
        copies = self._copies_saved(profile, notice_id)
        before = self._copies.join(copies) if copies else None
        if before is not None and picks is None and len(copies) == 1:
            return True
        fuller = self._fuller(notice_id, notice) or notice
        kept = [p for p in before.picks if picks is None or p.done_at] if before else []
        bare = before or BookmarkItem(
            student_id=profile.id,
            notice_id=notice_id,
            selected_deadline_label=UNPICKED,
            selected_ends_at="",
            memo=memo[:200],
            created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        chosen = [fuller.numbered(p) for p in _unique([*kept, *(picks or ())], fuller)]
        # 마감을 모르던 때에 신청했다고 적은 것은 이제 등록하는 마감의 것이 아니다
        item = bare.with_picks(chosen) if chosen or bare.is_registered else bare
        self._keep_one(replace(item, notice_id=notice_id, memo=memo[:200] or item.memo))
        return True

    def everyone_registered(self) -> Iterator[tuple[BookmarkItem, Notice]]:
        """일정에 등록한 모든 찜과 그 공지. 한 사람씩 읽는다."""
        for items in self._bookmarks.registered_by_student():
            known = self._notices.get_many([bm.notice_id for bm in items])
            for bm in items:
                if notice := self._fuller(bm.notice_id, known.get(bm.notice_id)):
                    yield bm, notice

    def number_saved(self) -> tuple[int, int]:
        """번호 없이 등록해 둔 마감에 번호를 잇는다. 켤 때 한 번 부른다.

        학생에게 보이는 이름과 때가 앞뒤로 똑같을 때만 적는다. (이은 찜, 그대로 둔 찜)을 돌려준다.
        """
        now, left = _now_kst(), 0
        changed: list[tuple[BookmarkItem, BookmarkItem]] = []
        known: dict[str, Notice | None] = {}
        for bm in sorted(self._bookmarks.without_ids(), key=lambda bm: bm.notice_id):
            uid = bm.notice_id
            if uid not in known:  # 공지마다 한 번만 읽고, 앞의 공지는 붙들지 않는다
                known = {uid: self._fuller(uid, self._notices.get_by_id(uid))}
            if (notice := known[uid]) is None:
                continue
            notice = replace(notice, follows_ids=True)  # 켰을 때 보일 것과 견준다
            found = notice.deadlines_of(bm.picks, now)
            # 이름도 날도 달라 가장 이른 것으로 짐작한 짝은 번호로 굳히지 않는다
            numbered = [
                replace(p, deadline_id=f"{notice.id}:{d.id}")
                if d and d.id and not p.deadline_id and notice.same_deadline(p) == d
                else p
                for p, d in found
            ]
            item = bm.with_picks(numbered)
            shown = notice.registered_deadlines(bm, now)
            if item != bm and notice.registered_deadlines(item, now) == shown:
                changed.append((item, bm))
            else:
                left += 1
        linked = self._bookmarks.keep_ids(changed)
        return linked, left + len(changed) - linked

    def finish(self, profile: StudentProfile, mine: Registered, done_at: str) -> None:
        """등록한 마감 하나를 끝냈다고 적는다. 빈 글자면 되돌린다."""
        self._change(
            profile, [mine], lambda pick: replace(pick, done_at=_earlier(pick.done_at, done_at))
        )

    def release(self, profile: StudentProfile, mine: Sequence[Registered]) -> None:
        """한 공지에 등록한 마감 가운데 이것들만 푼다. 찜은 남는다."""
        self._change(profile, mine, lambda _: None)

    def _change(
        self,
        profile: StudentProfile,
        mine: Sequence[Registered],
        change: Callable[[PickedDeadline], PickedDeadline | None],
    ) -> None:
        found = self.saved(profile, mine[0].notice_id)
        if found is None:
            return
        bm, notice = found
        wanted = {(m.label, m.ends_at) for m in mine}
        left = []
        for pick, d in notice.deadlines_of(bm.picks, _now_kst()):
            where = (d.label, d.ends_at) if d else (pick.label, pick.ends_at)
            left.append(change(pick) if where in wanted else pick)
        self._keep_one(bm.with_picks([p for p in left if p is not None]))

    def _keep_one(self, item: BookmarkItem) -> None:
        """이 찜으로 적고 사본의 찜은 지운다. 남겨 두면 다음에 읽을 때 옛 표시가 다시 합쳐진다."""
        self._bookmarks.save(item)
        for other in self._copies.of(item.notice_id) - {item.notice_id}:
            self._bookmarks.delete(item.student_id, other)

    def apply(
        self, profile: StudentProfile, notice_id: str, applied: bool, at: datetime | None = None
    ) -> bool:
        """어느 마감인지 모르고 신청했다고만 할 때. 배포 전에 열어 둔 화면이 보낸다."""
        found = self.saved(profile, notice_id)
        if found is None:
            return False
        bm, notice = found
        if not applied:
            undone = [replace(p, done_at="") for p in bm.picks]
            self._keep_one(replace(bm.with_picks(undone), applied_at=""))
            return True
        now, moment = _now_kst(), datetime.now(UTC)
        when = (at.astimezone(UTC) if at and at < moment else moment).isoformat(timespec="seconds")
        if known := min((p.done_at for p in bm.picks if p.done_at), default=bm.applied_at):
            when = min(known, when)  # 다시 눌러도 처음 신청한 때를 지킨다
        one = notice.primary_deadline_for(now, profile)
        # 되돌리는 것(at)이면 그때 없던 등록을 새로 만들지 않는다
        main = [PickedDeadline(one.label, one.ends_at)] if one and at is None else []
        picks = list(bm.picks) or [notice.numbered(p) for p in main]
        done = [p for p in picks if p.done_at]
        left = [p for p in picks if not has_ended(p.ends_at, now)]
        first = min(done or (left if at is None else []) or picks, key=_ends, default=None)
        if first is None:
            self._keep_one(replace(bm, applied_at=when))
        else:
            self._keep_one(
                bm.with_picks([replace(p, done_at=when) if p is first else p for p in picks])
            )
        return True

    def remove_bookmark(self, profile: StudentProfile, notice_id: str) -> BookmarkItem | None:
        """찜을 빼고 지운 기록을 돌려준다. 화면이 되돌릴 때 등록한 마감과 끝낸 때에 쓴다."""
        mine = self._copies_saved(profile, notice_id)
        removed = [bm for bm in mine if self._bookmarks.delete(profile.id, bm.notice_id)]
        return self._copies.join(removed) if removed else None

    def get_calendar_view(
        self, profile: StudentProfile | None, start: str | None = None, end: str | None = None
    ) -> dict[str, object]:
        saved_deadlines: list[dict[str, object]] = []
        if profile is not None:
            for bm, notice in self._saved(profile):
                saved_deadlines += [
                    {
                        "notice_id": notice.id,
                        "title": notice.title,
                        "label": deadline.label,
                        "date": deadline.ends_at[:10],
                        "ends_at": deadline.ends_at,
                        "purpose": notice.purpose.value,
                    }
                    for deadline in notice.saved_deadlines(bm, _now_kst())
                ]
        academic = [e.to_dict() for e in self._campus.list_calendar(start=start, end=end)]
        return {
            "saved_deadlines": saved_deadlines,
            "academic_events": academic,
            "holidays": [h.to_dict() for h in self._holidays.between(*self._holiday_span())],
        }

    @staticmethod
    def _holiday_span() -> tuple[date, date]:
        """지난해부터 내년까지. 내년 12월의 마지막 줄에 보이는 다음 해 1월도 넣는다."""
        year = _now_kst().year
        return date(year - 1, 1, 1), date(year + 2, 1, 31)

    def export_ics(self, profile: StudentProfile | None, base_url: str) -> str:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Bimadi//KW Campus Hub//KO",
            "CALSCALE:GREGORIAN",
            "X-WR-CALNAME:비마디 내 마감 일정",
            "X-WR-TIMEZONE:Asia/Seoul",
        ]
        if profile is not None:
            for bm, notice in self._saved(profile):
                if notice.eligibility.ended_quote:
                    continue
                for deadline in notice.saved_deadlines(bm, _now_kst()):
                    lines.extend(_ics_event(notice, deadline, base_url, stamp))
        for idx, ev in enumerate(self._campus.list_calendar()):
            start_c = ev.start.replace("-", "")
            end_dt = datetime.strptime(ev.end, "%Y-%m-%d").date() + timedelta(days=1)
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:kw-cal-{idx}-{start_c}@bimadi.kr",
                    f"DTSTAMP:{stamp}",
                    f"DTSTART;VALUE=DATE:{start_c}",
                    f"DTEND;VALUE=DATE:{end_dt.strftime('%Y%m%d')}",
                    f"SUMMARY:{_ics_escape(f'[학사일정] {ev.title}')}",
                    "END:VEVENT",
                ]
            )
        lines.append("END:VCALENDAR")
        return "\r\n".join(lines) + "\r\n"


def _ics_event(notice: Notice, deadline: DeadlineSpec, base_url: str, stamp: str) -> list[str]:
    """달력 파일의 마감 하나. 날짜가 깨진 한 건 때문에 달력 전체를 막지 않는다."""
    try:
        when, until, remind = _ics_deadline(deadline)
    except ValueError:
        return []
    summary = _ics_escape(f"[{deadline.label}] {notice.title}{until}")
    return [
        "BEGIN:VEVENT",
        f"UID:{notice.id}-{deadline.ends_at[:10].replace('-', '')}@bimadi.kr",
        f"DTSTAMP:{stamp}",
        *when,
        f"SUMMARY:{summary}",
        f"DESCRIPTION:{_ics_escape(f'{base_url}/notices/{notice.id}')}",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{summary}",
        f"TRIGGER:{remind}",
        "END:VALARM",
        "END:VEVENT",
    ]


def _ends(pick: PickedDeadline) -> str:
    return end_key(pick.ends_at)


def _earlier(known: str, done_at: str) -> str:
    """다시 눌러도 처음 끝낸 때를 지킨다. 빈 글자면 되돌리는 것이다."""
    return min(known, done_at) if known and done_at else done_at


def _unique(picks: Sequence[PickedDeadline], notice: Notice) -> list[PickedDeadline]:
    """같은 마감을 다른 이름이나 시각으로 두 번 보내도 하나다. 끝낸 때는 먼저 온 것이 지킨다."""
    found: dict[object, PickedDeadline] = {}
    now = [notice.same_deadline(pick) for pick in picks]
    for pick, d in zip(picks, now, strict=True):
        if d is None and not pick.done_at:
            # 단과대학을 몰라 옮기지 않은 것이다. 같은 때에 끝나는 제 날을 골랐으면 그것만 남긴다
            same_end = (o for o in now if o is not None and o.ends_at == pick.ends_at)
            if any(leaves_out_college(pick.label, o) for o in same_end):
                continue
        what = (d.label, d.ends_at) if d else (pick.label, pick.ends_at)
        known = found.get(what)
        if known is None or pick.done_at and not known.done_at:
            found[what] = pick
    return list(found.values())


def _parse_purpose(raw: str) -> NoticePurpose | None:
    """모르는 분류와 `all`은 전체다."""
    return NoticePurpose(raw) if raw in set(NoticePurpose) else None


def _parse_purposes(raw: list[str]) -> tuple[NoticePurpose, ...]:
    out: list[NoticePurpose] = []
    for item in raw:
        try:
            p = NoticePurpose(item)
            if p not in out:
                out.append(p)
        except ValueError:
            continue
    return tuple(out)


def _ics_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")
