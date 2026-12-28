"""학생 프로필과 찜한 공지."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from app.domain.notice import NoticePurpose
from app.domain.terms import is_current

UNPICKED = "원문 확인"  # 찜만 한 공지의 마감 이름 자리에 적는다


@dataclass(slots=True)
class StudentProfile:
    """카카오 또는 로컬 세션 기반 학생 프로필."""

    id: str
    nickname: str = "광운 학우"
    kakao_id: str | None = None
    auth_mode: str = "guest"  # kakao | local | guest
    college: str = ""
    department: str = ""
    second_department: str = ""  # 다전공(복수·부·연계·마이크로전공)
    second_college: str = ""
    enrollment: str = ""  # ""=미설정, enrolled=재학, leave=휴학
    grade: int = 0  # 0=미설정, 1~4=학년, 5=기타(초과 학기, 졸업 유예)
    grade_saved_on: str = ""  # 학년을 고른 날. 학기가 바뀌면 하나 올랐을 수 있다
    purposes: tuple[NoticePurpose, ...] = ()
    created_at: str = ""
    updated_at: str = ""
    terms_version: str = ""  # 동의한 이용약관의 판. 약관이 생기기 전에 온 사람은 비어 있다
    terms_agreed_at: str = ""

    def choose_grade(self, grade: int, on: str) -> None:
        self.grade = max(0, min(5, grade))
        self.grade_saved_on = on if self.grade else ""

    @property
    def has_agreed(self) -> bool:
        return is_current(self.terms_version)

    @property
    def is_onboarded(self) -> bool:
        return bool(self.department or self.grade > 0)

    @property
    def departments(self) -> tuple[str, ...]:
        return tuple(d for d in (self.department, self.second_department) if d)

    @property
    def colleges(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(c for c in (self.college, self.second_college) if c))

    def to_public_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "nickname": self.nickname,
            "auth_mode": self.auth_mode,
            "is_kakao_linked": bool(self.kakao_id),
            "college": self.college,
            "department": self.department,
            "second_department": self.second_department,
            "second_college": self.second_college,
            "enrollment": self.enrollment,
            "grade": self.grade,
            "purposes": [p.value for p in self.purposes],
            "is_onboarded": self.is_onboarded,
            "terms_agreed": self.has_agreed,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def end_key(ends_at: str) -> str:
    """끝나는 차례로 견주는 글자. 날만 적힌 마감은 그날 밤에 끝난다."""
    return ends_at if len(ends_at) > 10 else f"{ends_at}T23:59"


@dataclass(frozen=True, slots=True)
class PickedDeadline:
    """일정에 등록한 마감 하나. 공지의 날짜가 바뀌어도 이름으로 다시 찾는다."""

    label: str
    ends_at: str
    done_at: str = ""  # 끝냈다고 적은 때
    deadline_id: str = ""  # `공지:번호`. 있으면 이름과 때는 고를 때 본 모습일 뿐이다


@dataclass(frozen=True, slots=True)
class BookmarkItem:
    """찜한 공지와 일정에 등록한 마감. `selected`가 맨 앞의 것이고 나머지는 `more`에 있다."""

    student_id: str
    notice_id: str
    selected_deadline_label: str
    selected_ends_at: str
    memo: str
    created_at: str
    applied_at: str = ""  # 맨 앞 마감을 끝낸 때. 마감을 모르던 때의 찜에는 이것만 있을 수 있다
    more: tuple[PickedDeadline, ...] = ()
    selected_deadline_id: str = ""

    @property
    def picks(self) -> tuple[PickedDeadline, ...]:
        """일정에 등록한 마감 모두. 찜만 했으면 비어 있다."""
        if not self.selected_ends_at:
            return ()
        label, ends_at = self.selected_deadline_label, self.selected_ends_at
        first = PickedDeadline(label, ends_at, self.applied_at, self.selected_deadline_id)
        return first, *self.more

    @property
    def is_registered(self) -> bool:
        return bool(self.selected_ends_at)

    def with_picks(self, picks: Iterable[PickedDeadline]) -> BookmarkItem:
        """등록한 마감을 바꾼 것. 끝낸 것을 앞에 둔다. 배포 전 판은 맨 앞이 끝난 줄로 안다."""
        ordered = sorted(picks, key=lambda p: (not p.done_at, p.done_at, end_key(p.ends_at)))
        if not ordered:
            kept = "" if self.is_registered else self.applied_at
            return replace(
                self,
                selected_deadline_label=UNPICKED,
                selected_ends_at="",
                applied_at=kept,
                more=(),
                selected_deadline_id="",
            )
        first, *rest = ordered
        return replace(
            self,
            selected_deadline_label=first.label or UNPICKED,
            selected_ends_at=first.ends_at,
            applied_at=first.done_at,
            more=tuple(rest),
            selected_deadline_id=first.deadline_id,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "student_id": self.student_id,
            "notice_id": self.notice_id,
            "selected_deadline_label": self.selected_deadline_label,
            "selected_ends_at": self.selected_ends_at,
            "memo": self.memo,
            "created_at": self.created_at,
            "applied_at": self.applied_at,
            "is_registered": self.is_registered,
            "deadlines": [
                {"label": p.label, "ends_at": p.ends_at, "done_at": p.done_at} for p in self.picks
            ],
        }
