"""`올라오면 알림`. 해마다 올라오던 공지가 올해도 올라왔는지 알아본다."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from app.domain.departments import COLLEGE_OF_DEPARTMENT, COLLEGES_AND_DEPARTMENTS
from app.domain.reminder import DueNotice, PushMessage
from app.domain.series import SAME_SEASON_DAYS, differs, is_call, same_name, series_key

LATE_DAYS = 60  # 예상보다 이만큼 늦게 올라와도 그 공지로 본다
KEEP_DAYS = 120  # 이만큼 지나도 안 올라오면 올해는 없는 것이다
SEEN_LATE_DAYS = 14  # 어제 올라왔지만 아직 읽지 못한 공지도 있다
OPENED_DAYS_LEFT = -1  # `push_sent`에서 마감 알림과 섞이지 않게 하는 값
_ALIKE = 0.6
_TAG = re.compile(r"\[([^\]]{1,40})\]|【([^】]{1,40})】")
_APART = re.compile(r"[/·ㆍ,]")
# 모집 상태. 회사 이름과 한 머리말에 적기도 해 이 말만 뗀다. `삼성전자 추가모집`
_STATE = re.compile(
    r"(?:참여자\s*)?(?:조기\s*)?(?:(?:모집|신청|접수)\s*)?(?:(?:기간|기한)\s*)?"
    r"(?:(?:추가\s*)?(?:연장|재\s*공지|재\s*모집|마감)|추가(?:\s*모집)?)(?:\s*안내)?"
)
# 글의 갈래, 마감, 학점, 학교 부서를 말하는 머리말. 어느 회사인지는 말하지 않는다
_NOT_A_NAME = re.compile(
    r"일반|공지(?:사항)?|안내|홍보|장학|학사|취업|국제|행사|특강|비교과|교내|교외|필독|중요|긴급|알림"
    r"|모집|기타|학부|대학원|졸업|등록|입학|채용|인턴|대회|교육|봉사|진로|외부(?:기관)?|교직"
    r"|공학|대학|시험|성과|종료|추천채용|현장실습|교학팀\s*공지|서울캠퍼스"
    r"|대학혁신(?:지원)?\s*사업|.*(?:\d|~|까지|학점|정정|변경).*"
    r"|광운.*|.*(?:팀|처|사업단|산학협력단|혁신원|상담실|학습센터|교육센터|혁신센터)"
)
_OURS = frozenset(COLLEGES_AND_DEPARTMENTS) | frozenset(COLLEGE_OF_DEPARTMENT)


def same_series(a: str, b: str) -> bool:
    """예상을 거를 때보다 깐깐하다. 다른 공지로 알리면 기다림이 끝나 버린다."""
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    # 짧은 이름이 긴 이름에 그대로 들어 있어야 한다. `군산시…`와 `익산시…`는 한 글자만 달라도 남이다
    return short in long and len(short) >= _ALIKE * len(long) and same_name(a, b)


def _named(title: str) -> set[str]:
    """머리말에 적힌 회사와 기관의 이름."""
    parts = (
        part.strip()
        for one, other in _TAG.findall(unicodedata.normalize("NFKC", title))
        for part in _APART.split(one or other)
    )
    names = (_STATE.sub(" ", part).strip() for part in parts)
    names = (n for n in names if n not in _OURS and not _NOT_A_NAME.fullmatch(n))
    return {_squeezed(name) for name in names} - {""}


def _squeezed(text: str) -> str:
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", text)).lower()


def other_house(title: str, other: str) -> bool:
    """`[하나은행] 체험형 인턴`과 `[BGF로지스] 체험형 인턴`. `series_key`는 머리말을 버린다.

    두 글이 저마다 다른 곳의 이름을 달았을 때만 그렇다. 상대 제목에 적힌 이름이면 같은 곳이다.
    """
    a, b = _named(title), _named(other)
    if not a or not b:
        return False
    one, two = _squeezed(title), _squeezed(other)
    return not any(x in two for x in a) and not any(y in one for y in b)


@dataclass(frozen=True, slots=True)
class Watch:
    """기다리는 공지 하나. id는 지난번 공지의 것이다."""

    student_id: str
    id: str
    name_key: str
    since: str
    expected_on: str
    title: str = ""  # 지난번 공지의 제목. 학기와 차수를 견준다


@dataclass(frozen=True, slots=True)
class Opened:
    notice_id: str
    title: str
    posted_at: str

    def message(self) -> PushMessage:
        return PushMessage(
            "기다리던 공지가 올라왔어요",
            self.title,
            f"/notice/?id={self.notice_id}",
            f"opened-{self.notice_id}",
        )

    def as_sent(self) -> DueNotice:
        """기기마다 이미 알린 것을 적는 표에 마감 알림과 섞이지 않게 적는다."""
        return DueNotice(
            self.notice_id, self.title, "", OPENED_DAYS_LEFT, copies=frozenset({self.notice_id})
        )


def _in_season(watch: Watch, posted_at: str) -> bool:
    try:
        posted = date.fromisoformat(posted_at[:10])
        expected = date.fromisoformat(watch.expected_on)
        since = date.fromisoformat(watch.since[:10])
    except ValueError:
        return False
    # 켤 때 이미 있던 공지라면 이 기간 안에 있어 예상 목록에 나오지 않았다
    late = (posted - expected).days
    return -SAME_SEASON_DAYS <= late <= LATE_DAYS and (since - posted).days <= SEEN_LATE_DAYS


def find_opened(watch: Watch, notices: Iterable[Opened]) -> Opened | None:
    """예상한 때에 올라온 같은 이름의 공지. 결과 발표, 다른 학기, 다른 곳의 글은 치지 않는다."""
    found = [
        n
        for n in notices
        if _in_season(watch, n.posted_at)
        and is_call(n.title)
        and not differs(watch.title, n.title)
        and not other_house(watch.title, n.title)
        and (key := series_key(n.title))
        and same_series(watch.name_key, key)
    ]
    return min(found, key=lambda n: n.posted_at, default=None)
